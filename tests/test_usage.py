"""每月題數上限。用 2099 年的月份測試，不影響真實用量。需要資料庫。"""

from datetime import datetime, timezone

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

from app import usage
from app.agent import Deps, agent, ask

pytestmark = pytest.mark.integration
MONTH = "2099-01"


@pytest.fixture(autouse=True)
def clean(db):
    db.execute("DELETE FROM usage_monthly WHERE month LIKE '2099-%'")
    db.commit()
    yield
    db.execute("DELETE FROM usage_monthly WHERE month LIKE '2099-%'")
    db.commit()


def test_month_uses_taipei_time():
    # UTC 1/31 17:00 是臺灣 2/1 01:00
    assert usage.current_month(datetime(2099, 1, 31, 17, tzinfo=timezone.utc)) == "2099-02"


def test_reserve_until_limit(db):
    assert [usage.reserve_question(db, MONTH, limit=3) for _ in range(5)] == [True] * 3 + [False] * 2
    assert usage.get_usage(db, MONTH)[0] == 3


def test_limit_zero_blocks_first_question(db):
    assert usage.reserve_question(db, MONTH, limit=0) is False
    assert usage.get_usage(db, MONTH)[0] == 0


def test_new_month_resets(db):
    for _ in range(2):
        usage.reserve_question(db, MONTH, limit=2)
    assert usage.reserve_question(db, MONTH, limit=2) is False
    assert usage.reserve_question(db, "2099-02", limit=2) is True


def test_release_and_cost(db):
    usage.reserve_question(db, MONTH, limit=5)
    usage.record_cost(db, 0.025, MONTH)
    usage.release_question(db, MONTH)
    assert usage.get_usage(db, MONTH) == (0, 0.025)


def test_estimate_cost():
    assert usage.estimate_cost("anthropic:claude-sonnet-5-5", 1_000_000, 100_000) == 3.0


def reply(text):
    return FunctionModel(lambda messages, info: ModelResponse(parts=[TextPart(text)]))


def test_ask_blocks_after_limit(db, monkeypatch):
    monkeypatch.setenv("MONTHLY_QUESTION_LIMIT", "2")
    monkeypatch.setattr(usage, "current_month", lambda now=None: MONTH)
    deps = Deps(conn=db)
    with agent.override(model=reply("回答")):
        answers = [ask(deps, "問題")[0] for _ in range(3)]
    assert answers[:2] == ["回答", "回答"]
    assert answers[2] == usage.LIMIT_MESSAGE
    assert usage.get_usage(db, MONTH)[0] == 2


def test_ask_releases_quota_on_error(db, monkeypatch):
    monkeypatch.setattr(usage, "current_month", lambda now=None: MONTH)

    def boom(messages, info):
        raise RuntimeError("API 失敗")

    with agent.override(model=FunctionModel(boom)):
        answer, history = ask(Deps(conn=db), "問題", ["舊紀錄"])
    assert answer == usage.ERROR_MESSAGE
    assert history == ["舊紀錄"]                  # 失敗時對話紀錄不變
    assert usage.get_usage(db, MONTH)[0] == 0    # 題數退回
