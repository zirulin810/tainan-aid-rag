"""解析長照「照顧組合表」（長期照顧服務申請及給付辦法附表四）的輔具 E 碼與居家無障礙 F 碼。

長照是另一套制度：由長照管理中心評估「長照需要等級」，輔具與居家無障礙改善 3 年有一筆額度，
每個品項有租賃或購置的給付上限，民眾再依身分自付一定比率（部分負擔）。

用法：
    uv run python -m ingest.parse_ltc            # 解析並寫入資料庫
    uv run python -m ingest.parse_ltc --skip-db  # 只產出 JSON

輸出：
    data/processed/ltc_items.json   各品項
    data/processed/ltc_rules.txt    通則（之後切塊進知識庫）
"""

import argparse
import json
import re
from pathlib import Path

import pdfplumber
from pydantic import ValidationError

from app.models import LtcItem
from ingest.parse_table import join_rules, squash

PDF_PATH = Path("data/raw/長照/附表四_照顧組合表.PDF")
OUT_DIR = Path("data/processed")
FIRST_PAGE = 32  # 輔具及居家無障礙環境改善服務從第 32 頁開始

COL_CODE, COL_NAME, COL_PAY, COL_RULES, COL_RENT, COL_BUY, COL_YEARS = range(7)
CODE = re.compile(r"^[EF][A-Z]\d{2}$")

# 這份 PDF 的通則有幾個字是內嵌字型的字碼，抽不出中文。
# 對照同頁上下文還原：(cid:41)(cid:71)(cid:33)(cid:4856)(cid:42) 是「(F 碼)」，
# 可見字碼是 ASCII 加 1；四個中文字碼出現在「居家無障礙＿＿＿＿(F 碼)」的位置，是「環境改善」
CID_FIXES = {
    "(cid:5449)": "環", "(cid:4316)": "境", "(cid:1519)": "改", "(cid:3667)": "善",
    "(cid:41)": "(", "(cid:71)": "F", "(cid:33)": " ", "(cid:4856)": "碼", "(cid:42)": ")",
}

# 原文的錯漏（對照前後項次的寫法）：FA33 少了右括號
NAME_FIXES = {"居家無障礙修繕-改善高低差(高度超過三十公分(單處)": "居家無障礙修繕-改善高低差(高度超過三十公分)(單處)"}

# 長照給付辦法附表二：第二組給付項目（115 年 7 月 1 日起可擇一申請）
GROUP2 = {"EA01", "EB01", "EB02", "EB03"} | {f"FA{n:02d}" for n in range(8, 45)}


def fix_cid(text: str) -> str:
    for cid, ch in CID_FIXES.items():
        text = text.replace(cid, ch)
    if "(cid:" in text:
        raise ValueError(f"還有沒對照到的字碼：{re.findall(r'[(]cid:\d+[)]', text)}")
    return text


def money(text: str) -> int | None:
    t = squash(text).replace(",", "")
    return None if t == "不適用" else int(t)


def years(text: str) -> float | None:
    t = squash(text)
    return None if t == "不適用" else float(t)


def extract(pdf_path: Path = PDF_PATH) -> tuple[list[dict], str]:
    rows: list[dict] = []
    general = ""
    head: dict | None = None  # 共用同一格「組合內容及說明」的第一個品項
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages[FIRST_PAGE - 1:]:
            for table in page.extract_tables():
                for cells in table:
                    cells = [fix_cid(c or "") for c in cells]
                    if len(cells) < 7:
                        continue
                    code = squash(cells[COL_CODE])
                    if code.startswith("輔具及居家無障礙環境改善服務"):
                        general = cells[COL_CODE]
                        continue
                    if code == "碼別":
                        continue
                    if not code:
                        # 跨頁續接：名稱、給付方式、說明斷到下一頁
                        if rows:
                            rows[-1]["name"] += squash(cells[COL_NAME])
                            rows[-1]["pay"] += squash(cells[COL_PAY])
                        if cells[COL_RULES].strip() and head:
                            head["rules_lines"].append(cells[COL_RULES])
                        continue
                    if not CODE.match(code):
                        raise ValueError(f"看不懂的碼別：{code!r}")
                    row = {"code": code, "name": squash(cells[COL_NAME]), "pay": squash(cells[COL_PAY]),
                           "cells": cells, "rules_lines": []}
                    if cells[COL_RULES].strip():
                        row["rules_lines"].append(cells[COL_RULES])
                        head = row
                    row["head"] = head
                    rows.append(row)
    return rows, general


def to_item(row: dict) -> LtcItem:
    c = row["cells"]
    return LtcItem(
        code=row["code"],
        name=NAME_FIXES.get(row["name"], row["name"]),
        payment=row["pay"],
        rent_limit=money(c[COL_RENT]),
        buy_limit=money(c[COL_BUY]),
        min_years=years(c[COL_YEARS]),
        group2=row["code"] in GROUP2,
        rules=join_rules(row["head"]["rules_lines"]),
    )


def general_rules(text: str) -> str:
    """通則：去掉表頭殘留，接回斷行。"""
    text = text.split("通則：", 1)[-1]
    return join_rules(text.splitlines())


def parse(pdf_path: Path = PDF_PATH) -> tuple[list[LtcItem], str]:
    rows, general = extract(pdf_path)
    items = []
    for row in rows:
        try:
            items.append(to_item(row))
        except (ValueError, ValidationError) as e:
            raise ValueError(f"{row['code']} 解析失敗：{e}") from e
    codes = [i.code for i in items]
    if len(codes) != len(set(codes)):
        raise ValueError("碼別重複")
    return items, general_rules(general)


def load_db(items: list[LtcItem]) -> None:
    from app.db import connect

    cols = list(LtcItem.model_fields)
    with connect() as conn, conn.transaction():
        conn.execute("delete from ltc_items")
        conn.cursor().executemany(
            f"insert into ltc_items ({', '.join(cols)}) values ({', '.join(['%s'] * len(cols))})",
            [tuple(i.model_dump().values()) for i in items],
        )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip-db", action="store_true", help="只產出 JSON，不寫入資料庫")
    args = ap.parse_args()
    items, general = parse()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "ltc_items.json").write_text(
        json.dumps([i.model_dump() for i in items], ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT_DIR / "ltc_rules.txt").write_text(general, encoding="utf-8")
    e = sum(i.code.startswith("E") for i in items)
    print(f"長照照顧組合表：E 碼 {e} 項、F 碼 {len(items) - e} 項")
    if not args.skip_db:
        load_db(items)
        print(f"已寫入資料庫 ltc_items：{len(items)} 筆")


if __name__ == "__main__":
    main()
