"""從回答裡找出提到的法條與項次，挑出要附給民眾的出處連結。

工具查到的資料通常比回答用到的多（檢索一次回 5 段），
只附「回答裡真的有提到」的出處，連結才有意義。
"""

import re

AID_TABLE_URL = "https://sab.tainan.gov.tw/News_Content.aspx?n=21384&s=4378408"
AID_TABLE_NAME = "臺南市身心障礙者輔具費用補助基準表"
MEDICAL_TABLE_URL = "https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=L0020178"
MEDICAL_TABLE_NAME = "醫療復健費用及醫療輔具補助標準"
LTC_TABLE_URL = "https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=L0070059"
LTC_TABLE_NAME = "長期照顧服務申請及給付辦法 附表四 照顧組合表"


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


def items_in(text: str) -> set[int]:
    """抓出提到的基準表項次：「項次 14」「項次 14、15」「項次 123 至 127」「基準表第 121 項」。

    「第 7 條第 3 項」的「第 3 項」是法條的項，不是基準表項次，所以前面接「條」的不算。
    """
    found = set()
    t = _compact(text)
    lists = [m.group(1) for m in re.finditer(r"項次([\d、,，至到\-~～和及與]+)", t)]
    lists += [m.group(1) for m in re.finditer(r"(?<!條)第(\d+)項", t)]
    for lst in lists:
        for a, b in re.findall(r"(\d+)(?:[至到\-~～](\d+))?", lst):
            lo, hi = int(a), int(b or a)
            if hi - lo <= 40:
                found |= set(range(lo, hi + 1))
    return found


def articles_in(text: str) -> set[int]:
    """抓出提到的法條：「第 16 條」「第 6、7、8 條」。"""
    found = set()
    for m in re.finditer(r"第([\d、,，和及與]+)條", _compact(text)):
        found |= {int(n) for n in re.findall(r"\d+", m.group(1))}
    return found


def _overlap(content: str, answer: str, n: int = 6) -> int:
    """段落和回答共有幾個不同的 n 字片段。模型會改寫原文，但「身分證或戶口名簿」這種名詞片段會留下來。"""
    a, c = _compact(answer), _compact(content)
    grams = {c[i:i + n] for i in range(len(c) - n + 1)}
    return sum(1 for g in grams if g in a)


MIN_OVERLAP = 6   # 說明頁段落：共有 6 個以上的 6 字片段，才算回答用到它


def _mentioned(title: str, answer: str, articles: set[int], items: set[int], content: str = "") -> bool:
    """這個檢索段落有沒有被回答用到。"""
    if m := re.search(r"第(\d+)條$", title):                  # 法規：看條號
        return int(m.group(1)) in articles
    if m := re.search(r"項次(\d+)(?:至(\d+))?", title):       # 基準表規定：看項次
        lo, hi = int(m.group(1)), int(m.group(2) or m.group(1))
        return bool(items & set(range(lo, hi + 1)))
    if m := re.search(r"(第[一二三四五六七八九十]+點)$", title):  # 臺南市要點：看點次
        return m.group(1) in _compact(answer)
    if "舊制" in title and "舊制" not in answer:               # 新舊制對照：回答有談到舊制才附
        return False
    if "：" in title:                                          # 說明頁：看段落名稱，或內容被改寫引用
        name_hit = _compact(title.split("：")[-1]) in _compact(answer)
        if title.startswith("臺南市區公所連絡資訊"):             # 37 區共用同一句說明，只看區名
            return name_hit
        return name_hit or _overlap(content, answer) >= MIN_OVERLAP
    return False


def format_numbers(nums: set[int]) -> str:
    """{14, 15, 16, 17, 18, 21} → 「14至18、21」"""
    out, run = [], []
    for n in sorted(nums):
        if run and n == run[-1] + 1:
            run.append(n)
            continue
        if run:
            out.append(f"{run[0]}至{run[-1]}" if len(run) > 2 else "、".join(map(str, run)))
        run = [n]
    if run:
        out.append(f"{run[0]}至{run[-1]}" if len(run) > 2 else "、".join(map(str, run)))
    return "、".join(out)


def pick_citations(answer: str, tool_results: list[tuple[str, object]]) -> list[dict]:
    """從工具結果挑出回答有提到的出處，回傳 [{title, url}]。

    同一份文件合併成一筆，例如「基準表 項次14至21」「輔具費用補助辦法 第14、16條」，
    避免出處清單比回答還長。
    """
    articles, items = articles_in(answer), items_in(answer)
    aid_items: set[int] = set()
    grouped: dict[tuple[str, str], list[str]] = {}   # (文件名, 網址) → 條號或點次
    others: dict[str, str] = {}
    medical: list[str] = []   # 回答提到的醫療輔具名稱
    ltc: list[str] = []       # 回答提到的長照碼別

    for tool, result in tool_results:
        if tool == "search_regulations" and isinstance(result, list):
            for hit in result:
                title, url = hit["title"], hit["source_url"]
                if not _mentioned(title, answer, articles, items, hit.get("content", "")):
                    continue
                if m := re.search(r"項次(\d+)(?:至(\d+))?", title):
                    lo, hi = int(m.group(1)), int(m.group(2) or m.group(1))
                    aid_items |= items & set(range(lo, hi + 1))
                elif m := re.match(r"(.+?) (第[\d一二三四五六七八九十]+[條點])$", title):
                    parts = grouped.setdefault((m.group(1), url), [])
                    if m.group(2) not in parts:
                        parts.append(m.group(2))
                else:
                    others.setdefault(title, url)
        elif tool == "lookup_aid_item" and isinstance(result, dict) and result.get("found"):
            aid_items |= {it["item_no"] for it in result["items"]} & items
        elif tool == "lookup_medical_item" and isinstance(result, dict) and result.get("found"):
            a = _compact(answer)
            for it in result["items"]:
                short = re.split(r"[(（]", it["name"], maxsplit=1)[0]   # 「單相陽壓呼吸器(C-PAP…)」→ 前半
                if (short in a or re.search(rf"{it['code']}(?!\d)", a)) and short not in medical:
                    medical.append(short)
        elif tool == "lookup_ltc_item" and isinstance(result, dict) and result.get("found"):
            for it in result["items"]:
                if (it["code"] in answer or _compact(it["name"]) in _compact(answer)) and it["code"] not in ltc:
                    ltc.append(it["code"])

    out = []
    if aid_items:
        out.append({"title": f"{AID_TABLE_NAME} 項次{format_numbers(aid_items)}", "url": AID_TABLE_URL})
    if medical:
        names = "、".join(medical[:3]) + ("等" if len(medical) > 3 else "")
        out.append({"title": f"{MEDICAL_TABLE_NAME}：{names}", "url": MEDICAL_TABLE_URL})
    if ltc:
        codes = "、".join(sorted(ltc)[:6]) + ("等" if len(ltc) > 6 else "")
        out.append({"title": f"{LTC_TABLE_NAME} {codes}", "url": LTC_TABLE_URL})
    for (doc, url), parts in grouped.items():
        nums = [p[1:-1] for p in parts]                  # 「第16條」→「16」
        if all(n.isdigit() for n in nums):
            nums.sort(key=int)
        unit = parts[0][-1]
        out.append({"title": f"{doc} 第{'、'.join(nums)}{unit}", "url": url})
    out += [{"title": t, "url": u} for t, u in others.items()]
    return out
