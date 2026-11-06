"""解析台南市版「身心障礙者輔具費用補助基準表」PDF，產出 JSON 並寫入 aid_items。

用法：
    uv run python -m ingest.parse_table            # 解析並寫入資料庫
    uv run python -m ingest.parse_table --skip-db  # 只產出 JSON

輸出：
    data/processed/aid_items.json         通過驗證的項次
    data/processed/aid_items_errors.json  驗證失敗的列與原因（不靜默略過）
"""

import argparse
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber
from pydantic import ValidationError

from app.models import AidItem

PDF_PATH = Path("data/raw/tainan/身心障礙者輔具費用補助基準表1120101.pdf")
OUT_DIR = Path("data/processed")

# 表格欄位順序
COL_CATEGORY, COL_NO, COL_NAME, COL_LOW, COL_MID, COL_GENERAL, COL_YEARS, COL_ASSESSOR, COL_RULES = range(9)

HEADER_RULES = "補助相關規定"
ENUM_LINE = re.compile(r"^\s*([一二三四五六七八九十]+、|[（(]\s*[一二三四五六七八九十]+\s*[）)])")


@dataclass
class RawRow:
    page: int
    cells: list[str]
    rules_lines: list[str] = field(default_factory=list)  # 只有每組第一個項次會有
    group_head: "RawRow | None" = None                   # 共用同一格規定的第一個項次


def squash(text: str | None) -> str:
    """去掉 PDF 換行與空白；用於名稱、類別等短欄位。"""
    return re.sub(r"\s+", "", text or "")


def join_rules(lines: list[str]) -> str:
    """PDF 會在句子中間斷行；接回去，只在「一、」「(一)」等條列開頭保留換行。"""
    out: list[str] = []
    for line in "\n".join(lines).split("\n"):
        line = line.strip()
        if not line:
            continue
        if out and not ENUM_LINE.match(line):
            out[-1] += line
        else:
            out.append(line)
    return "\n".join(out)


def parse_int(text: str) -> int:
    return int(squash(text).replace(",", ""))


def parse_years(text: str) -> float | None:
    """數字年限轉 float；「不適用」等文字回傳 None，交給模型檢查是否為已知原文。"""
    try:
        return float(squash(text))
    except ValueError:
        return None


def extract_rows(pdf_path: Path) -> list[RawRow]:
    """把每頁表格攤平成項次列。

    「補助相關規定」常是多個項次共用一格（合併儲存格只出現在第一列），
    而且會跨頁：續接文字可能出現在表頭格或沒有項次的列。
    依閱讀順序把續接文字掛回最近一組。
    """
    rows: list[RawRow] = []
    group_head: RawRow | None = None  # 目前這組規定的第一個項次

    with pdfplumber.open(pdf_path) as pdf:
        for page_no, page in enumerate(pdf.pages, start=1):
            for table in page.extract_tables():
                for cells in table:
                    cells = [(c or "") for c in cells]
                    if len(cells) < 9:
                        continue
                    first, item_no, rules = cells[0], cells[COL_NO].strip(), cells[COL_RULES]

                    if first.strip().startswith("附註"):
                        return rows
                    if squash(cells[COL_NO]) == "項次" or squash(cells[COL_LOW]).startswith("低收入"):
                        # 表頭：補助相關規定那格可能夾帶上一頁的續接文字
                        tail = rules.split(HEADER_RULES, 1)[-1] if HEADER_RULES in rules else ""
                        if tail.strip() and group_head:
                            group_head.rules_lines.append(tail)
                        continue

                    if not item_no:
                        # 跨頁接續列：上一頁最後一個項次的名稱、類別可能斷在這裡
                        if rows:
                            for col in (COL_CATEGORY, COL_NAME):
                                if cells[col].strip():
                                    rows[-1].cells[col] += cells[col]
                        if rules.strip() and group_head:
                            group_head.rules_lines.append(rules)
                        continue

                    row = RawRow(page=page_no, cells=cells)
                    if rules.strip():
                        row.rules_lines.append(rules)
                        group_head = row
                    row.group_head = group_head
                    rows.append(row)
    return rows


def to_record(row: RawRow) -> dict:
    c = row.cells
    raw_name = squash(c[COL_NAME])
    head = row.group_head
    return {
        "item_no": parse_int(c[COL_NO]),
        "category": squash(c[COL_CATEGORY]),
        "name": raw_name.lstrip("※"),
        "amount_low_income": parse_int(c[COL_LOW]),
        "amount_mid_low_income": parse_int(c[COL_MID]),
        "amount_general": parse_int(c[COL_GENERAL]),
        "full_subsidy": raw_name.startswith("※"),
        "min_years": parse_years(c[COL_YEARS]),
        "min_years_text": squash(c[COL_YEARS]),
        "assessor": re.sub(r"類(?=[甲乙丙丁戊])", "類、", squash(c[COL_ASSESSOR])),
        "rules": join_rules(head.rules_lines) if head else "",
    }


def parse(pdf_path: Path = PDF_PATH) -> tuple[list[AidItem], list[dict]]:
    items: list[AidItem] = []
    errors: list[dict] = []
    for row in extract_rows(pdf_path):
        try:
            items.append(AidItem(**to_record(row)))
        except (ValueError, ValidationError) as e:
            errors.append({"page": row.page, "cells": [squash(x) for x in row.cells[:8]], "error": str(e)})

    # 項次應該從 1 連續編到最後一號、不重複
    numbers = [i.item_no for i in items] + [
        int(e["cells"][COL_NO]) for e in errors if e["cells"][COL_NO].isdigit()
    ]
    expected = set(range(1, max(numbers, default=0) + 1))
    if missing := sorted(expected - set(numbers)):
        errors.append({"error": f"缺少項次：{missing}"})
    if dupes := sorted({n for n in numbers if numbers.count(n) > 1}):
        errors.append({"error": f"重複項次：{dupes}"})
    return items, errors


def load_db(items: list[AidItem]) -> None:
    from app.db import connect

    cols = list(AidItem.model_fields)
    sql = (
        f"insert into aid_items ({', '.join(cols)}) values ({', '.join(['%s'] * len(cols))}) "
        f"on conflict (item_no) do update set "
        + ", ".join(f"{c} = excluded.{c}" for c in cols if c != "item_no")
    )
    with connect() as conn:
        conn.cursor().executemany(sql, [tuple(i.model_dump().values()) for i in items])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip-db", action="store_true", help="只產出 JSON，不寫入資料庫")
    args = ap.parse_args()

    items, errors = parse()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "aid_items.json").write_text(
        json.dumps([i.model_dump() for i in items], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT_DIR / "aid_items_errors.json").write_text(
        json.dumps(errors, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"通過 {len(items)} 筆，錯誤 {len(errors)} 筆")
    if not args.skip_db:
        load_db(items)
        print(f"已寫入資料庫 aid_items：{len(items)} 筆")


if __name__ == "__main__":
    main()
