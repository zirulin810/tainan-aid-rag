"""資料庫連線。"""

import psycopg

from app.config import database_url


def connect(**kwargs) -> psycopg.Connection:
    return psycopg.connect(database_url(), **kwargs)
