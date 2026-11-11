"""比對 Cloudflare 與本機 bge-m3 算出的向量是否一致。不呼叫 Claude，Cloudflare 在免費額度內。

uv run python -m eval.compare_embeddings

做法：把資料庫裡每一段的文字（與入庫時相同，標題換行接內文）送給 Cloudflare，
跟資料庫裡本機算好的向量算餘弦相似度。兩邊向量都是長度 1，內積就是餘弦相似度。

判讀：
- 每段都至少 0.99：同一個模型，只是浮點數誤差，資料庫不必重算，正式主機直接用 Cloudflare
- 有段落明顯偏低：兩邊不一致，要用 Cloudflare 把整個資料庫重算一次，提問和入庫才會對得上

一致之後，再跑一次檢索評估確認名次沒變：
EMBEDDING_BACKEND=cloudflare uv run python -m eval.retrieval
"""

import numpy as np
from pgvector.psycopg import register_vector

from app.config import load_dotenv
from app.db import connect
from app.embedding import _cloudflare

THRESHOLD = 0.99


def main() -> None:
    load_dotenv()
    with connect() as conn:
        register_vector(conn)
        rows = conn.execute("SELECT id, title, content, embedding FROM chunks ORDER BY id").fetchall()

    texts = [f"{title}\n{content}" for _, title, content, _ in rows]
    local = np.asarray([emb.to_list() for *_, emb in rows], dtype=np.float32)
    remote = _cloudflare(texts)
    sims = np.sum(local * remote, axis=1)

    print(f"段落數：{len(rows)}")
    print(f"餘弦相似度：最低 {sims.min():.4f}，平均 {sims.mean():.4f}，最高 {sims.max():.4f}")
    low = [(rows[i][0], rows[i][1], sims[i]) for i in np.argsort(sims) if sims[i] < THRESHOLD]
    if not low:
        print(f"全部至少 {THRESHOLD}：一致，資料庫不必重算")
        return
    print(f"{len(low)} 段低於 {THRESHOLD}，最低的 10 段：")
    for cid, title, s in low[:10]:
        print(f"  {s:.4f}  #{cid} {title}")


if __name__ == "__main__":
    main()
