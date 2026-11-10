"""每月用量上限。

API 金鑰本身的花費上限要到 Claude Console 設定；這裡是程式這一層的保險：
每個月最多回答 MONTHLY_QUESTION_LIMIT 題，超過就不再呼叫 Claude。

只記「題數」和「費用」，不記問題內容，符合不儲存對話的原則。
月份用臺灣時間計算，每月 1 日 0 點自動歸零（新月份是新的一列）。
"""

import os
from datetime import datetime, timedelta, timezone

import psycopg

TAIPEI = timezone(timedelta(hours=8))
DEFAULT_LIMIT = 100

# 美元／每百萬 token（2026-11 官方價格），用來估算費用
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}

LIMIT_MESSAGE = (
    "本月的問答次數已經用完，下個月 1 日會恢復。"
    "急需協助請洽臺南市輔具資源中心（永華站 06-2098938、佳里站 06-7266700、官田站 06-5790636）"
    "或戶籍所在地區公所社會課。"
)

ERROR_MESSAGE = (
    "抱歉，問答服務暫時無法使用，請稍後再試。"
    "急需協助請洽臺南市輔具資源中心（永華站 06-2098938、佳里站 06-7266700、官田站 06-5790636）"
    "或戶籍所在地區公所社會課。"
)


def monthly_limit() -> int:
    return int(os.environ.get("MONTHLY_QUESTION_LIMIT", DEFAULT_LIMIT))


def current_month(now: datetime | None = None) -> str:
    return (now or datetime.now(TAIPEI)).astimezone(TAIPEI).strftime("%Y-%m")


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    p_in, p_out = PRICES[model.split(":")[-1]]
    return (input_tokens * p_in + output_tokens * p_out) / 1_000_000


def reserve_question(conn: psycopg.Connection, month: str | None = None,
                     limit: int | None = None) -> bool:
    """先佔一題的額度；已達上限就回傳 False，不要呼叫 Claude。

    用一句 SQL 完成「檢查加一」，兩個人同時發問也不會一起超過上限。
    """
    month = month or current_month()
    limit = monthly_limit() if limit is None else limit
    row = conn.execute(
        """INSERT INTO usage_monthly AS u (month, questions) VALUES (%s, 1)
           ON CONFLICT (month) DO UPDATE SET questions = u.questions + 1
           WHERE u.questions < %s
           RETURNING questions""",
        (month, limit),
    ).fetchone()
    conn.commit()
    if row is None:
        return False
    if row[0] > limit:  # 上限設成 0 時，第一題的 INSERT 不會經過 WHERE
        release_question(conn, month)
        return False
    return True


def release_question(conn: psycopg.Connection, month: str | None = None) -> None:
    """呼叫 Claude 失敗時退回額度。"""
    conn.execute("UPDATE usage_monthly SET questions = questions - 1 WHERE month = %s",
                 (month or current_month(),))
    conn.commit()


def record_cost(conn: psycopg.Connection, cost_usd: float, month: str | None = None) -> None:
    conn.execute("UPDATE usage_monthly SET cost_usd = cost_usd + %s WHERE month = %s",
                 (cost_usd, month or current_month()))
    conn.commit()


def get_usage(conn: psycopg.Connection, month: str | None = None) -> tuple[int, float]:
    row = conn.execute("SELECT questions, cost_usd FROM usage_monthly WHERE month = %s",
                       (month or current_month(),)).fetchone()
    return (row[0], float(row[1])) if row else (0, 0.0)
