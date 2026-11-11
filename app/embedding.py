"""bge-m3 向量模型。文件入庫與使用者提問必須用同一個模型。

兩種算法，由環境變數 EMBEDDING_BACKEND 選：
- local（預設）：本機載入模型，約 2GB 記憶體。入庫與本機開發用
- cloudflare：呼叫 Cloudflare Workers AI 上的同一個 bge-m3。正式主機只有 512MB，放不下模型，改用這個
"""

import os
from functools import lru_cache

import httpx
import numpy as np

MODEL_NAME = "BAAI/bge-m3"
DIMENSION = 1024
MAX_SEQ_LENGTH = 1024  # token 上限；切塊最長約 800 字，足夠

CLOUDFLARE_MODEL = "@cf/baai/bge-m3"
CLOUDFLARE_URL = "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1/embeddings"
CLOUDFLARE_BATCH = 20  # 一次送幾段；入庫比對時才會用到多段
CLOUDFLARE_TIMEOUT = 30.0


def backend() -> str:
    name = os.environ.get("EMBEDDING_BACKEND", "local").strip().lower()
    if name not in ("local", "cloudflare"):
        raise ValueError(f"EMBEDDING_BACKEND 只能是 local 或 cloudflare，收到 {name!r}")
    return name


@lru_cache(maxsize=1)
def _model():
    # 延遲載入：模型約 2GB，只在第一次需要時讀進記憶體
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(MODEL_NAME)
    model.max_seq_length = MAX_SEQ_LENGTH
    return model


def _normalize(vectors: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.where(norms == 0, 1, norms)


def _cloudflare(texts: list[str], client: httpx.Client | None = None) -> np.ndarray:
    """呼叫 Cloudflare 與 OpenAI 相容的 /v1/embeddings，回傳格式為 {"data": [{"index", "embedding"}]}。"""
    account_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not account_id or not token:
        raise RuntimeError("EMBEDDING_BACKEND=cloudflare 需要設定 CLOUDFLARE_ACCOUNT_ID 與 CLOUDFLARE_API_TOKEN")

    url = CLOUDFLARE_URL.format(account_id=account_id)
    headers = {"Authorization": f"Bearer {token}"}
    own_client = client is None
    client = client or httpx.Client(timeout=CLOUDFLARE_TIMEOUT)
    try:
        rows: list[list[float]] = []
        for start in range(0, len(texts), CLOUDFLARE_BATCH):
            batch = texts[start:start + CLOUDFLARE_BATCH]
            resp = client.post(url, headers=headers, json={"model": CLOUDFLARE_MODEL, "input": batch})
            resp.raise_for_status()
            data = sorted(resp.json()["data"], key=lambda d: d["index"])
            if len(data) != len(batch):
                raise RuntimeError(f"Cloudflare 回傳 {len(data)} 個向量，預期 {len(batch)} 個")
            rows.extend(d["embedding"] for d in data)
    finally:
        if own_client:
            client.close()

    vectors = np.asarray(rows, dtype=np.float32)
    if vectors.shape[1] != DIMENSION:
        raise RuntimeError(f"Cloudflare 回傳的向量維度是 {vectors.shape[1]}，預期 {DIMENSION}")
    return _normalize(vectors)  # 不確定 Cloudflare 有沒有正規化，自己做一次


def embed(texts: list[str], batch_size: int = 16, show_progress: bool = False) -> np.ndarray:
    """轉成正規化後的向量（長度為 1），餘弦相似度等於內積。回傳形狀 (len(texts), 1024)。"""
    if backend() == "cloudflare":
        return _cloudflare(texts)
    return _model().encode(
        texts, batch_size=batch_size, normalize_embeddings=True, show_progress_bar=show_progress
    )
