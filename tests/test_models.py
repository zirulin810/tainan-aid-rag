import pytest
from pydantic import ValidationError

from app.models import AidItem

BASE = dict(
    item_no=4,
    category="個人行動輔具",
    name="輪椅-非輕量化量產型",
    amount_low_income=3500,
    amount_mid_low_income=2625,
    amount_general=1750,
    full_subsidy=False,
    min_years=3,
    min_years_text="3",
    assessor="不需評估",
    rules="一、補助對象：……",
)


def test_valid_item():
    assert AidItem(**BASE).amount_general == 1750


def test_full_subsidy_requires_equal_amounts():
    with pytest.raises(ValidationError, match="三欄金額應相同"):
        AidItem(**{**BASE, "full_subsidy": True})


def test_general_cannot_exceed_low_income():
    with pytest.raises(ValidationError, match="低收入戶 >= 中低收入戶 >= 一般戶"):
        AidItem(**{**BASE, "amount_general": 9999})


def test_truncated_name_with_open_parenthesis_rejected():
    with pytest.raises(ValidationError, match="括號不成對"):
        AidItem(**{**BASE, "name": "居家無障礙修繕-改善流理台(單處)(新"})


def test_known_non_numeric_years_allowed():
    item = AidItem(**{**BASE, "min_years": None, "min_years_text": "終身一次"})
    assert item.min_years is None


def test_unknown_non_numeric_years_rejected():
    with pytest.raises(ValidationError, match="無法辨識的最低使用年限"):
        AidItem(**{**BASE, "min_years": None, "min_years_text": "看情況"})
