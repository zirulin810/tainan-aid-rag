"""從回答裡找出提到的法條與項次，挑出要附給民眾的出處連結。

工具查到的資料通常比回答用到的多（檢索一次回 5 段），
只附「回答裡真的有提到」的出處，連結才有意義。
"""

import re

AID_TABLE_URL = "https://sab.tainan.gov.tw/News_Content.aspx?n=21384&s=4378408"
AID_TABLE_NAME = "臺南市身心障礙者輔具費用補助基準表"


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


def _mentioned(title: str, answer: str, articles: set[int], items: set[int]) -> bool:
    """這個檢索段落有沒有被回答用到。"""
    if m := re.search(r"第(\d+)條$", title):                  # 法規：看條號
        return int(m.group(1)) in articles
    if m := re.search(r"項次(\d+)(?:至(\d+))?", title):       # 基準表規定：看項次
        lo, hi = int(m.group(1)), int(m.group(2) or m.group(1))
        return bool(items & set(range(lo, hi + 1)))
    if m := re.search(r"(第[一二三四五六七八九十]+點)$", title):  # 臺南市要點：看點次
        return m.group(1) in _compact(answer)
    if "：" in title:                                          # 說明頁：看段落名稱
        return _compact(title.split("：")[-1]) in _compact(answer)
    return False


def pick_citations(answer: str, tool_results: list[tuple[str, object]]) -> list[dict]:
    """從工具結果挑出回答有提到的出處，回傳 [{title, url}]，不重複。"""
    articles, items = articles_in(answer), items_in(answer)
    out: dict[str, str] = {}
    for tool, result in tool_results:
        if tool == "search_regulations" and isinstance(result, list):
            for hit in result:
                if _mentioned(hit["title"], answer, articles, items):
                    out.setdefault(hit["title"], hit["source_url"])
        elif tool == "lookup_aid_item" and isinstance(result, dict) and result.get("found"):
            for it in result["items"]:
                if it["item_no"] in items:
                    out.setdefault(f"{AID_TABLE_NAME} 項次{it['item_no']} {it['name']}", AID_TABLE_URL)
    return [{"title": t, "url": u} for t, u in out.items()]
