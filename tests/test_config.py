import os

import pytest

from app import config


@pytest.fixture(autouse=True)
def isolated_environ(monkeypatch):
    """load_dotenv 會寫入 os.environ；換成副本，避免影響其他測試。"""
    monkeypatch.setattr(os, "environ", os.environ.copy())


def test_falls_back_to_local_database(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # 沒有 .env 的目錄
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert config.database_url() == config.LOCAL_DATABASE_URL


def test_reads_database_url_from_dotenv(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    (tmp_path / ".env").write_text(
        "# 註解\nDATABASE_URL=postgresql://u:p@example:5432/db\n", encoding="utf-8"
    )
    assert config.database_url() == "postgresql://u:p@example:5432/db"


def test_environment_variable_wins_over_dotenv(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DATABASE_URL", "postgresql://from-env/db")
    (tmp_path / ".env").write_text("DATABASE_URL=postgresql://from-file/db\n", encoding="utf-8")
    assert config.database_url() == "postgresql://from-env/db"
