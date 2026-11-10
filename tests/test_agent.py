"""Agent 工具串接。用 FunctionModel 假裝模型，固定呼叫哪個工具，不花 API 費用。"""

from datetime import date

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from app.agent import INSTRUCTIONS, Deps, agent

pytestmark = pytest.mark.integration


def scripted(tool: str, args: dict):
    """第一輪呼叫指定工具，第二輪回一段文字。"""
    def fn(messages, info):
        if len(messages) == 1:
            return ModelResponse(parts=[ToolCallPart(tool, args)])
        return ModelResponse(parts=[TextPart("完成")])
    return FunctionModel(fn)


def tool_return(result):
    for m in result.all_messages():
        for p in m.parts:
            if isinstance(p, ToolReturnPart):
                return p.content
    raise AssertionError("沒有工具回傳")


def run(db, tool, args, today=date(2026, 11, 10)):
    with agent.override(model=scripted(tool, args)):
        return tool_return(agent.run_sync("問題", deps=Deps(conn=db, today=today)))


def test_agent_has_three_tools():
    assert set(agent._function_toolset.tools) == {
        "search_regulations", "lookup_aid_item", "check_eligibility"}


def test_instructions_require_sources_and_fallback():
    assert "出處" in INSTRUCTIONS
    assert "查不到資料" in INSTRUCTIONS and "06-2098938" in INSTRUCTIONS


def test_search_tool(db):
    out = run(db, "search_regulations", {"query": "核定前先購買"})
    assert any("第16條" in h["title"] for h in out)


def test_lookup_tool_found(db):
    out = run(db, "lookup_aid_item", {"name": "電動輪椅"})
    first = out["items"][0]
    assert first["item_no"] == 14 and set(first["max_amount"]) == {"低收入戶", "中低收入戶", "一般戶"}
    # 14 與 15 共用一組規定，只附一次
    assert len(out["rules"]) == len(set(out["rules"].values()))


def test_lookup_tool_not_found(db):
    out = run(db, "lookup_aid_item", {"name": "直升機"})
    assert out["found"] is False


def test_eligibility_tool_uses_today(db):
    args = {"item_no": 1, "income": "一般戶", "has_disability_card": True,
            "days_in_country_last_year": 300,
            "past_grants": [{"approved_on": "2023-11-11", "item_no": 1}]}
    out = run(db, "check_eligibility", args)            # 2026-11-10：差一天滿 3 年
    assert out["eligible"] is False and out["special_application_possible"] is True
    out = run(db, "check_eligibility", args, today=date(2026, 11, 11))
    assert out["eligible"] is True and out["amount"] == 6500


def test_eligibility_tool_unknown_item(db):
    args = {"item_no": 999, "income": "一般戶", "has_disability_card": True,
            "days_in_country_last_year": 300}
    assert "error" in run(db, "check_eligibility", args)
