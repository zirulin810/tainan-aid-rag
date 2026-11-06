"""共用資料模型。"""

from pydantic import BaseModel, Field, model_validator

# 基準表裡出現過、確認是原文而非解析錯誤的非數字年限
NON_NUMERIC_MIN_YEARS = {"不適用", "終身一次"}


class AidItem(BaseModel):
    """補助基準表的一個項次（台南市社會局版，含三種福利身分金額）。"""

    item_no: int = Field(ge=1)
    category: str = Field(min_length=1)
    name: str = Field(min_length=1)
    amount_low_income: int = Field(ge=0)
    amount_mid_low_income: int = Field(ge=0)
    amount_general: int = Field(ge=0)
    full_subsidy: bool              # 加註 ※：各身分皆全額補助
    min_years: float | None = Field(default=None, gt=0)  # 最低使用年限；非數字時為 None
    min_years_text: str             # 年限原文，例如 "3"、"不適用"、"終身一次"
    assessor: str                   # 甲類／乙類／不需評估
    rules: str = Field(min_length=1)

    @model_validator(mode="after")
    def check_name_parentheses(self) -> "AidItem":
        # 名稱跨頁被截斷時，常會留下沒關上的括號
        if self.name.count("(") != self.name.count(")"):
            raise ValueError(f"名稱括號不成對，可能被截斷：{self.name!r}")
        return self

    @model_validator(mode="after")
    def check_min_years(self) -> "AidItem":
        if self.min_years is None and self.min_years_text not in NON_NUMERIC_MIN_YEARS:
            raise ValueError(f"無法辨識的最低使用年限：{self.min_years_text!r}")
        return self

    @model_validator(mode="after")
    def check_amounts(self) -> "AidItem":
        # 依補助辦法：※ 項目三種身分同額；其餘一般戶不會比中低收、低收多
        if self.full_subsidy:
            if not (self.amount_low_income == self.amount_mid_low_income == self.amount_general):
                raise ValueError("※ 全額補助項目的三欄金額應相同")
        elif not (self.amount_low_income >= self.amount_mid_low_income >= self.amount_general):
            raise ValueError("金額應為 低收入戶 >= 中低收入戶 >= 一般戶")
        return self
