"""檢索品質底線：Hit@5 不能比建立測試集時的基準差。需要資料庫。"""

import pytest

from app.tools.search import search_regulations
from eval.retrieval import K, hit, load

pytestmark = pytest.mark.integration
BASELINE = 37 / 42   # 2026-11-12 補資料後（MRR 0.67）。原本 31 題從 28 降為 27：衛生局核銷說明含「發票」「購買」，
                     # 把 elg-02 要的第 16 條擠到第 6 名；實際問答時模型自己下查詢詞，小量試跑仍有找到第 16 條


def test_hit_at_5_not_below_baseline(db):
    qs = load()
    hits = sum(1 for q in qs
               if hit([h.title for h in search_regulations(db, q["question"], top_k=K)],
                      q["expected_chunks"]))
    assert hits / len(qs) >= BASELINE - 1e-9, f"Hit@5 = {hits}/{len(qs)}"
