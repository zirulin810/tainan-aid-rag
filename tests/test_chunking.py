import pytest

from ingest import chunking as ck


def test_join_broken_lines_keeps_enumeration_breaks():
    text = "四、補助項目：\n（一）育兒生活輔具：指電動\n指甲剪。\n1.具有 5 公分\n以上之座寬。\n1.5 倍不換行"
    assert ck.join_broken_lines(text) == "四、補助項目：\n（一）育兒生活輔具：指電動指甲剪。\n1.具有 5 公分以上之座寬。1.5 倍不換行"


def test_split_long_breaks_on_lines_and_numbers_titles():
    piece = ck.Piece("第7條", "\n".join(["甲" * 300] * 4))
    parts = ck.split_long(piece, max_chars=650)
    assert [p.title for p in parts] == ["第7條（1/2）", "第7條（2/2）"]
    assert all(len(p.content) <= 650 for p in parts)
    assert "\n".join(p.content for p in parts) == piece.content  # 沒有遺失內容


def test_split_law_drops_header_noise_and_footer():
    text = "\n".join([
        "法規名稱：", "某辦法", "第 一 章 總則", "第 1 條", "本辦法依某法訂定之。",
        "第 2 條", "第一項。", "本條文有附件", "第二項。", ":::", "最新訊息", "瀏覽人次總計",
    ])
    pieces = ck.split_law(text, "某辦法")
    assert [(p.title, p.content) for p in pieces] == [
        ("某辦法 第1條", "本辦法依某法訂定之。"),
        ("某辦法 第2條", "第一項。\n第二項。"),
    ]


def test_split_points_keeps_history_as_first_piece():
    text = "某要點\n106 年訂定\n一、目的。\n二、對象：\n（一）設籍本市。"
    pieces = ck.split_points(text, "某要點")
    assert [p.title for p in pieces] == ["某要點 發布與修正沿革", "某要點 第一點", "某要點 第二點"]
    assert pieces[2].content == "二、對象：\n（一）設籍本市。"


def test_split_aid_rules_by_section():
    rules = "一、補助對象：身心障礙者。\n二、評估規定：\n(一)需評估。\n三、其他規定：無。"
    titles = [p.title for p in ck.split_aid_rules(rules, "項次1")]
    assert titles == ["項次1：補助對象", "項次1：評估規定", "項次1：其他規定"]


@pytest.fixture(scope="module")
def chunks():
    from ingest.load_chunks import build_chunks

    try:
        return build_chunks()
    except FileNotFoundError as e:
        pytest.skip(f"缺少原始資料：{e}")


@pytest.mark.parametrize(
    "law, articles",
    [("身心障礙者輔具費用補助辦法", 22), ("身心障礙者醫療復健費用及醫療輔具補助辦法", 14), ("長期照顧服務申請及給付辦法", 22)],
)
def test_every_article_is_one_chunk(chunks, law, articles):
    titles = [c.title for c in chunks if c.doc_type == "law" and c.title.startswith(law + " ")]
    assert titles == [f"{law} 第{i}條" for i in range(1, articles + 1)]


def test_no_site_noise_and_size_limit(chunks):
    for c in chunks:
        assert c.title and c.content.strip() and c.source_url
        assert len(c.content) <= ck.MAX_CHARS
        assert ":::" not in c.content and "瀏覽人次" not in c.content
