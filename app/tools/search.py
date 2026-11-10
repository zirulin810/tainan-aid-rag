"""混合檢索：向量檢索 + 關鍵字檢索，用 RRF 合併排名。

- 向量檢索抓「意思相近」：問「先買再申請」能找到「核定前購買不予補助」
- 關鍵字檢索抓「字面相同」：問「電動輪椅」一定找得到含這四個字的段落
- RRF 只看兩邊的名次，不用調權重：分數 = Σ 1 / (60 + 名次)
"""

import re
from dataclasses import dataclass

import psycopg
from pgvector.psycopg import register_vector

from app.embedding import embed
from app.segment import segment

CANDIDATES = 20   # 每種檢索各取幾筆
TOP_K = 5         # 合併後回傳幾筆
RRF_K = 60        # RRF 常數，原論文建議值
MAX_DF = 0.2      # 出現在超過 20% 段落的詞（輔具、補助、申請）太常見，不拿來比對

# 民眾口語 → 法規用語。只用在關鍵字檢索的查詢端，法條本身不改
QUERY_SYNONYMS = {
    "買": ["購買"],
    "先買": ["先行購買", "購買"],
    "診斷證明": ["診斷證明書"],
    "發票": ["憑證"],
    "收據": ["憑證"],
}


@dataclass(frozen=True)
class Hit:
    id: int
    doc_type: str
    title: str
    content: str
    source_url: str
    score: float


def rrf(rankings: list[list[int]], k: int = RRF_K) -> list[tuple[int, float]]:
    """把多份排名（id 清單，第一名在前）合併成一份。"""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, doc_id in enumerate(ranking, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))


def query_terms(query: str) -> list[str]:
    """把問題斷詞，補上法規用語，去掉沒有鑑別力的詞。"""
    words = {re.sub(r"[':\\&|!()<>*]", "", w) for w in segment(query).split()}
    words |= {syn for w in list(words) for syn in QUERY_SYNONYMS.get(w, [])}
    # 單字詞（買、先、嗎）幾乎每段都有；純數字多半是使用者給的日期，法條裡對不上
    return sorted(w for w in words if len(w) >= 2 and not w.isdigit())


def to_tsquery_text(query: str) -> str:
    """組成 PostgreSQL 的 OR 查詢，例如 "'電動' | '輪椅'"。"""
    return " | ".join(f"'{w}'" for w in query_terms(query))


def drop_common_terms(conn: psycopg.Connection, terms: list[str], max_df: float = MAX_DF) -> list[str]:
    """去掉太常見的詞。ts_rank 不考慮詞有多常見，要自己過濾，否則「輔具」會蓋過重點詞。

    試過改用 BM25（依詞的稀有程度加權），在評估測試集上 Hit@5 從 90% 掉到 81% 到 84%，
    所以維持這個做法。
    """
    if not terms:
        return []
    filters = "".join(
        ", count(*) FILTER (WHERE tsv @@ to_tsquery('simple', %s))" for _ in terms
    )
    total, *dfs = conn.execute(
        f"SELECT count(*){filters} FROM chunks", [f"'{t}'" for t in terms]
    ).fetchone()
    return [t for t, df in zip(terms, dfs) if total and df / total <= max_df]


def vector_ids(conn: psycopg.Connection, query: str, limit: int = CANDIDATES) -> list[int]:
    register_vector(conn)
    vec = embed([query])[0]
    rows = conn.execute(
        "SELECT id FROM chunks ORDER BY embedding <=> %s LIMIT %s", (vec, limit)
    ).fetchall()
    return [r[0] for r in rows]


def keyword_ids(conn: psycopg.Connection, query: str, limit: int = CANDIDATES) -> list[int]:
    terms = drop_common_terms(conn, query_terms(query))
    if not terms:
        return []
    tsq = " | ".join(f"'{t}'" for t in terms)
    rows = conn.execute(
        """SELECT id FROM chunks, to_tsquery('simple', %s) q
           WHERE tsv @@ q ORDER BY ts_rank(tsv, q) DESC, id LIMIT %s""",
        (tsq, limit),
    ).fetchall()
    return [r[0] for r in rows]


def search_regulations(conn: psycopg.Connection, query: str, top_k: int = TOP_K) -> list[Hit]:
    merged = rrf([vector_ids(conn, query), keyword_ids(conn, query)])[:top_k]
    if not merged:
        return []
    ids = [doc_id for doc_id, _ in merged]
    rows = conn.execute(
        "SELECT id, doc_type, title, content, source_url FROM chunks WHERE id = ANY(%s)", (ids,)
    ).fetchall()
    by_id = {r[0]: r for r in rows}
    return [Hit(*by_id[doc_id], score=score) for doc_id, score in merged]
