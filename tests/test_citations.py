"""出處挑選與合併。"""

from app.citations import AID_TABLE_URL, format_numbers, pick_citations

LAW = "https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=D0050060"


def hit(title, url=LAW):
    return {"title": title, "content": "", "source_url": url}


def test_format_numbers():
    assert format_numbers({14, 15, 16, 17, 18, 21}) == "14至18、21"
    assert format_numbers({14, 15}) == "14、15"
    assert format_numbers({84}) == "84"


def test_only_mentioned_and_grouped():
    answer = "依第 14、16 條，電動輪椅（項次 14、15）與配件（項次 16 至 21）……"
    results = [
        ("search_regulations", [hit("身心障礙者輔具費用補助辦法 第16條"),
                                hit("身心障礙者輔具費用補助辦法 第14條"),
                                hit("身心障礙者輔具費用補助辦法 第3條")]),     # 沒提到，不列
        ("lookup_aid_item", {"found": True, "items": [{"item_no": n, "name": "x"} for n in range(14, 24)]}),
    ]
    assert pick_citations(answer, results) == [
        {"title": "臺南市身心障礙者輔具費用補助基準表 項次14至21", "url": AID_TABLE_URL},
        {"title": "身心障礙者輔具費用補助辦法 第14、16條", "url": LAW},
    ]


def test_tainan_points_and_guides():
    answer = "依審核作業要點第五點，請見「辦理作業流程」"
    results = [("search_regulations", [
        hit("臺南市政府辦理身心障礙者輔具費用補助審核作業要點 第五點", "https://a"),
        hit("臺南市社會局 身心障礙者輔具費用補助說明：辦理作業流程", "https://b"),
        hit("臺南市社會局 身心障礙者輔具費用補助說明：應備文件", "https://b"),
    ])]
    assert pick_citations(answer, results) == [
        {"title": "臺南市政府辦理身心障礙者輔具費用補助審核作業要點 第五點", "url": "https://a"},
        {"title": "臺南市社會局 身心障礙者輔具費用補助說明：辦理作業流程", "url": "https://b"},
    ]


def test_aid_rules_chunk_folds_into_table():
    answer = "助聽器進階型（項次 84）"
    results = [("search_regulations", [hit("輔具費用補助基準表 項次82至85（助聽器）：其他規定", AID_TABLE_URL)])]
    assert pick_citations(answer, results) == [
        {"title": "臺南市身心障礙者輔具費用補助基準表 項次84", "url": AID_TABLE_URL}]
