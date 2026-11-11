"""對 DATABASE_URL 指的資料庫執行 sql/schema.sql。可重複執行。

本機 docker compose 第一次啟動時會自動執行，平常不必跑；Supabase 用這個建表：
    uv run python -m ingest.with_supabase ingest.apply_schema
"""

from pathlib import Path

from app.db import connect

SCHEMA = Path("sql/schema.sql")


def main() -> None:
    with connect() as conn:
        conn.execute(SCHEMA.read_text(encoding="utf-8"))
    print("schema 已套用")


if __name__ == "__main__":
    main()
