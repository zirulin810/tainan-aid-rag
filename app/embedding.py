"""bge-m3 向量模型。文件入庫與使用者提問必須用同一個模型。"""

from functools import lru_cache
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

MODEL_NAME = "BAAI/bge-m3"
DIMENSION = 1024
MAX_SEQ_LENGTH = 1024  # token 上限；切塊最長約 800 字，足夠


@lru_cache(maxsize=1)
def _model():
    # 延遲載入：模型約 2GB，只在第一次需要時讀進記憶體
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(MODEL_NAME)
    model.max_seq_length = MAX_SEQ_LENGTH
    return model


def embed(texts: list[str], batch_size: int = 16, show_progress: bool = False) -> "np.ndarray":
    """轉成正規化後的向量（長度為 1），餘弦相似度等於內積。回傳形狀 (len(texts), 1024)。"""
    return _model().encode(
        texts, batch_size=batch_size, normalize_embeddings=True, show_progress_bar=show_progress
    )
