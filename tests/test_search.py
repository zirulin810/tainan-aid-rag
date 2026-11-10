"""混合檢索。RRF 與查詢字串是純函式；實際檢索需要資料庫。"""

import pytest

from app.tools.search import query_terms, rrf, search_regulations, to_tsquery_text


def test_rrf_rewards_items_in_both_lists():
    merged = rrf([[1, 2, 3], [3, 4]])
    assert merged[0][0] == 3            # 兩邊都有，分數相加
    assert merged[0][1] == pytest.approx(1 / 63 + 1 / 61)


def test_rrf_ties_broken_by_id():
    assert [i for i, _ in rrf([[5], [2]])] == [2, 5]


def test_rrf_empty():
    assert rrf([[], []]) == []


def test_tsquery_drops_single_chars_and_quotes():
    q = to_tsquery_text("我想買電動輪椅嗎")
    assert "'電動輪椅'" in q
    assert "'買'" not in q and "'嗎'" not in q


def test_tsquery_escapes_operators():
    assert "|" not in to_tsquery_text("輪椅|氣墊床").replace(" | ", "")


@pytest.mark.integration
@pytest.mark.parametrize("question,expected_title", [
    ("我家阿嬤想買電動輪椅可以補助嗎", "項次14至15（電動輪椅-基礎型"),
    ("買輔具前要先申請還是買了再申請", "身心障礙者輔具費用補助辦法 第16條"),
    ("低收入戶補助比例是多少", "身心障礙者輔具費用補助辦法 第3條"),
    ("氣墊床多久可以再申請一次", "氣墊床-基礎型"),
])
def test_expected_chunk_in_top5(db, question, expected_title):
    titles = [h.title for h in search_regulations(db, question)]
    assert any(expected_title in t for t in titles), titles


@pytest.mark.integration
def test_hits_have_source(db):
    hits = search_regulations(db, "申請要準備哪些文件")
    assert len(hits) == 5
    assert all(h.source_url.startswith("http") for h in hits)


def test_query_terms_add_legal_synonyms():
    terms = query_terms("我已經先買了輪椅，可以拿發票申請嗎")
    assert {"先行購買", "購買", "憑證"} <= set(terms)


def test_query_terms_drop_dates():
    assert "2026" not in query_terms("我的診斷證明是2026年7月1日開的")
    assert "診斷證明書" in query_terms("我的診斷證明是2026年7月1日開的")
