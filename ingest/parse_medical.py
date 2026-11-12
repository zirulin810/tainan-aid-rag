"""解析衛福部「醫療復健費用及醫療輔具補助標準」附表，產出 JSON 並寫入 medical_items。

醫療輔具（抽痰機、氧氣製造機、呼吸器、壓力衣等）由衛生局受理，跟社會局的輔具基準表是兩套制度，
但同樣分低收入戶、中低收入戶、一般戶三欄金額，所以解析方式跟 ingest.parse_table 很像。

用法：
    uv run python -m ingest.parse_medical            # 解析並寫入資料庫
    uv run python -m ingest.parse_medical --skip-db  # 只產出 JSON

輸出：data/processed/medical_items.json
"""

import argparse
import json
import re
from pathlib import Path

import pdfplumber
from pydantic import ValidationError

from app.models import MedicalItem
from ingest.parse_table import join_rules, parse_int, squash

PDF_PATH = Path("data/raw/醫療輔具/附表_醫療復健費用及醫療輔具補助標準.PDF")
OUT = Path("data/processed/medical_items.json")

COL_NO, COL_NAME, COL_LOW, COL_MID, COL_GENERAL, COL_YEARS, COL_RULES = range(7)
SECTIONS = {"一、醫療復健費用": "醫療復健費用", "二、醫療輔具": "醫療輔具"}


def parse_years(text: str) -> float | None:
    """「3」→ 3、「6個月」→ 0.5；「終身一次」或空白 → None。"""
    t = squash(text)
    if m := re.fullmatch(r"(\d+)個月", t):
        return int(m.group(1)) / 12
    try:
        return float(t)
    except ValueError:
        return None


def extract_rows(pdf_path: Path = PDF_PATH) -> list[dict]:
    """把表格攤平成一列一個品項。

    「補助條件」常由好幾個品項共用一格（合併儲存格只出現在第一列），而且會跨頁；
    沒有編碼的列是上一列的續接（名稱或條件斷到下一頁）。
    """
    rows: list[dict] = []
    section = ""
    head: dict | None = None  # 目前這組補助條件的第一個品項
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                for cells in table:
                    cells = [(c or "") for c in cells]
                    if len(cells) < 7:
                        continue
                    first = squash(cells[0])
                    if first in SECTIONS:
                        section = SECTIONS[first]
                        continue
                    if first == "編碼" or first.startswith("備註"):
                        continue
                    rules = cells[COL_RULES]
                    if not first:
                        if rows and squash(cells[COL_NAME]):
                            rows[-1]["name"] += squash(cells[COL_NAME])
                        if rules.strip() and head:
                            head["rules_lines"].append(rules)
                        continue
                    row = {"section": section, "no": int(first), "name": squash(cells[COL_NAME]),
                           "cells": cells, "rules_lines": []}
                    if rules.strip():
                        row["rules_lines"].append(rules)
                        head = row
                    row["head"] = head
                    rows.append(row)
    return rows


def to_item(row: dict) -> MedicalItem:
    c = row["cells"]
    years = squash(c[COL_YEARS])
    return MedicalItem(
        section=row["section"],
        no=row["no"],
        name=row["name"],
        amount_low_income=parse_int(c[COL_LOW]),
        amount_mid_low_income=parse_int(c[COL_MID]),
        amount_general=parse_int(c[COL_GENERAL]),
        min_years=parse_years(years),
        min_years_text=years or "不適用",
        rules=join_rules(row["head"]["rules_lines"]) if row["head"] else "",
    )


def parse(pdf_path: Path = PDF_PATH) -> list[MedicalItem]:
    """解析失敗就直接報錯：只有 25 項，寧可停下來修，不要漏資料。"""
    items = []
    for row in extract_rows(pdf_path):
        try:
            items.append(to_item(row))
        except (ValueError, ValidationError) as e:
            raise ValueError(f"{row['section']} 編碼 {row['no']} 解析失敗：{e}") from e
    for section in SECTIONS.values():
        nos = [i.no for i in items if i.section == section]
        if nos != list(range(1, len(nos) + 1)):
            raise ValueError(f"{section} 編碼不連續：{nos}")
    return items


def load_db(items: list[MedicalItem]) -> None:
    from app.db import connect

    cols = list(MedicalItem.model_fields)
    with connect() as conn, conn.transaction():
        conn.execute("delete from medical_items")
        conn.cursor().executemany(
            f"insert into medical_items ({', '.join(cols)}) values ({', '.join(['%s'] * len(cols))})",
            [tuple(i.model_dump().values()) for i in items],
        )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip-db", action="store_true", help="只產出 JSON，不寫入資料庫")
    args = ap.parse_args()
    items = parse()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps([i.model_dump() for i in items], ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"醫療輔具補助標準：{len(items)} 項")
    if not args.skip_db:
        load_db(items)
        print(f"已寫入資料庫 medical_items：{len(items)} 筆")


if __name__ == "__main__":
    main()
