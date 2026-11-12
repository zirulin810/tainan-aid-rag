"""把回答最後的「相關提問」拆出來。

提示詞要求 Claude 在回答最後寫：

    【相關提問】
    - 電動輪椅要準備哪些文件？
    - 多久可以再申請一次？

後端把這段從回答拿掉，問題另外放進 done 事件，懸浮球畫成可點的按鈕。
串流時這段文字已經送出，懸浮球那邊遇到標記就停止顯示後面的字。
"""

import re

MARKER = "【相關提問】"
MAX_SUGGESTIONS = 3
MAX_CHARS = 40  # 太長的不像一個按鈕，多半是模型寫偏了，丟掉


def split_suggestions(answer: str) -> tuple[str, list[str]]:
    """回傳（拿掉相關提問的回答, 相關提問）。沒有標記就原樣傳回、問題是空的。"""
    body, sep, tail = answer.partition(MARKER)
    if not sep:
        return answer, []
    questions = []
    for line in tail.splitlines():
        q = re.sub(r"^\s*(?:[-*•]|\d+[.、)])\s*", "", line).strip()
        if q and len(q) <= MAX_CHARS and q not in questions:
            questions.append(q)
    return body.rstrip(), questions[:MAX_SUGGESTIONS]
