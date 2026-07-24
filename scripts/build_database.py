"""将 WHO ICD-11 MMS Simple Tabulation 转换为查询服务使用的 SQLite 数据库。"""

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
SOURCE_PATH = ROOT / "data" / "SimpleTabulation-ICD-11-MMS-zh.xlsx"
OUTPUT_PATH = ROOT / "server" / "data" / "icd11.db"

REQUIRED_COLUMNS = {
    "Code",
    "BlockId",
    "TitleEN",
    "Title",
    "ClassKind",
    "DepthInKind",
    "ChapterNo",
    "isLeaf",
}
STRUCTURAL_KINDS = {"chapter", "block", "category"}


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
            "缺少 openpyxl。请运行："
            "python -m pip install --target H:/tools/python-packages openpyxl"
        )


def normalize_cell(value: object) -> str:
    return "" if value is None else str(value).strip()


def parse_boolean(value: str) -> bool:
    return value.casefold() in {"true", "1", "yes"}


def strip_outline_prefix(title: str) -> str:
    """删除 Simple Tabulation 标题中用于表示层级的前导短横线。"""
    return re.sub(r"^(?:-\s*)+", "", title).strip()


def chapter_code(chapter_number: str) -> str:
    if chapter_number.isdigit():
        chapter_number = str(int(chapter_number))
    return f"第{chapter_number}章"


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
    row_iterator = worksheet.iter_rows(values_only=True)
    headers = [normalize_cell(value) for value in next(row_iterator)]
    column_indexes = {header: index for index, header in enumerate(headers) if header}

    missing_columns = sorted(REQUIRED_COLUMNS - column_indexes.keys())
    if missing_columns:
        raise ValueError(f"源表缺少必要字段：{', '.join(missing_columns)}")

    version_header = next(
        (header.removeprefix("Version:").strip() for header in headers if header.startswith("Version:")),
        "",
    )
    items: list[dict] = []
    current_chapter_id: int | None = None
    group_stack: dict[int, int] = {}
    seen_codes: set[str] = set()
    ignored_row_count = 0
    fallback_title_count = 0

    def cell(row: tuple, column: str) -> str:
        index = column_indexes[column]
        return normalize_cell(row[index] if index < len(row) else None)

    for excel_row, row in enumerate(row_iterator, start=2):
        class_kind = cell(row, "ClassKind").casefold()
        if class_kind not in STRUCTURAL_KINDS:
            if any(normalize_cell(value) for value in row):
                ignored_row_count += 1
            continue

        chinese_title = cell(row, "Title")
        english_title = cell(row, "TitleEN")
        raw_title = chinese_title or english_title
        if not raw_title:
            raise ValueError(f"第 {excel_row} 行缺少中英文标题")
        if not chinese_title:
            fallback_title_count += 1
        name = strip_outline_prefix(raw_title)

        item_id = len(items) + 1
        if class_kind == "chapter":
            chapter_number = cell(row, "ChapterNo")
            if not chapter_number:
                raise ValueError(f"第 {excel_row} 行章节点缺少 ChapterNo")
            code = chapter_code(chapter_number)
            kind = "chapter"
            level = 0
            parent_id = None
            current_chapter_id = item_id
            group_stack.clear()
            is_leaf = False
        elif class_kind == "block":
            if current_chapter_id is None:
                raise ValueError(f"第 {excel_row} 行分组节点之前没有章节点")
            level_text = cell(row, "DepthInKind")
            if not level_text.isdigit():
                raise ValueError(f"第 {excel_row} 行分组层级无效：{level_text}")
            level = int(level_text)
            lower_levels = [value for key, value in group_stack.items() if key < level]
            parent_id = lower_levels[-1] if lower_levels else current_chapter_id
            group_stack = {key: value for key, value in group_stack.items() if key < level}
            group_stack[level] = item_id
            block_id = cell(row, "BlockId")
            code = block_id.removeprefix("Block") if block_id else ""
            kind = "group"
            is_leaf = False
        else:
            if current_chapter_id is None:
                raise ValueError(f"第 {excel_row} 行编码节点之前没有章节点")
            code = cell(row, "Code")
            if not code:
                raise ValueError(f"第 {excel_row} 行 category 缺少编码")
            if code in seen_codes:
                raise ValueError(f"第 {excel_row} 行出现重复编码：{code}")
            seen_codes.add(code)

            depth_text = cell(row, "DepthInKind")
            if not depth_text.isdigit():
                raise ValueError(f"第 {excel_row} 行编码层级无效：{depth_text}")
            group_level = max(group_stack, default=0)
            level = group_level + int(depth_text)
            parent_id = group_stack[group_level] if group_level else current_chapter_id
            kind = "code"
            is_leaf = parse_boolean(cell(row, "isLeaf"))

        items.append(
            {
                "id": item_id,
                "code": code,
                "name": name,
                "valid": int(is_leaf),
                "kind": kind,
                "level": level,
                "parent_id": parent_id,
                "chapter_id": current_chapter_id,
                "end_id": item_id + 1,
            }
        )

    # 章、分组节点在源表中是连续区间，预先记录区间末尾以便 API 直接分页。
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

    source_info = {
        "worksheetTitle": worksheet.title,
        "sourceVersion": version_header,
        "sourceRowCount": worksheet.max_row - 1,
        "ignoredRowCount": ignored_row_count,
        "fallbackTitleCount": fallback_title_count,
    }
    return items, source_info


def build_database(items: list[dict], source_info: dict):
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

        metadata = {
            "schemaVersion": 2,
            "title": "ICD-11 MMS Simple Tabulation 中文版",
            "sourceFile": SOURCE_PATH.name,
            "sourceSha256": source_digest(SOURCE_PATH),
            "generatedAt": datetime.now().astimezone().isoformat(timespec="seconds"),
            "itemCount": len(items),
            "leafCount": sum(item["valid"] for item in items),
            "chapterCount": sum(item["kind"] == "chapter" for item in items),
            "groupCount": sum(item["kind"] == "group" for item in items),
            "codeCount": sum(item["kind"] == "code" for item in items),
            **source_info,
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
    items, source_info = read_items()
    metadata = build_database(items, source_info)
    print(
        f"数据库已生成：{OUTPUT_PATH}\n"
        f"版本：{metadata['sourceVersion'] or '未标注'}\n"
        f"共 {metadata['itemCount']:,} 条，包含 {metadata['chapterCount']} 章、"
        f"{metadata['groupCount']:,} 个分组、{metadata['codeCount']:,} 个编码；"
        f"其中 {metadata['fallbackTitleCount']:,} 条使用英文标题。"
    )


if __name__ == "__main__":
    main()
