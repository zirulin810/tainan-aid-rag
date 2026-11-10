"""中文斷詞（jieba），供 PostgreSQL 全文檢索使用。

PostgreSQL 內建斷詞不會切中文，所以在 Python 先切好，
以空白分隔後交給 to_tsvector('simple', ...)。入庫與查詢要用同一套斷詞。
"""

import json
import re
from functools import lru_cache
from pathlib import Path

import jieba

AID_ITEMS_JSON = Path("data/processed/aid_items.json")

# 補助領域常見、jieba 預設詞典切不好的詞
DOMAIN_WORDS = [
    "輔具", "身心障礙", "身心障礙證明", "低收入戶", "中低收入戶", "一般戶",
    "最低使用年限", "輔具評估", "評估報告書", "輔具資源中心", "區公所", "社會局",
    "電動輪椅", "移位機", "助行器", "氣墊床", "居家無障礙", "人工電子耳",
    "長照", "醫療輔具", "核銷", "核定",
    # 不加的話「診斷證明書」會被切成「之診斷」「證明書要」，問題和法條對不上
    "診斷證明書", "診斷證明", "證明書", "先行購買", "購買", "先買", "發票", "收據", "憑證",
]
_PUNCT = re.compile(r"^[\s\W_]+$")


@lru_cache(maxsize=1)
def _setup() -> None:
    jieba.setLogLevel(60)  # 關掉載入詞典時的訊息
    for word in DOMAIN_WORDS:
        jieba.add_word(word)
    # 基準表的輔具名稱拆開加入，例如「輪椅-輕量化量產型」加入「輪椅」「輕量化量產型」
    if AID_ITEMS_JSON.exists():
        for item in json.loads(AID_ITEMS_JSON.read_text(encoding="utf-8")):
            for part in re.split(r"[-()（）、/]", item["name"]):
                if 2 <= len(part) <= 12:
                    jieba.add_word(part)


def segment(text: str) -> str:
    """斷詞後以空白連接，去掉純標點。"""
    _setup()
    words = (w.strip() for w in jieba.cut_for_search(text))
    return " ".join(w for w in words if w and not _PUNCT.match(w))
