"""查醫療復健費用及醫療輔具補助標準（medical_items）。查法同 aid_items：名稱模糊比對。"""

import psycopg
from psycopg.rows import dict_row

from app.models import MedicalItem
from app.tools.aid_items import LIMIT, MIN_SIMILARITY

_COLUMNS = """section, no, name, amount_low_income, amount_mid_low_income, amount_general,
              min_years, min_years_text, rules"""


def lookup_medical_item(conn: psycopg.Connection, name: str, limit: int = LIMIT) -> list[MedicalItem]:
    name = name.strip()
    if not name:
        return []
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            f"""SELECT {_COLUMNS} FROM medical_items
                WHERE name ILIKE %(like)s OR word_similarity(%(q)s, name) >= %(min)s
                ORDER BY (name ILIKE %(like)s) DESC, word_similarity(%(q)s, name) DESC,
                         length(name), section, no
                LIMIT %(limit)s""",
            {"q": name, "like": f"%{name}%", "min": MIN_SIMILARITY, "limit": limit},
        ).fetchall()
    return [MedicalItem(**r) for r in rows]
