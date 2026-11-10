import psycopg
import pytest

from app.db import connect


@pytest.fixture(scope="module")
def db():
    """已入庫的本機資料庫；沒開或沒資料就略過。"""
    try:
        c = connect(connect_timeout=3)
    except psycopg.OperationalError:
        pytest.skip("連不到本機 PostgreSQL，先執行 docker compose up -d --wait")
    if c.execute("select count(*) from chunks").fetchone()[0] == 0:
        pytest.skip("chunks 是空的，先執行 uv run python -m ingest.load_chunks")
    yield c
    c.close()
