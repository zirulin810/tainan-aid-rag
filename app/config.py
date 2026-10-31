"""讀取環境設定。

本機開發時從 .env 讀，部署時從平台的環境變數（HF Space Secrets）讀。
"""

import os
from pathlib import Path

LOCAL_DATABASE_URL = "postgresql://rag:rag@localhost:5432/rag"


def load_dotenv(path: Path = Path(".env")) -> None:
    """把 .env 的 KEY=VALUE 載入環境變數；已存在的環境變數優先，不覆蓋。"""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def database_url() -> str:
    load_dotenv()
    return os.environ.get("DATABASE_URL", LOCAL_DATABASE_URL)
