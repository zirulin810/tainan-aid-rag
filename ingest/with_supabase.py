"""把 DATABASE_URL 換成 .env 的 SUPABASE_DATABASE_URL，再執行指定的模組。網址不會印出。

用法：
    uv run python -m ingest.with_supabase ingest.apply_schema
    uv run python -m ingest.with_supabase ingest.parse_table
    uv run python -m ingest.with_supabase ingest.load_chunks
    uv run python -m ingest.with_supabase eval.retrieval --compare
"""

import os
import runpy
import sys

from app.config import load_dotenv


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit("用法：python -m ingest.with_supabase <模組> [參數...]")
    load_dotenv()
    url = os.environ.get("SUPABASE_DATABASE_URL", "").strip()
    if not url:
        sys.exit(".env 沒有 SUPABASE_DATABASE_URL")
    os.environ["DATABASE_URL"] = url
    module, sys.argv = sys.argv[1], sys.argv[1:]
    runpy.run_module(module, run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
