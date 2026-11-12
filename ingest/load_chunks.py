"""把法規、台南市規定、申請須知、基準表規定切塊，轉向量、斷詞後寫入 chunks。

用法：
    uv run python -m ingest.load_chunks            # 切塊、轉向量並寫入資料庫
    uv run python -m ingest.load_chunks --dry-run  # 只切塊，輸出 JSON 供檢查，不載模型、不寫資料庫

需要先跑過 ingest.parse_table、ingest.parse_medical、ingest.parse_ltc（規定來自 data/processed/ 的 JSON）。
每次執行會整批取代 chunks 表，可重複執行。
"""

import argparse
import json
import re
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

import pdfplumber

from ingest import extra_docs
from ingest.chunking import Piece, split_aid_rules, split_headings, split_law, split_long, split_points

RAW = Path("data/raw")
OUT_DIR = Path("data/processed")
SAB_URL = "https://sab.tainan.gov.tw/News_Content.aspx?n=21384&s=4378408"
LAW_URL = "https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode={}"


@dataclass
class Chunk:
    doc_type: str  # law / tainan_rule / guide / aid_rules
    title: str
    content: str
    source_url: str
    effective_date: date | None


def pdf_text(path: Path) -> str:
    with pdfplumber.open(path) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def laws() -> list[Chunk]:
    sources = [
        ("身心障礙者輔具費用補助辦法.txt", "D0050060", date(2022, 10, 20)),
        ("醫療輔具/身心障礙者醫療復健費用及醫療輔具補助辦法.txt", "L0020178", date(2021, 6, 17)),
        ("長照/長期照顧服務申請及給付辦法.txt", "L0070059", date(2025, 6, 19)),
    ]
    chunks = []
    for file, pcode, effective in sources:
        name = Path(file).stem
        for p in split_law((RAW / file).read_text(encoding="utf-8"), name):
            chunks.append(Chunk("law", p.title, p.content, LAW_URL.format(pcode), effective))
    return chunks


def tainan_rules() -> list[Chunk]:
    sources = [
        ("臺南市政府辦理身心障礙者輔具費用補助審核作業要點(1120811修正發布).pdf",
         "臺南市政府辦理身心障礙者輔具費用補助審核作業要點", date(2023, 8, 11)),
        ("臺南市政府社會局辦理身心障礙者育兒輔具費用補助作業要點-1120912發布施行.pdf",
         "臺南市政府社會局辦理身心障礙者育兒輔具費用補助作業要點", date(2023, 9, 12)),
        ("8臺南市政府辦理身心障礙者人工電子耳耗材補助作業要點-10512修訂.pdf",
         "臺南市政府辦理身心障礙者人工電子耳耗材補助作業要點", None),
    ]
    chunks = []
    for file, name, effective in sources:
        text = pdf_text(RAW / "tainan" / file)
        text = re.sub(r"^\s*(第\s*\d+\s*頁.*|\d+)\s*$", "", text, flags=re.M)  # 頁碼：「第 1 頁」或單獨的數字
        for p in split_points(text, name):
            chunks.append(Chunk("tainan_rule", p.title, p.content, SAB_URL, effective))
    return chunks


def guides() -> list[Chunk]:
    chunks = []
    sab = (RAW / "tainan_社會局_輔具補助說明.txt").read_text(encoding="utf-8")
    for p in split_headings(sab, "臺南市社會局 身心障礙者輔具費用補助說明", re.compile(r"^[一二三四五六七八九十]+、([^：:]+)")):
        chunks.append(Chunk("guide", p.title, p.content, SAB_URL, None))
    center = (RAW / "tnatrc_輔具資源中心.txt").read_text(encoding="utf-8")
    for p in split_headings(center, "臺南市輔具資源中心", re.compile(r"^[【〔](.+?)[】〕]")):
        chunks.append(Chunk("guide", p.title, p.content, "https://www.tnatrc.com.tw/service1.php", None))
    return chunks


def aid_rules() -> list[Chunk]:
    """基準表裡多個項次共用一段規定；每組只入庫一次，標題列出涵蓋的項次。"""
    items = json.loads((OUT_DIR / "aid_items.json").read_text(encoding="utf-8"))
    groups: dict[str, list[dict]] = {}
    for item in items:
        groups.setdefault(item["rules"], []).append(item)
    chunks = []
    for rules, members in groups.items():
        first, last = members[0]["item_no"], members[-1]["item_no"]
        span = f"項次{first}" if first == last else f"項次{first}至{last}"
        names = "、".join(m["name"] for m in members[:3]) + ("等" if len(members) > 3 else "")
        title = f"輔具費用補助基準表 {span}（{names}）"
        for p in split_aid_rules(rules, title):
            chunks.append(Chunk("aid_rules", p.title, p.content, SAB_URL, date(2023, 1, 1)))
    return chunks


def build_chunks() -> list[Chunk]:
    chunks = laws() + tainan_rules() + guides() + aid_rules()
    chunks += [Chunk(*d) for d in extra_docs.all_docs()]
    out = []
    for c in chunks:
        for p in split_long(Piece(c.title, c.content)):
            out.append(Chunk(c.doc_type, p.title, p.content, c.source_url, c.effective_date))
    return out


def load_db(chunks: list[Chunk]) -> None:
    from pgvector.psycopg import register_vector

    from app.db import connect
    from app.embedding import embed
    from app.segment import segment

    # 標題帶有「第幾條」「哪個項次」等脈絡，一起轉向量
    vectors = embed([f"{c.title}\n{c.content}" for c in chunks], show_progress=True)
    with connect() as conn:
        register_vector(conn)
        with conn.transaction():
            conn.execute("delete from chunks")
            conn.cursor().executemany(
                "insert into chunks (doc_type, title, content, source_url, effective_date, embedding, tsv) "
                "values (%s, %s, %s, %s, %s, %s, to_tsvector('simple', %s))",
                [
                    (c.doc_type, c.title, c.content, c.source_url, c.effective_date, v,
                     segment(f"{c.title} {c.content}"))
                    for c, v in zip(chunks, vectors)
                ],
            )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="只切塊並輸出 JSON，不寫資料庫")
    args = ap.parse_args()

    chunks = build_chunks()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "chunks.json").write_text(
        json.dumps([asdict(c) for c in chunks], ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    counts: dict[str, int] = {}
    for c in chunks:
        counts[c.doc_type] = counts.get(c.doc_type, 0) + 1
    print(f"切出 {len(chunks)} 塊：{counts}")
    if not args.dry_run:
        load_db(chunks)
        print(f"已寫入資料庫 chunks：{len(chunks)} 筆")


if __name__ == "__main__":
    main()
