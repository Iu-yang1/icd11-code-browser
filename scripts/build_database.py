"""将 ICD-11 Excel 数据转换为供查询服务使用的 SQLite 数据库。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATH = ROOT / "data" / "P020240819570075329790.xlsx"
OUTPUT_PATH = ROOT / "server" / "data" / "icd11.db"


def load_openpyxl():
    """优先使用当前环境，找不到时使用约定的 H:/tools 安装目录。"""
    try:
        import openpyxl

        return openpyxl
    except ImportError:
        tools_packages = Path("H:/tools/python-packages")
        if tools_packages.exists():
            sys.path.insert(0, str(tools_packages))
            import openpyxl

            return openpyxl
        raise RuntimeError(
            "缺少 openpyxl。请运行：python -m pip install --target H:/tools/python-packages openpyxl"
        )


def normalize_cell(value: object) -> str:
    return "" if value is None else str(value).strip()


def is_chapter(code: str) -> bool:
    return code.startswith("第") and code.endswith("章")


def source_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_items():
    openpyxl = load_openpyxl()
    workbook = openpyxl.load_workbook(SOURCE_PATH, read_only=True, data_only=True)
    worksheet = workbook.active

    items: list[dict] = []
    current_chapter_id: int | None = None
    group_stack: dict[int, int] = {}

    for row in worksheet.iter_rows(min_row=2, values_only=True):
        code, name, valid_text = (normalize_cell(value) for value in row[:3])
        if not name:
            continue

        item_id = len(items) + 1
        valid = 1 if valid_text == "是" else 0

        if is_chapter(code):
            kind = "chapter"
            level = 0
            parent_id = None
            current_chapter_id = item_id
            group_stack.clear()
        else:
            group_match = re.fullmatch(r"L(\d+)-(.+)", code)
            if group_match:
                kind = "group"
                level = int(group_match.group(1))
                lower_levels = [value for key, value in group_stack.items() if key < level]
                parent_id = lower_levels[-1] if lower_levels else current_chapter_id
                group_stack = {key: value for key, value in group_stack.items() if key < level}
                group_stack[level] = item_id
            else:
                kind = "code" if code else "label"
                parent_id = group_stack[max(group_stack)] if group_stack else current_chapter_id
                parent_level = items[parent_id - 1]["level"] if parent_id else 0
                if kind == "label":
                    level = parent_level + 1
                elif "." in code or "&" in code:
                    level = parent_level + 2
                else:
                    level = parent_level + 1

        items.append(
            {
                "id": item_id,
                "code": code,
                "name": name,
                "valid": valid,
                "kind": kind,
                "level": level,
                "parent_id": parent_id,
                "chapter_id": current_chapter_id,
                "end_id": item_id + 1,
            }
        )

    # 章、节节点的内容是连续的；记录右侧区间的结束位置以便数据库分页。
    open_nodes: list[dict] = []
    for item in items:
        if item["kind"] not in {"chapter", "group"}:
            continue
        while open_nodes and item["level"] <= open_nodes[-1]["level"]:
            open_nodes.pop()["end_id"] = item["id"]
        open_nodes.append(item)
    final_end = len(items) + 1
    while open_nodes:
        open_nodes.pop()["end_id"] = final_end

    return worksheet.title, items


def build_database(title: str, items: list[dict]):
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = OUTPUT_PATH.with_suffix(".tmp.db")
    if temporary_path.exists():
        temporary_path.unlink()

    connection = sqlite3.connect(temporary_path)
    try:
        connection.executescript(
            """
            PRAGMA journal_mode = OFF;
            PRAGMA synchronous = OFF;
            PRAGMA temp_store = MEMORY;

            CREATE TABLE meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            ) WITHOUT ROWID;

            CREATE TABLE icd_items (
                id INTEGER PRIMARY KEY,
                code TEXT NOT NULL,
                name TEXT NOT NULL,
                is_valid INTEGER NOT NULL CHECK (is_valid IN (0, 1)),
                kind TEXT NOT NULL CHECK (kind IN ('chapter', 'group', 'code', 'label')),
                level INTEGER NOT NULL,
                parent_id INTEGER,
                chapter_id INTEGER,
                end_id INTEGER NOT NULL
            );
            """
        )

        connection.executemany(
            """
            INSERT INTO icd_items
                (id, code, name, is_valid, kind, level, parent_id, chapter_id, end_id)
            VALUES
                (:id, :code, :name, :valid, :kind, :level, :parent_id, :chapter_id, :end_id)
            """,
            items,
        )

        valid_count = sum(item["valid"] for item in items)
        chapter_count = sum(item["kind"] == "chapter" for item in items)
        group_count = sum(item["kind"] == "group" for item in items)
        metadata = {
            "title": title,
            "sourceFile": SOURCE_PATH.name,
            "sourceSha256": source_digest(SOURCE_PATH),
            "generatedAt": datetime.now().astimezone().isoformat(timespec="seconds"),
            "itemCount": len(items),
            "validCount": valid_count,
            "chapterCount": chapter_count,
            "groupCount": group_count,
        }
        connection.executemany(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            [(key, json.dumps(value, ensure_ascii=False)) for key, value in metadata.items()],
        )
        connection.executescript(
            """
            CREATE INDEX idx_icd_items_parent ON icd_items(parent_id, id);
            CREATE INDEX idx_icd_items_chapter ON icd_items(chapter_id, id);
            CREATE INDEX idx_icd_items_code ON icd_items(code COLLATE NOCASE);
            CREATE INDEX idx_icd_items_kind ON icd_items(kind, id);
            ANALYZE;
            """
        )
        connection.commit()
    finally:
        connection.close()

    os.replace(temporary_path, OUTPUT_PATH)
    return metadata


def main():
    if not SOURCE_PATH.exists():
        raise FileNotFoundError(f"找不到源数据：{SOURCE_PATH}")
    title, items = read_items()
    metadata = build_database(title, items)
    print(
        f"数据库已生成：{OUTPUT_PATH}\n"
        f"共 {metadata['itemCount']:,} 条，{metadata['validCount']:,} 个有效码，"
        f"{metadata['chapterCount']} 章，{metadata['groupCount']} 个目录节点。"
    )


if __name__ == "__main__":
    main()
