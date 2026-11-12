"""拆出回答最後的相關提問。"""

from app.suggestions import split_suggestions

TAIL = "本回答僅供參考，實際以臺南市政府社會局核定為準。"


def test_split_list():
    answer = f"最高 5 萬元。\n\n{TAIL}\n\n【相關提問】\n- 要準備哪些文件？\n- 多久可以再申請？\n"
    body, qs = split_suggestions(answer)
    assert body == f"最高 5 萬元。\n\n{TAIL}"
    assert qs == ["要準備哪些文件？", "多久可以再申請？"]


def test_numbered_and_limits():
    long_q = "這" * 50
    answer = f"內容\n【相關提問】\n1. 第一題？\n2) 第一題？\n3、{long_q}\n* 第二題？\n- 第三題？\n- 第四題？"
    body, qs = split_suggestions(answer)
    assert body == "內容"
    assert qs == ["第一題？", "第二題？", "第三題？"]   # 去重、丟掉太長的、最多 3 題


def test_no_marker():
    assert split_suggestions(f"內容\n\n{TAIL}") == (f"內容\n\n{TAIL}", [])
