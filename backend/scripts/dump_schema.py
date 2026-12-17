"""从 SQLAlchemy 元数据导出完整 DDL（PostgreSQL / SQLite）。

用法：
  cd backend
  python scripts/dump_schema.py --dialect postgresql > ../docs/schema_postgresql.sql
  python scripts/dump_schema.py --dialect sqlite > ../docs/schema_sqlite.sql
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.schema import CreateIndex, CreateTable

from app.db.base import Base
from app.db import models  # noqa: F401


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dialect", choices=["postgresql", "sqlite"], default="postgresql")
    args = parser.parse_args()
    dialect = postgresql.dialect() if args.dialect == "postgresql" else sqlite.dialect()

    print("-- 由 backend/scripts/dump_schema.py 从 SQLAlchemy 元数据生成")
    print("-- 表数量:", len(Base.metadata.tables))
    print()
    for table in Base.metadata.sorted_tables:
        print(str(CreateTable(table).compile(dialect=dialect)).strip() + ";")
        for index in table.indexes:
            print(str(CreateIndex(index).compile(dialect=dialect)).strip() + ";")
        print()


if __name__ == "__main__":
    main()
