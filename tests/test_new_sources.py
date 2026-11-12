"""2026-11 補充的資料：醫療輔具標準、長照照顧組合表、對照表、代碼與區公所。不需要資料庫。"""

import pytest

from app.citations import LTC_TABLE_URL, MEDICAL_TABLE_URL, pick_citations
from app.tools.ltc_items import copay
from ingest import extra_docs, parse_ltc, parse_medical


@pytest.fixture(scope="module")
def medical():
    if not parse_medical.PDF_PATH.exists():
        pytest.skip(f"找不到 {parse_medical.PDF_PATH}")
    return {(i.section, i.no): i for i in parse_medical.parse()}


@pytest.fixture(scope="module")
def ltc():
    if not parse_ltc.PDF_PATH.exists():
        pytest.skip(f"找不到 {parse_ltc.PDF_PATH}")
    items, general = parse_ltc.parse()
    return {i.code: i for i in items}, general


# ---------- 醫療輔具 ----------

def test_medical_counts(medical):
    assert sum(s == "醫療復健費用" for s, _ in medical) == 3
    assert sum(s == "醫療輔具" for s, _ in medical) == 22


@pytest.mark.parametrize("no, name, amounts, years", [
    (6, "氧氣製造機", (25000, 18800, 12500), "5"),
    (9, "雙相陽壓呼吸器", (140000, 105000, 70000), "5"),
    (14, "壓力衣-D款項-右手、右腕", (2000, 1500, 1000), "6個月"),   # 名稱跨頁斷開
])
def test_medical_items_match_pdf(medical, no, name, amounts, years):
    it = medical[("醫療輔具", no)]
    assert it.name.startswith(name)
    assert (it.amount_low_income, it.amount_mid_low_income, it.amount_general) == amounts
    assert it.min_years_text == years


def test_medical_years_and_shared_rules(medical):
    assert medical[("醫療輔具", 11)].min_years == 0.5
    assert medical[("醫療復健費用", 1)].min_years_text == "終身一次"
    # 抽痰機那組的補助條件跨頁，四項共用
    assert medical[("醫療輔具", 1)].rules == medical[("醫療輔具", 4)].rules
    assert "可連續抽吸30分鐘" in medical[("醫療輔具", 1)].rules


# ---------- 長照 ----------

def test_ltc_counts(ltc):
    items, _ = ltc
    assert sum(c.startswith("E") for c in items) == 47
    assert sum(c.startswith("F") for c in items) == 29


@pytest.mark.parametrize("code, payment, rent, buy, years", [
    ("EC02", "可租賃可購置", 450, 4000, 3),
    ("EC11", "限租賃", 2500, None, None),
    ("ED07", "可租賃可購置", 2000, 40000, 10),
    ("FA22", "限購置", None, 160, 10),
])
def test_ltc_items_match_pdf(ltc, code, payment, rent, buy, years):
    it = ltc[0][code]
    assert (it.payment, it.rent_limit, it.buy_limit, it.min_years) == (payment, rent, buy, years)


def test_ltc_fixes_and_groups(ltc):
    items, general = ltc
    assert items["EC02"].name == "輪椅-B款（輕量化量產型）"           # 名稱跨頁接回
    assert items["FA33"].name.endswith("(高度超過三十公分)(單處)")      # 原文少的右括號
    assert "(cid:" not in general and "居家無障礙環境改善(F 碼)範圍" in general
    assert items["EB03"].group2 and items["FA08"].group2 and not items["EC01"].group2


@pytest.mark.parametrize("amount, category, expected", [
    (4000, "第一類", 0), (4000, "第二類", 400), (4000, "第三類", 1200),
    (1450, "第三類", 435), (333, "第二類", 33),   # 小數無條件捨去
])
def test_copay(amount, category, expected):
    assert copay(amount, category) == expected


# ---------- 其他文件 ----------

def test_districts():
    docs = extra_docs.districts()
    assert len(docs) == 37
    yongkang = next(d for d in docs if d[1].endswith("永康區"))
    assert "06" in yongkang[2] and "(Yongkang" not in yongkang[2]


def test_icf_codes_cover_aid_table():
    titles = [d[1] for d in extra_docs.icf_codes()]
    for code in ["b710a", "b730b", "s750", "b167", "b330", "s810"]:
        assert any(f" {code}：" in t for t in titles), code
    assert "身心障礙鑑定向度代碼 b167：語言功能（口語理解、口語表達、閱讀、書寫）" in titles


def test_disability_categories():
    (doc,) = extra_docs.disability_categories()
    assert "【05】" in doc[2] and "現制第七類" in doc[2]


# ---------- 出處 ----------

def test_citations_for_medical_and_ltc():
    answer = "氧氣製造機（醫療輔具編碼 6）一般戶最高 12,500 元；長照 EC02 輪椅-B款每月租賃上限 450 元。"
    results = [
        ("lookup_medical_item", {"found": True, "items": [
            {"code": "醫療輔具編碼6", "name": "氧氣製造機"},
            {"code": "醫療輔具編碼5", "name": "血氧偵測儀(血氧機)"}]}),
        ("lookup_ltc_item", {"found": True, "items": [
            {"code": "EC02", "name": "輪椅-B款（輕量化量產型）"}, {"code": "EC01", "name": "輪椅-A款"}]}),
    ]
    assert pick_citations(answer, results) == [
        {"title": "醫療復健費用及醫療輔具補助標準：氧氣製造機", "url": MEDICAL_TABLE_URL},
        {"title": "長期照顧服務申請及給付辦法 附表四 照顧組合表 EC02", "url": LTC_TABLE_URL},
    ]


def test_old_system_comparison_cited_only_when_discussed():
    def results(title):
        return [("search_regulations", [{"title": title, "content": "", "source_url": "u"}])]
    old = "身障輔具新制與舊制對照表：輪椅"
    assert pick_citations("輪椅年限內不可重複補助。", results(old)) == []
    assert pick_citations("舊制的輪椅和新制的輪椅不可重複補助。", results(old)) == [{"title": old, "url": "u"}]


def test_guide_cited_when_paraphrased():
    content = ("1. 申請表\n2. 身心障礙者身分證或戶口名簿影本及印章\n3. 身心障礙證明影本\n"
               "4. 申請日前3個月內之診斷證明書或輔具評估報告書\n5. 身心障礙者本人或家屬之存摺封面影本及印章")
    hit = {"title": "臺南市社會局 身心障礙者輔具費用補助說明：應備文件", "content": content, "source_url": "u"}
    answer = ("要準備：申請表、身分證或戶口名簿影本和印章、身心障礙證明影本、"
              "申請日前 3 個月內的診斷證明書或輔具評估報告書、存摺封面影本。")
    assert pick_citations(answer, [("search_regulations", [hit])]) == [{"title": hit["title"], "url": "u"}]
    assert pick_citations("電動輪椅最高 25,000 元。", [("search_regulations", [hit])]) == []


def test_district_needs_district_name():
    content = "臺南市永康區公所，地址：臺南市永康區中山南路655號。身障輔具與醫療輔具補助都向戶籍所在地的區公所申請。"
    hit = {"title": "臺南市區公所連絡資訊：永康區", "content": content, "source_url": "u"}
    assert pick_citations("身障輔具與醫療輔具補助都向戶籍所在地的區公所申請。", [("search_regulations", [hit])]) == []
    assert pick_citations("請到永康區公所申請。", [("search_regulations", [hit])]) != []
