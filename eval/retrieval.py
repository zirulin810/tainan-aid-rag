"""檢索評估：Hit@K。不呼叫 LLM，不花錢。

uv run python -m eval.retrieval          # 混合檢索
uv run python -m eval.retrieval --compare  # 同時比較只用向量、只用關鍵字

Hit@K：標準答案的段落有沒有出現在前 K 名。
有多個 expected_chunks 時，任一個出現就算命中（題目通常只需要其中一段就能回答）。
"""

import argparse
import json
from pathlib import Path

from app.db import connect
from app.tools.search import CANDIDATES, keyword_ids, rrf, vector_ids

QUESTIONS = Path("eval/questions.jsonl")
K = 5


def load() -> list[dict]:
    qs = [json.loads(l) for l in QUESTIONS.read_text(encoding="utf-8").splitlines() if l]
    return [q for q in qs if q["expected_chunks"]]


def ranked_titles(conn, ids: list[int]) -> list[str]:
    if not ids:
        return []
    rows = dict(conn.execute("SELECT id, title FROM chunks WHERE id = ANY(%s)", (ids,)).fetchall())
    return [rows[i] for i in ids]


def hit(titles: list[str], expected: list[str], k: int = K) -> int | None:
    """回傳命中的名次（1 起算），沒命中回傳 None。"""
    for rank, t in enumerate(titles[:k], start=1):
        if any(e in t for e in expected):
            return rank
    return None


def run(compare: bool) -> None:
    qs = load()
    methods = {"混合": None}
    if compare:
        methods = {"只用向量": "vector", "只用關鍵字": "keyword", "混合": None}
    with connect() as conn:
        results = {m: [] for m in methods}
        for q in qs:
            v = vector_ids(conn, q["question"], CANDIDATES)
            kw = keyword_ids(conn, q["question"], CANDIDATES)
            lists = {"vector": v, "keyword": kw, None: [i for i, _ in rrf([v, kw])]}
            for m, key in methods.items():
                titles = ranked_titles(conn, lists[key][:K])
                results[m].append((q, hit(titles, q["expected_chunks"]), titles))

    print(f"題數：{len(qs)}（只算有標準段落的題目）\n")
    for m, rows in results.items():
        n_hit = sum(1 for _, r, _ in rows if r)
        mrr = sum(1 / r for _, r, _ in rows if r) / len(rows)
        print(f"{m}：Hit@{K} = {n_hit}/{len(rows)} = {n_hit / len(rows):.0%}　MRR = {mrr:.2f}")
    print()
    for q, r, titles in results["混合"]:
        if r is None:
            print(f"✗ {q['id']} {q['question']}")
            print(f"    應找到：{q['expected_chunks']}")
            for t in titles:
                print(f"    實際：{t[:70]}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--compare", action="store_true")
    run(p.parse_args().compare)
