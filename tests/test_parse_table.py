import pytest

from ingest import parse_table as pt


def test_join_rules_keeps_breaks_only_before_enumerations():
    lines = ["一、補助對象：應符合下列條件之一：\n(一) 第七類：【b710a】、", "【b710b】重度以上。\n二、評估規定"]
    assert pt.join_rules(lines) == "一、補助對象：應符合下列條件之一：\n(一) 第七類：【b710a】、【b710b】重度以上。\n二、評估規定"


@pytest.mark.parametrize("text, expected", [("3", 3.0), (" 10 ", 10.0), ("不適用", None), ("終身\n一次", None)])
def test_parse_years(text, expected):
    assert pt.parse_years(text) == expected


def test_parse_int_handles_thousands_separator():
    assert pt.parse_int("12,000\n") == 12000


@pytest.fixture(scope="module")
def parsed():
    if not pt.PDF_PATH.exists():
        pytest.skip(f"找不到 {pt.PDF_PATH}")
    return pt.parse()


def test_all_242_items_parsed_without_errors(parsed):
    items, errors = parsed
    assert errors == []
    assert [i.item_no for i in items] == list(range(1, 243))


@pytest.mark.parametrize(
    "item_no, name, amounts, full_subsidy, years",
    [
        (1, "推車-一般型", (6500, 6500, 6500), True, "3"),
        (4, "輪椅-非輕量化量產型", (3500, 2625, 1750), False, "3"),
        (240, "人工電子耳", (600000, 450000, 300000), False, "終身一次"),
        # 名稱跨頁斷在下一頁沒有項次的列（agent 看圖複檢抓到）
        (150, "居家無障礙修繕-改善流理台(單處)(新增、改換)", (15000, 11250, 7500), False, "10"),
        (210, "義肢組件更換(踝離斷或膝下義肢)-美觀泡棉", None, None, None),
    ],
)
def test_spot_check_against_pdf(parsed, item_no, name, amounts, full_subsidy, years):
    item = parsed[0][item_no - 1]
    assert item.name == name
    if amounts is not None:
        assert (item.amount_low_income, item.amount_mid_low_income, item.amount_general) == amounts
        assert item.full_subsidy is full_subsidy
        assert item.min_years_text == years


def test_shared_rules_attach_to_every_item_in_group(parsed):
    items = parsed[0]
    # 推車 1 至 3 共用同一格規定
    assert items[0].rules == items[1].rules == items[2].rules
    assert items[0].rules.startswith("一、補助對象")
    assert items[3].rules != items[0].rules


def test_assessor_types_are_separated(parsed):
    assert {i.assessor for i in parsed[0]} >= {"甲類", "不需評估", "甲類、丁類、戊類"}
