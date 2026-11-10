"""檢索品質底線：Hit@5 不能比建立測試集時的基準差。需要資料庫。"""

import pytest

from app.tools.search import search_regulations
from eval.retrieval import K, hit, load

pytestmark = pytest.mark.integration
BASELINE = 28 / 31   # 2026-11-11 建立測試集時的混合檢索結果（MRR 0.60，加詞典與口語對照後 0.65）


def test_hit_at_5_not_below_baseline(db):
    qs = load()
    hits = sum(1 for q in qs
               if hit([h.title for h in search_regulations(db, q["question"], top_k=K)],
                      q["expected_chunks"]))
    assert hits / len(qs) >= BASELINE - 1e-9, f"Hit@5 = {hits}/{len(qs)}"
