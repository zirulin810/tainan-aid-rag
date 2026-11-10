from app.segment import segment


def test_domain_words_stay_whole():
    words = segment("中低收入戶申請電動輪椅要準備評估報告書嗎？").split()
    assert {"中低收入戶", "電動輪椅", "評估報告書"} <= set(words)


def test_punctuation_removed():
    assert "？" not in segment("可以申請嗎？").split()
