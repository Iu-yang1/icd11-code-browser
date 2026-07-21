#!/usr/bin/env sh
set -eu

uv run --no-project --isolated --with-requirements requirements.txt scripts/build_database.py
npm run build
