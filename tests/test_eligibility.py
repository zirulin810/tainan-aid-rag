"""規則引擎單元測試：每條規則都測邊界日期。

金額取自台南版基準表（data/processed/aid_items.json），不自己編。
"""

import json
from datetime import date
from pathlib import Path

import pytest

from app.models import AidItem
from app.tools.eligibility import (
    Application, Income, PastGrant, add_months, check_eligibility, period_end_exclusive,
)

ITEMS = {
    i["item_no"]: AidItem(**i)
    for i in json.loads(Path("data/processed/aid_items.json").read_text(encoding="utf-8"))
}
STROLLER = ITEMS[1]        # 推車-一般型，3 年，※ 全額
IMPLANT = ITEMS[240]       # 人工電子耳，終身一次
ADDON = ITEMS[31]          # 行動輔具附加功能，年限不適用


def app_(apply_on=date(2026, 6, 1), **kw) -> Application:
    base = dict(apply_on=apply_on, income=Income.GENERAL,
                has_disability_card=True, days_in_country_last_year=300)
    return Application(**(base | kw))


def failed_rules(result) -> set[str]:
    return {c.rule for c in result.failed}


# ---------- 日期工具 ----------

def test_period_end_normal():
    assert period_end_exclusive(date(2023, 6, 1), 3) == date(2026, 6, 1)


def test_period_end_feb29_to_non_leap_year():
    assert period_end_exclusive(date(2024, 2, 29), 3) == date(2027, 3, 1)


def test_period_end_feb29_to_leap_year():
    assert period_end_exclusive(date(2024, 2, 29), 4) == date(2028, 2, 29)


def test_add_months_clamps_to_month_end():
    assert add_months(date(2026, 11, 30), 3) == date(2027, 2, 28)
    assert add_months(date(2026, 10, 15), 3) == date(2027, 1, 15)


# ---------- 第 6 條 補助對象 ----------

def test_residency_183_days_fails():
    r = check_eligibility(STROLLER, app_(days_in_country_last_year=183))
    assert failed_rules(r) == {"補助對象"}
    assert r.special_application


def test_residency_184_days_passes():
    assert check_eligibility(STROLLER, app_(days_in_country_last_year=184)).eligible


def test_no_disability_card_fails():
    r = check_eligibility(STROLLER, app_(has_disability_card=False))
    assert "需領有身心障礙證明" in r.failed[0].message


def test_unknown_days_is_missing_not_failed():
    r = check_eligibility(STROLLER, app_(days_in_country_last_year=None))
    assert not r.eligible and r.failed == [] and r.amount is None
    assert "183" in r.missing[0]


def test_unknown_days_still_reports_other_failures():
    h = [PastGrant(date(2024, 3, 31), item_no=1)]
    r = check_eligibility(STROLLER, app_(date(2026, 11, 11), days_in_country_last_year=None), h)
    assert failed_rules(r) == {"使用年限"}
    assert "2027-03-31 起才能再申請" in r.failed[0].message
    assert r.missing


# ---------- 第 16 條 事前申請 ----------

def test_purchased_before_approval_not_special():
    r = check_eligibility(STROLLER, app_(purchased_before_approval=True))
    assert failed_rules(r) == {"事前申請"}
    assert r.failed[0].citation.endswith("第16條")
    assert not r.special_application   # 先買後申請沒有補救管道


# ---------- 第 7 條 使用年限 ----------

def test_min_years_day_before_expiry_fails():
    h = [PastGrant(date(2023, 6, 1), item_no=1)]
    r = check_eligibility(STROLLER, app_(date(2026, 5, 31)), h)
    assert failed_rules(r) == {"使用年限"}
    assert "2026-06-01 起才能再申請" in r.failed[0].message
    assert r.special_application


def test_min_years_on_expiry_day_passes():
    h = [PastGrant(date(2023, 6, 1), item_no=1)]
    assert check_eligibility(STROLLER, app_(date(2026, 6, 1)), h).eligible


def test_min_years_uses_latest_grant():
    h = [PastGrant(date(2020, 1, 1), item_no=1), PastGrant(date(2024, 1, 1), item_no=1)]
    assert "使用年限" in failed_rules(check_eligibility(STROLLER, app_(date(2026, 6, 1)), h))


def test_min_years_other_item_does_not_block():
    h = [PastGrant(date(2026, 1, 1), item_no=2)]
    assert check_eligibility(STROLLER, app_(), h).eligible


def test_lifetime_once_blocks_forever():
    h = [PastGrant(date(2000, 1, 1), item_no=240)]
    r = check_eligibility(IMPLANT, app_(), h)
    assert failed_rules(r) == {"使用年限"}
    assert "終身" in r.failed[0].message


def test_not_applicable_years_never_blocks():
    h = [PastGrant(date(2026, 5, 1), item_no=31)]
    assert check_eligibility(ADDON, app_(), h).eligible


# ---------- 第 7 條 二年度 4 項 ----------

def grants(n, on=date(2025, 3, 1), **kw):
    return [PastGrant(on, item_no=100 + i, **kw) for i in range(n)]


def test_three_items_passes():
    r = check_eligibility(STROLLER, app_(), grants(3))
    assert r.eligible
    assert "第 4 項" in r.checks[3].message


def test_four_items_fails():
    r = check_eligibility(STROLLER, app_(), grants(4))
    assert failed_rules(r) == {"二年度項數"}
    assert r.special_application


def test_medical_aids_are_counted():
    h = grants(2) + [PastGrant(date(2026, 2, 1), medical=True) for _ in range(2)]
    assert failed_rules(check_eligibility(STROLLER, app_(), h)) == {"二年度項數"}


def test_recycled_aids_not_counted():
    h = grants(3) + grants(1, recycled=True)
    assert check_eligibility(STROLLER, app_(), h).eligible


def test_unclaimed_grants_not_counted():
    # 新北市輔具中心常見問答：沒有購買、請款，不算進額度
    h = grants(3) + grants(1, claimed=False)
    assert check_eligibility(STROLLER, app_(), h).eligible


def test_count_window_starts_jan1_of_previous_year():
    # 2026 年申請：2025/1/1 算入，2024/12/31 不算
    assert not check_eligibility(STROLLER, app_(), grants(4, on=date(2025, 1, 1))).eligible
    assert check_eligibility(STROLLER, app_(), grants(4, on=date(2024, 12, 31))).eligible


# ---------- 第 9 條 證明文件效期 ----------

def test_document_on_last_valid_day_passes():
    assert check_eligibility(STROLLER, app_(date(2026, 6, 1), document_issued_on=date(2026, 3, 1))).eligible


def test_document_one_day_late_fails():
    r = check_eligibility(STROLLER, app_(date(2026, 6, 2), document_issued_on=date(2026, 3, 1)))
    assert failed_rules(r) == {"證明文件效期"}
    assert not r.special_application   # 重開文件即可，不必專案申請


def test_document_not_given_is_skipped():
    assert len(check_eligibility(STROLLER, app_()).checks) == 4


# ---------- 第 3 條 金額 ----------

@pytest.mark.parametrize("income,expected", [
    (Income.LOW, 15000), (Income.MID_LOW, 11250), (Income.GENERAL, 7500),
])
def test_amount_by_income(income, expected):
    item = ITEMS[150]   # 人工核對過：15000 / 11250 / 7500
    assert check_eligibility(item, app_(income=income)).amount == expected


def test_full_subsidy_same_amount():
    assert check_eligibility(STROLLER, app_(income=Income.GENERAL)).amount == 6500


def test_no_amount_when_ineligible():
    assert check_eligibility(STROLLER, app_(purchased_before_approval=True)).amount is None


# ---------- 整體 ----------

def test_every_check_has_citation():
    r = check_eligibility(STROLLER, app_(document_issued_on=date(2026, 5, 1)), grants(1))
    assert all(c.citation.startswith("身心障礙者輔具費用補助辦法第") for c in r.checks)


def test_multiple_failures_reported_together():
    h = [PastGrant(date(2025, 1, 1), item_no=1)] + grants(3)
    r = check_eligibility(STROLLER, app_(purchased_before_approval=True), h)
    assert failed_rules(r) == {"事前申請", "使用年限", "二年度項數"}
    assert not r.special_application


def test_module_imports_only_stdlib_and_models():
    # 驗收：不呼叫 LLM、不連網，所以只允許標準函式庫與資料模型
    import ast
    tree = ast.parse(Path("app/tools/eligibility.py").read_text(encoding="utf-8"))
    mods = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    mods |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert mods <= {"dataclasses", "datetime", "enum", "app.models"}
