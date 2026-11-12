"""查長照照顧組合表的輔具 E 碼與居家無障礙 F 碼（ltc_items），並算出民眾自付金額。

長照的錢怎麼算（長期照顧服務申請及給付辦法 附表二、附表五）：
- 輔具及居家無障礙改善 3 年一筆額度：第一組 4 萬元，第二組 6 萬元（115 年 7 月 1 日起，只能擇一）
- 每個品項有購置或每月租賃的給付上限
- 民眾依長照身分別自付一定比率（部分負擔）：第一類 0%、第二類 10%、第三類 30%
"""

import math

import psycopg
from psycopg.rows import dict_row

from app.models import LtcItem
from app.tools.aid_items import LIMIT, MIN_SIMILARITY

_COLUMNS = "code, name, payment, rent_limit, buy_limit, min_years, group2, rules"

# 附表五：輔具及居家無障礙環境改善服務（E、F 碼）的部分負擔比率
COPAY_RATE = {"第一類": 0.0, "第二類": 0.10, "第三類": 0.30}
CATEGORY_DESC = {
    "第一類": "列冊低收入戶、中低收入戶，或符合中低收入老人生活津貼第一款資格",
    "第二類": "符合中低收入老人生活津貼第二款或身心障礙者生活補助資格",
    "第三類": "前兩類以外的一般戶",
}
QUOTA = {"第一組": 40_000, "第二組": 60_000}  # 3 年額度（附表二）


def copay(amount: int, category: str) -> int:
    """自付金額。附表五備註：部分負擔以小數點後無條件捨去計算。"""
    return math.floor(amount * COPAY_RATE[category])


def lookup_ltc_item(conn: psycopg.Connection, name: str, limit: int = LIMIT) -> list[LtcItem]:
    name = name.strip()
    if not name:
        return []
    code = name.upper()
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            f"""SELECT {_COLUMNS} FROM ltc_items
                WHERE code = %(code)s OR name ILIKE %(like)s OR word_similarity(%(q)s, name) >= %(min)s
                ORDER BY (code = %(code)s) DESC, (name ILIKE %(like)s) DESC,
                         word_similarity(%(q)s, name) DESC, length(name), code
                LIMIT %(limit)s""",
            {"q": name, "code": code, "like": f"%{name}%", "min": MIN_SIMILARITY, "limit": limit},
        ).fetchall()
    return [LtcItem(**r) for r in rows]
