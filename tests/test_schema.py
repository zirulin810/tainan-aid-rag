"""確認本機資料庫已依 sql/schema.sql 建好。需要先 docker compose up -d。"""

import psycopg
import pytest

from app.db import connect

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def conn():
    try:
        c = connect(connect_timeout=3)
    except psycopg.OperationalError:
        pytest.skip("連不到本機 PostgreSQL，先執行 docker compose up -d")
    yield c
    c.close()


def test_extensions_installed(conn):
    rows = conn.execute("select extname from pg_extension").fetchall()
    names = {r[0] for r in rows}
    assert {"vector", "pg_trgm"} <= names


@pytest.mark.parametrize("table", ["chunks", "aid_items", "medical_items", "ltc_items"])
def test_table_exists(conn, table):
    row = conn.execute("select to_regclass(%s)", (table,)).fetchone()
    assert row[0] == table


def test_embedding_dimension_is_1024(conn):
    row = conn.execute(
        "select format_type(atttypid, atttypmod) from pg_attribute "
        "where attrelid = 'chunks'::regclass and attname = 'embedding'"
    ).fetchone()
    assert row[0] == "vector(1024)"
