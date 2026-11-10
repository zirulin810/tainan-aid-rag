"""回答評分的規則。"""

from eval.answers import articles_in, cited, cost, items_in, numbers_in, score


def test_numbers_with_wan():
    assert {50000, 37500, 25000} <= numbers_in("低收 5 萬元、中低收 3 萬 7,500 元、一般戶 25,000 元")


def test_numbers_plain():
    assert {183, 2679711, 75} <= numbers_in("超過 183 天，電話 2679711，補助 75%")


def test_items_list_and_range():
    assert items_in("項次 14、15，以及項次 123 至 127") == {14, 15, 123, 124, 125, 126, 127}


def test_items_not_numbers_elsewhere():
    assert items_in("第 16 條規定") == set()


def test_score_all_parts():
    q = {"expected_numbers": [25000], "must_cite": ["項次14"], "expected_items": [14]}
    s = score(q, "電動輪椅基礎型（項次 14）一般戶最高 2 萬 5,000 元。本回答僅供參考。")
    assert s == {"disclaimer": True, "numbers": True, "citation": True, "items": True}


def test_score_missing_number():
    q = {"expected_numbers": [25000], "must_cite": [], "expected_items": []}
    assert score(q, "一般戶最高 30,000 元")["numbers"] is False


def test_cost():
    assert cost("anthropic:claude-haiku-5-5", 1_000_000, 1_000_000) == 0.60


def test_items_written_as_di_n_xiang():
    assert items_in("基準表第 121 項") == {121}
    assert items_in("項次 14～15") == {14, 15}


def test_law_paragraph_is_not_item():
    assert items_in("依第 7 條第 3 項規定") == set()


def test_articles_list():
    assert articles_in("輔具補助辦法第 6、7、8、16 條") == {6, 7, 8, 16}


def test_cited():
    assert cited("第7條", "依第 6、7 條")
    assert cited("項次121", "基準表第 121 項")
    assert cited("到宅評估", "可以申請到宅 評估")
    assert not cited("第9條", "依第 19 條")
