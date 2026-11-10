"""切塊：依文件結構把長文切成有意義的段落。

原則：優先依結構切（法規依「條」、要點依「一、二、」、說明頁依標題），
太長才在換行處再切，避免把句子切斷。
"""

import re
from dataclasses import dataclass

MAX_CHARS = 800  # 超過就在換行處再切；bge-m3 讀得完，但太長檢索會不夠精準

CN_NUM = "一二三四五六七八九十百"
# 條列開頭：「一、」「(一)」「（一）」「1.」
ENUM_LINE = re.compile(rf"^\s*([{CN_NUM}]+、|[（(]\s*[{CN_NUM}]+\s*[）)]|\d+[.．、](?!\d))")
ARTICLE = re.compile(r"^第\s*(\d+(?:-\d+)?)\s*條$")
POINT = re.compile(rf"^([{CN_NUM}]+)、")
LAW_NOISE = re.compile(r"^(本條文有附件|第\s*[{CN_NUM}]+\s*[章節].*)$".format(CN_NUM=CN_NUM))
LAW_FOOTER = (":::", "本網站由法務部", "回上方", "回首頁")  # 條文結束後的網站選單與頁尾


@dataclass
class Piece:
    title: str
    content: str


def join_broken_lines(text: str) -> str:
    """PDF 會在句子中間斷行；接回去，只在條列開頭保留換行。"""
    out: list[str] = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        if out and not ENUM_LINE.match(line):
            out[-1] += line
        else:
            out.append(line)
    return "\n".join(out)


def split_long(piece: Piece, max_chars: int = MAX_CHARS) -> list[Piece]:
    """超過 max_chars 的段落在換行處切開，標題加上（1/3）之類的序號。"""
    if len(piece.content) <= max_chars:
        return [piece]
    parts: list[str] = []
    buf = ""
    for line in piece.content.split("\n"):
        if buf and len(buf) + len(line) + 1 > max_chars:
            parts.append(buf)
            buf = line
        else:
            buf = f"{buf}\n{line}" if buf else line
    if buf:
        parts.append(buf)
    n = len(parts)
    return [Piece(f"{piece.title}（{i}/{n}）", p) for i, p in enumerate(parts, 1)]


def split_law(text: str, law_name: str) -> list[Piece]:
    """全國法規資料庫的純文字：依「第 N 條」切，去掉頁首、章節標題與頁尾。"""
    pieces: list[Piece] = []
    current: str | None = None
    lines: list[str] = []

    def flush() -> None:
        if current and lines:
            pieces.append(Piece(f"{law_name} 第{current}條", "\n".join(lines)))

    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith(LAW_FOOTER):
            break
        if m := ARTICLE.match(line):
            flush()
            current, lines = m.group(1), []
        elif current and line and not LAW_NOISE.match(line):
            lines.append(line)
    flush()
    return pieces


def split_points(text: str, doc_name: str) -> list[Piece]:
    """行政規則「要點」：依「一、二、三、」切；第一點之前的發布沿革另成一塊。"""
    text = join_broken_lines(text)
    pieces: list[Piece] = []
    head: list[str] = []
    for line in text.split("\n"):
        if m := POINT.match(line):
            pieces.append(Piece(f"{doc_name} 第{m.group(1)}點", line))
        elif pieces:
            pieces[-1].content += "\n" + line
        else:
            head.append(line)
    if head:
        pieces.insert(0, Piece(f"{doc_name} 發布與修正沿革", "\n".join(head)))
    return pieces


def split_headings(text: str, doc_name: str, heading: re.Pattern[str]) -> list[Piece]:
    """說明頁：依指定的標題樣式切，標題文字併入 title。"""
    pieces: list[Piece] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if m := heading.match(line):
            pieces.append(Piece(f"{doc_name}：{m.group(1)}", line))
        elif pieces:
            pieces[-1].content += "\n" + line
    return pieces


def split_aid_rules(rules: str, title: str) -> list[Piece]:
    """基準表「補助相關規定」：依「一、補助對象」「二、評估規定」等大項切。"""
    pieces: list[Piece] = []
    for line in rules.split("\n"):
        if m := re.match(rf"^[{CN_NUM}]+、([^：:]+)", line):
            pieces.append(Piece(f"{title}：{m.group(1)}", line))
        elif pieces:
            pieces[-1].content += "\n" + line
    return pieces
