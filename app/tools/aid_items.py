"""查補助基準表（aid_items）。

金額、年限這種要精確的數字，從結構化的表直接查，不讓 LLM 從段落裡讀。
名稱用 pg_trgm 模糊比對，民眾說「電動輪椅」「氣墊床」這類簡稱也查得到。
"""

import psycopg
from psycopg.rows import dict_row

from app.models import AidItem

MIN_SIMILARITY = 0.6   # 低於這個就當作沒找到；0.5 時「電動床」會配到一堆電動輪椅配件
LIMIT = 8

_COLUMNS = """item_no, category, name, amount_low_income, amount_mid_low_income,
              amount_general, full_subsidy, min_years, min_years_text, assessor, rules"""


def get_aid_item(conn: psycopg.Connection, item_no: int) -> AidItem | None:
    with conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(f"SELECT {_COLUMNS} FROM aid_items WHERE item_no = %s",
                          (item_no,)).fetchone()
    return AidItem(**row) if row else None


def lookup_aid_item(conn: psycopg.Connection, name: str, limit: int = LIMIT) -> list[AidItem]:
    """依名稱找項次。名稱完整包含查詢字的排前面，其次看字元相似度。

    word_similarity(查詢, 名稱) 看的是「查詢字和名稱裡最像的一段」有多像，
    適合拿短的簡稱去比長的正式名稱。
    """
    name = name.strip()
    if not name:
        return []
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            f"""SELECT {_COLUMNS} FROM aid_items
                WHERE name ILIKE %(like)s OR word_similarity(%(q)s, name) >= %(min)s
                ORDER BY (name ILIKE %(like)s) DESC,
                         word_similarity(%(q)s, name) DESC,
                         length(name), item_no
                LIMIT %(limit)s""",
            {"q": name, "like": f"%{name}%", "min": MIN_SIMILARITY, "limit": limit},
        ).fetchall()
    return [AidItem(**r) for r in rows]
