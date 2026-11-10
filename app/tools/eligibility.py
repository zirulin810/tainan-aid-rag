"""補助資格規則引擎。

把輔具費用補助辦法裡「算得出來」的規定寫成純函式：
不呼叫 LLM、不連網、不查資料庫，輸入一樣，輸出就一樣。
LLM 只負責把民眾的話整理成這裡的輸入，以及把結果講成白話。

涵蓋的規定（條號指《身心障礙者輔具費用補助辦法》）：
- 第 6 條：領有身心障礙證明，最近一年居住國內超過 183 日
- 第 16 條：核定前先買不補助（事前申請制）
- 第 7 條第 3 項後段：同一項目於最低使用年限內不得重複補助
- 第 7 條第 3、4 項：每人每二年度以 4 項為原則，醫療輔具併計，移轉或回收再利用不計
  「二年度」依新北市輔具資源中心常見問答：去年加今年共 4 項，
  核定後沒有購買、請款的不計入（https://atrc.aihsin.ntpc.gov.tw/NewsInfo/6）
- 第 3 條：依福利身分決定補助金額
- 第 9 條：診斷證明書或評估報告書須在 3 個月內
- 第 8 條：年限未到或超過項數，可改提專案申請

尚未涵蓋：
- 基準表各組「於最低使用年限內僅能擇一申請」的互斥項次
- 障別與 ICF 代碼的資格判斷
"""

from dataclasses import dataclass, field
from datetime import date
from enum import Enum

from app.models import AidItem

LAW = "身心障礙者輔具費用補助辦法"
MIN_DAYS_IN_COUNTRY = 183      # 第 6 條：超過 183 日
MAX_ITEMS_PER_TWO_YEARS = 4    # 第 7 條第 3 項
DOCUMENT_VALID_MONTHS = 3      # 第 9 條第 1 項第 2 款


class Income(str, Enum):
    """福利身分（第 3 條）。"""

    LOW = "低收入戶"
    MID_LOW = "中低收入戶"
    GENERAL = "一般戶"


@dataclass(frozen=True)
class PastGrant:
    """一筆過去核定的補助紀錄。"""

    approved_on: date
    item_no: int | None = None   # 基準表項次；醫療輔具沒有項次時為 None
    medical: bool = False        # 醫療輔具補助（第 7 條第 4 項，併計項數）
    recycled: bool = False       # 移轉或回收再利用的輔具（第 7 條第 3 項但書，不計項數）
    claimed: bool = True         # 已購買並請款；核定後沒買、沒請款的不計項數


@dataclass(frozen=True)
class Application:
    """這次的申請。"""

    apply_on: date
    income: Income
    has_disability_card: bool
    days_in_country_last_year: int | None = None   # 不知道時為 None，該條規則列為資訊不足
    purchased_before_approval: bool = False
    document_issued_on: date | None = None   # 診斷證明書或評估報告書開立日；未提供則不檢查


@dataclass(frozen=True)
class Check:
    """一條規則的判斷結果。"""

    rule: str
    passed: bool
    message: str
    citation: str


@dataclass(frozen=True)
class EligibilityResult:
    item_no: int
    item_name: str
    eligible: bool
    amount: int | None              # 符合時的最高補助金額
    checks: list[Check] = field(default_factory=list)
    special_application: bool = False   # 不符合但可依第 8 條提專案申請
    missing: list[str] = field(default_factory=list)   # 資訊不足、還無法判斷的項目

    @property
    def failed(self) -> list[Check]:
        return [c for c in self.checks if not c.passed]


def add_months(d: date, months: int) -> date:
    """加月份；目標月份沒有那一天時，用該月最後一天。"""
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(y, m, day)
        except ValueError:
            continue
    raise AssertionError("unreachable")


def period_end_exclusive(start: date, years: int) -> date:
    """從 start 起算 years 年，回傳「期間屆滿後的第一天」。

    依民法第 121 條，期間在相當於起算日的前一日屆滿；
    沒有相當日時（2/29 起算遇到平年），在該月末日屆滿，所以隔天是 3/1。
    """
    try:
        return start.replace(year=start.year + years)
    except ValueError:  # 2/29 → 平年
        return date(start.year + years, 3, 1)


def amount_for(item: AidItem, income: Income) -> int:
    return {
        Income.LOW: item.amount_low_income,
        Income.MID_LOW: item.amount_mid_low_income,
        Income.GENERAL: item.amount_general,
    }[income]


def check_residency(app: Application) -> Check | None:
    if app.has_disability_card and app.days_in_country_last_year is None:
        return None
    ok = app.has_disability_card and app.days_in_country_last_year > MIN_DAYS_IN_COUNTRY
    if not app.has_disability_card:
        msg = "需領有身心障礙證明"
    elif not ok:
        msg = (f"最近一年居住國內需超過 {MIN_DAYS_IN_COUNTRY} 日，"
               f"目前為 {app.days_in_country_last_year} 日")
    else:
        msg = "領有身心障礙證明，且最近一年居住國內超過 183 日"
    return Check("補助對象", ok, msg, f"{LAW}第6條")


def check_prior_approval(app: Application) -> Check:
    if app.purchased_before_approval:
        return Check("事前申請", False, "核定前就先購買輔具，不予補助", f"{LAW}第16條")
    return Check("事前申請", True, "尚未購買，符合先申請、核定後再購買", f"{LAW}第16條")


def check_min_years(item: AidItem, app: Application, history: list[PastGrant]) -> Check:
    citation = f"{LAW}第7條第3項"
    same = [g for g in history if g.item_no == item.item_no and not g.medical]
    if not same:
        return Check("使用年限", True, "過去沒有補助過此項目", citation)
    last = max(same, key=lambda g: g.approved_on)

    if item.min_years_text == "終身一次":
        return Check("使用年限", False,
                     f"此項目終身補助一次，已於 {last.approved_on} 核定過", citation)
    if item.min_years is None:  # 「不適用」：基準表未訂年限
        return Check("使用年限", True, "此項目未訂最低使用年限", citation)

    next_ok = period_end_exclusive(last.approved_on, int(item.min_years))
    if app.apply_on >= next_ok:
        return Check("使用年限", True,
                     f"前次 {last.approved_on} 核定，已滿 {item.min_years_text} 年", citation)
    return Check("使用年限", False,
                 f"前次 {last.approved_on} 核定，最低使用年限 {item.min_years_text} 年，"
                 f"{next_ok} 起才能再申請", citation)


def check_item_count(app: Application, history: list[PastGrant]) -> Check:
    """每二年度 4 項：去年加今年核定且已請款的項目，這次申請算第幾項。"""
    citation = f"{LAW}第7條第3項、第4項"
    years = {app.apply_on.year, app.apply_on.year - 1}
    counted = [g for g in history if g.approved_on.year in years and g.claimed and not g.recycled]
    n = len(counted)
    span = f"{app.apply_on.year - 1} 至 {app.apply_on.year} 年度"
    if n >= MAX_ITEMS_PER_TWO_YEARS:
        return Check("二年度項數", False,
                     f"{span}已核定 {n} 項（含醫療輔具），已達 {MAX_ITEMS_PER_TWO_YEARS} 項上限",
                     citation)
    return Check("二年度項數", True,
                 f"{span}已核定 {n} 項（含醫療輔具），這次是第 {n + 1} 項", citation)


def check_document(app: Application) -> Check | None:
    if app.document_issued_on is None:
        return None
    citation = f"{LAW}第9條第1項第2款"
    deadline = add_months(app.document_issued_on, DOCUMENT_VALID_MONTHS)
    if app.apply_on <= deadline:
        return Check("證明文件效期", True,
                     f"診斷證明書或評估報告書於 {app.document_issued_on} 開立，在 3 個月內",
                     citation)
    return Check("證明文件效期", False,
                 f"診斷證明書或評估報告書於 {app.document_issued_on} 開立，已超過 3 個月，需重新開立",
                 citation)


# 這些規則不符合時，可依第 8 條提專案申請
SPECIAL_APPLICATION_RULES = {"使用年限", "二年度項數", "補助對象"}


def check_eligibility(item: AidItem, app: Application,
                      history: list[PastGrant] | None = None) -> EligibilityResult:
    history = history or []
    missing = []
    residency = check_residency(app)
    if residency is None:
        missing.append("最近一年居住國內的天數（第6條：需超過 183 日）")
    checks = [c for c in (
        residency,
        check_prior_approval(app),
        check_min_years(item, app, history),
        check_item_count(app, history),
        check_document(app),
    ) if c is not None]

    failed = {c.rule for c in checks if not c.passed}
    # 已經有不符合的規則就能下結論；全部通過但有缺資訊時，還不能說符合
    eligible = not failed and not missing
    # 先買才申請不能補救；其餘只要都屬可專案申請的規則，就提示第 8 條
    special = bool(failed) and failed <= SPECIAL_APPLICATION_RULES
    return EligibilityResult(
        item_no=item.item_no,
        item_name=item.name,
        eligible=eligible,
        amount=amount_for(item, app.income) if eligible else None,
        checks=checks,
        special_application=special,
        missing=missing,
    )
