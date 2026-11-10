"""基準表查詢。需要資料庫。"""

import pytest

from app.tools.aid_items import get_aid_item, lookup_aid_item

pytestmark = pytest.mark.integration


def names(items):
    return [i.item_no for i in items]


def test_exact_name_ranks_first(db):
    assert names(lookup_aid_item(db, "電動輪椅"))[:2] == [14, 15]


def test_short_name(db):
    assert names(lookup_aid_item(db, "氣墊床")) == [121, 122]


def test_unknown_item_returns_empty(db):
    assert lookup_aid_item(db, "直升機") == []
    assert lookup_aid_item(db, "電動床") == []   # 基準表叫「居家用照顧床」


def test_blank_query(db):
    assert lookup_aid_item(db, "  ") == []


def test_get_by_item_no(db):
    item = get_aid_item(db, 150)   # 人工核對過：15000 / 11250 / 7500
    assert (item.amount_low_income, item.amount_mid_low_income, item.amount_general) == (15000, 11250, 7500)
    assert get_aid_item(db, 999) is None
