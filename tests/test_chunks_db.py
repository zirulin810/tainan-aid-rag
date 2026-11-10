"""確認 chunks 已入庫且欄位完整。需要先 docker compose up -d --wait 並執行 ingest.load_chunks。"""

import json
from pathlib import Path

import psycopg
import pytest

from app.db import connect
from app.segment import segment

pytestmark = pytest.mark.integration
CHUNKS_JSON = Path("data/processed/chunks.json")


@pytest.fixture(scope="module")
def conn():
    try:
        c = connect(connect_timeout=3)
    except psycopg.OperationalError:
        pytest.skip("連不到本機 PostgreSQL，先執行 docker compose up -d --wait")
    if c.execute("select count(*) from chunks").fetchone()[0] == 0:
        pytest.skip("chunks 是空的，先執行 uv run python -m ingest.load_chunks")
    yield c
    c.close()


def test_row_count_matches_json(conn):
    expected = len(json.loads(CHUNKS_JSON.read_text(encoding="utf-8")))
    assert conn.execute("select count(*) from chunks").fetchone()[0] == expected


def test_every_row_complete(conn):
    missing = conn.execute(
        "select count(*) from chunks where title = '' or content = '' or source_url is null "
        "or embedding is null or tsv is null or tsv = ''::tsvector"
    ).fetchone()[0]
    assert missing == 0


def test_keyword_search_finds_wheelchair_rules(conn):
    query = " | ".join(segment("電動輪椅").split())
    titles = [r[0] for r in conn.execute(
        "select title from chunks where tsv @@ to_tsquery('simple', %s) "
        "order by ts_rank(tsv, to_tsquery('simple', %s)) desc limit 5",
        (query, query),
    )]
    assert any("電動輪椅" in t for t in titles)
