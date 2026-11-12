"""2026-11 補充的資料：醫療輔具、長照輔具、對照表、鑑定代碼、區公所。

每個函式回傳一串 (doc_type, title, content, source_url, effective_date)，由 ingest.load_chunks 統一切塊入庫。

標題寫法和 app.citations 對應：
- 「文件名：段落名」：回答裡提到段落名（例如「輪椅」「氧氣製造機」「永康區」）時才附這個出處
- 「文件名 第N條」「文件名 第N點」：沿用法規的條號與點次
"""

import json
import re
from datetime import date
from pathlib import Path

import pdfplumber

from ingest.chunking import join_broken_lines

RAW = Path("data/raw")
PROCESSED = Path("data/processed")
SAB_URL = "https://sab.tainan.gov.tw/News_Content.aspx?n=21384&s=4378408"
MEDICAL_LAW_URL = "https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=L0020178"
LTC_LAW_URL = "https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=L0070059"
HEALTH_URL = "https://health.tainan.gov.tw/warehouse/D9F30DCD-E7B9-41FB-9D8B-C68B351F360A/F_1679041250743e.pdf"
ICF_URL = "https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=L0020020"
CATEGORY_URL = "https://www.sw.ntpc.gov.tw/userfiles/1102300/files/1_Classification_Contrast.odt"
DISTRICT_URL = "https://data.gov.tw/dataset/139705"

Doc = tuple[str, str, str, str, date | None]


def _short(name: str) -> str:
    """「輪椅-非輕量化量產型」→「輪椅」：當作出處標題的段落名，回答裡容易出現。"""
    return re.split(r"[-（(]", name, maxsplit=1)[0]


def _sections(text: str) -> list[tuple[str, str]]:
    """依【標題】切段，略過【說明】（檔案來源註記）。"""
    out = []
    for m in re.finditer(r"【(.+?)】\n(.*?)(?=\n【|\Z)", text, flags=re.S):
        if m.group(1) != "說明":
            out.append((m.group(1), m.group(2).strip()))
    return out


# ---------- 醫療輔具 ----------

def medical() -> list[Doc]:
    items = json.loads((PROCESSED / "medical_items.json").read_text(encoding="utf-8"))
    docs: list[Doc] = []
    groups: dict[str, list[dict]] = {}
    for it in items:
        groups.setdefault(it["rules"], []).append(it)
    for rules, members in groups.items():
        lines = [f"{m['section']}編碼{m['no']} {m['name']}：低收入戶最高 {m['amount_low_income']:,} 元、"
                 f"中低收入戶 {m['amount_mid_low_income']:,} 元、一般戶 {m['amount_general']:,} 元，"
                 f"最低使用年限 {m['min_years_text']}" for m in members]
        first, last = members[0]["no"], members[-1]["no"]
        span = f"{members[0]['section']}編碼{first}" + (f"至{last}" if last != first else "")
        title = f"醫療復健費用及醫療輔具補助標準 {span}：{_short(members[0]['name'])}"
        docs.append(("medical_rules", title, "\n".join(lines) + "\n補助條件：\n" + rules,
                     MEDICAL_LAW_URL, date(2021, 6, 17)))
    guide = (RAW / "醫療輔具" / "臺南市衛生局_醫療輔具申請與核銷說明.txt").read_text(encoding="utf-8")
    for heading, body in _sections(guide):
        docs.append(("guide", f"臺南市衛生局 醫療輔具補助說明：{heading}", body, HEALTH_URL, date(2023, 2, 1)))
    return docs


# ---------- 長照 ----------

def ltc() -> list[Doc]:
    items = json.loads((PROCESSED / "ltc_items.json").read_text(encoding="utf-8"))
    docs: list[Doc] = []
    general = (PROCESSED / "ltc_rules.txt").read_text(encoding="utf-8")
    docs.append(("ltc_rules", "長照照顧組合表 輔具及居家無障礙通則：居家無障礙", general, LTC_LAW_URL,
                 date(2025, 6, 19)))
    groups: dict[str, list[dict]] = {}
    for it in items:
        groups.setdefault(it["rules"], []).append(it)
    for rules, members in groups.items():
        def price(m: dict) -> str:
            parts = []
            if m["buy_limit"]:
                parts.append(f"購置上限 {m['buy_limit']:,} 元")
            if m["rent_limit"]:
                parts.append(f"租賃每月上限 {m['rent_limit']:,} 元")
            years = f"，購置最低使用年限 {m['min_years']:g} 年" if m["min_years"] else ""
            return f"{m['code']} {m['name']}（{m['payment']}）：{'、'.join(parts)}{years}"
        span = members[0]["code"] + (f"至{members[-1]['code']}" if len(members) > 1 else "")
        title = f"長照照顧組合表 {span}：{_short(members[0]['name'])}"
        docs.append(("ltc_rules", title, "\n".join(price(m) for m in members) + "\n組合內容及說明：\n" + rules,
                     LTC_LAW_URL, date(2025, 6, 19)))
    summary = (RAW / "長照" / "輔具額度與部分負擔_整理.txt").read_text(encoding="utf-8")
    for heading, body in _sections(summary):
        docs.append(("guide", f"長照輔具額度與部分負擔：{heading}", body, LTC_LAW_URL, date(2025, 6, 19)))
    return docs


# ---------- 對照表 ----------

def _numbers(cell: str) -> list[str]:
    return re.findall(r"[A-Z]{2}\d{2}|\d+", cell or "")


def _comparison(path: Path, doc: str, cols: tuple[int, int, int, int], other_label: str,
                other_names: dict[str, str] | None) -> list[Doc]:
    """對照表：依「對應原則」分組，每組寫成一段。

    cols：(身障新制項次欄, 對照項次或碼別欄, 對照項目名稱欄, 對應原則欄)。
    合併儲存格只出現在第一列，所以有原則文字的列開新組，其餘列歸到目前這組；
    沒有項次也沒有碼別、只有原則文字的列，是上一頁原則的續接。
    """
    aid = {str(i["item_no"]): i["name"] for i in json.loads((PROCESSED / "aid_items.json").read_text(encoding="utf-8"))}
    c_new, c_other, c_other_name, c_rule = cols
    groups: list[dict] = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                for cells in table:
                    cells = [c or "" for c in cells]
                    new, other = _numbers(cells[c_new]), _numbers(cells[c_other])
                    rule = cells[c_rule].strip()
                    if not new and not other:
                        if rule and groups and not re.search(r"項次|對應原則|新制|舊制", rule):
                            groups[-1]["rule"] += "\n" + rule
                        continue
                    if rule or not groups:
                        groups.append({"new": [], "other": [], "other_text": [], "rule": rule})
                    g = groups[-1]
                    g["new"] += new
                    g["other"] += other
                    if other and not other_names:
                        g["other_text"].append(re.sub(r"\s+", "", cells[c_other_name]))
    docs: list[Doc] = []
    for g in groups:
        new_names = [f"項次{n} {aid.get(n, '')}" for n in g["new"]]
        if other_names:
            other = [f"{c} {other_names.get(c, '')}" for c in g["other"]]
        else:
            other = [f"{other_label}項次 {'、'.join(g['other'])}（{'；'.join(g['other_text'])}）"] if g["other"] else []
        rule = join_broken_lines(g["rule"]) or "無。"
        topic = _short(aid.get(g["new"][0], "")) if g["new"] else _short(other_names.get(g["other"][0], "")) if other_names else "其他"
        content = (f"身障輔具新制：{'；'.join(new_names) or '無'}\n"
                   f"{other_label}：{'；'.join(other) or '無'}\n對應原則：{rule}")
        docs.append(("comparison", f"{doc}：{topic}", content, SAB_URL, None))
    # 同一主題（例如好幾組輪椅）合併成一段，避免標題重複
    merged: dict[str, Doc] = {}
    for d in docs:
        if d[1] in merged:
            prev = merged[d[1]]
            merged[d[1]] = (prev[0], prev[1], prev[2] + "\n\n" + d[2], prev[3], prev[4])
        else:
            merged[d[1]] = d
    return list(merged.values())


def comparisons() -> list[Doc]:
    ltc_names = {i["code"]: i["name"] for i in json.loads((PROCESSED / "ltc_items.json").read_text(encoding="utf-8"))}
    return (
        _comparison(RAW / "tainan" / "身障輔具新制與長照輔具現制對照表.pdf", "身障輔具與長照輔具對照表",
                    (0, 4, 6, 8), "長照輔具", ltc_names)
        + _comparison(RAW / "tainan" / "身障輔具新制與舊制對照表.pdf", "身障輔具新制與舊制對照表",
                      (0, 5, 7, 9), "身障輔具舊制", None)
    )


# ---------- 鑑定代碼與障礙類別 ----------

# 附表二甲表格裡抽出的鑑定向度名稱；b167、b330 的儲存格被截斷，依原表補全
ICF_FIXES = {"b167": "語言功能（口語理解、口語表達、閱讀、書寫）", "b330": "言語功能的流暢與節律"}


def icf_codes() -> list[Doc]:
    codes: dict[str, tuple[str, str]] = {}
    category = ""
    path = RAW / "鑑定" / "附表二甲_身體系統構造或功能之類別、鑑定向度、程度分級與基準.PDF"
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                for cells in table:
                    cells = [re.sub(r"\s+", "", c or "") for c in cells]
                    if re.match(r"^[一二三四五六七八]、", cells[0]):
                        category = cells[0]
                    for c in cells:
                        if (m := re.match(r"^([bs]\d{3}[ab]?)(.+)$", c)) and m.group(1) not in codes:
                            codes[m.group(1)] = (ICF_FIXES.get(m.group(1), m.group(2)), category)
    by_cat: dict[str, list[str]] = {}
    for code, (name, cat) in codes.items():
        by_cat.setdefault(cat, []).append(f"{code}：{name}")
    intro = ("輔具補助基準表的補助對象常寫成鑑定代碼，例如 b710a、s750。"
             "b 開頭是身體功能，s 開頭是身體構造；後面的數字是身心障礙鑑定的向度。\n")
    return [("glossary", f"身心障礙鑑定向度代碼：{cat[2:]}", intro + "\n".join(lines), ICF_URL, date(2026, 6, 29))
            for cat, lines in by_cat.items()]


def disability_categories() -> list[Doc]:
    text = (RAW / "鑑定" / "新舊制障礙類別對照_新北市社會局.txt").read_text(encoding="utf-8")
    # 原檔一行一個欄位：「第一類 …」是現制類別，兩位數是舊制代碼，下一行是舊制類別名稱
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    out: list[str] = []
    code = ""
    for l in lines:
        if re.match(r"^第[一二三四五六七八]類", l):
            out.append(f"\n現制{l}，對應舊制：")
        elif l.startswith("依身心障礙者狀況對應"):
            out.append("\n以下舊制類別沒有固定對應，依身心障礙者狀況對應現制第一至八類：")
        elif re.fullmatch(r"\d{2}", l):
            code = l
        elif code and out:
            out.append(f"【{code}】{re.sub(r'\s+', '', l)}")
            code = ""
    content = ("基準表裡【05】這種兩位數代碼是舊制（16 類）身心障礙類別；現在的身心障礙證明是 8 類。對照如下：\n"
               + "\n".join(out).strip())
    return [("glossary", "身心障礙類別新舊制對照：舊制代碼", content, CATEGORY_URL, None)]


# ---------- 區公所 ----------

def districts() -> list[Doc]:
    data = json.loads((RAW / "區公所" / "臺南市37區公所連絡資訊.json").read_text(encoding="utf-8"))["data"]
    docs = []
    for d in data:
        addr = re.sub(r"\([A-Za-z ]+\)$", "", d["地址"])
        docs.append(("contact", f"臺南市區公所連絡資訊：{d['區公所']}",
                     f"臺南市{d['區公所']}公所，地址：{addr}，電話：{d['連絡電話']}（總機，請轉社會課）。"
                     f"身障輔具與醫療輔具補助都向戶籍所在地的區公所申請。", DISTRICT_URL, None))
    return docs


def all_docs() -> list[Doc]:
    return medical() + ltc() + comparisons() + icf_codes() + disability_categories() + districts()
