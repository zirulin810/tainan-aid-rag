"""檢查評估測試集本身：每題的標準答案都要能在原始資料找到依據。

只讀 JSON，不需要資料庫。
"""

import json
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from app.models import AidItem
from app.tools.ltc_items import copay
from app.tools.eligibility import Application, Income, PastGrant, check_eligibility

QUESTIONS = [json.loads(line) for line in
             Path("eval/questions.jsonl").read_text(encoding="utf-8").splitlines() if line]
ITEMS = {i["item_no"]: i for i in
         json.loads(Path("data/processed/aid_items.json").read_text(encoding="utf-8"))}
MEDICAL = {tuple((i["section"], i["no"])): i for i in
           json.loads(Path("data/processed/medical_items.json").read_text(encoding="utf-8"))}
LTC = {i["code"]: i for i in json.loads(Path("data/processed/ltc_items.json").read_text(encoding="utf-8"))}
CHUNKS = json.loads(Path("data/processed/chunks.json").read_text(encoding="utf-8"))
TYPES = {"金額", "資格", "流程", "文件", "超出範圍"}


def chunks_titled(fragment):
    return [c for c in CHUNKS if fragment in c["title"]]


def test_at_least_30_questions_all_types():
    assert len(QUESTIONS) >= 30
    count = Counter(q["type"] for q in QUESTIONS)
    assert set(count) == TYPES
    assert min(count.values()) >= 5, count


def test_ids_unique():
    ids = [q["id"] for q in QUESTIONS]
    assert len(ids) == len(set(ids))


def test_every_question_has_evidence():
    assert all(q["evidence"] for q in QUESTIONS)


@pytest.mark.parametrize("q", QUESTIONS, ids=lambda q: q["id"])
def test_evidence_matches_source(q):
    for ev in q["evidence"]:
        if "aid_item" in ev:
            assert ITEMS[ev["aid_item"]][ev["field"]] == ev["value"], ev
        elif "medical_item" in ev:
            assert MEDICAL[tuple(ev["medical_item"])][ev["field"]] == ev["value"], ev
        elif "ltc_item" in ev:
            assert LTC[ev["ltc_item"]][ev["field"]] == ev["value"], ev
        elif "ltc_copay" in ev:
            assert copay(LTC[ev["ltc_copay"]][ev["field"]], ev["category"]) == ev["value"], ev
        elif "chunk" in ev:
            found = chunks_titled(ev["chunk"])
            assert found, f"找不到段落：{ev['chunk']}"
            assert any(ev["quote"] in c["content"] for c in found), f"段落裡沒有這段原文：{ev}"
        elif "absent" in ev:
            term = ev["absent"]
            assert not any(term in i["name"] for i in ITEMS.values()), term
            assert not any(term in c["content"] or term in c["title"] for c in CHUNKS), term
        else:
            assert ev == {"off_topic": True}, ev


@pytest.mark.parametrize("q", QUESTIONS, ids=lambda q: q["id"])
def test_expected_items_and_chunks_exist(q):
    for n in q["expected_items"]:
        assert n in ITEMS
    for frag in q["expected_chunks"]:
        assert chunks_titled(frag), f"找不到段落：{frag}"


@pytest.mark.parametrize("q", [q for q in QUESTIONS if q["type"] == "金額"], ids=lambda q: q["id"])
def test_amount_numbers_come_from_evidence(q):
    # 金額題要求回答出現的數字，必須是依據裡的值，避免標準答案自己編數字
    values = set()
    for ev in q["evidence"]:
        v = ev.get("value") if {"aid_item", "medical_item", "ltc_item", "ltc_copay"} & set(ev) else None
        if isinstance(v, int) and not isinstance(v, bool):
            values.add(v)
        elif isinstance(v, str) and v.isdigit():
            values.add(int(v))
    for n in q["expected_numbers"]:
        if n not in values:
            assert any(str(n) in ev.get("quote", "").replace(",", "") or "百分之七十五" in ev.get("quote", "")
                       for ev in q["evidence"]), (q["id"], n)


@pytest.mark.parametrize("q", [q for q in QUESTIONS if "eligibility" in q], ids=lambda q: q["id"])
def test_rule_engine_agrees_with_reference(q):
    """資格題的標準答案是看法條推出來的；規則引擎算出來要一樣。"""
    e = q["eligibility"]
    app = Application(
        apply_on=date.fromisoformat(q["as_of"]),
        income=Income(e["income"]),
        has_disability_card=e["has_disability_card"],
        days_in_country_last_year=e["days_in_country_last_year"],
        document_issued_on=date.fromisoformat(e["document_issued_on"]) if e.get("document_issued_on") else None,
    )
    history = [PastGrant(approved_on=date.fromisoformat(g["approved_on"]),
                         item_no=g.get("item_no"), medical=g.get("medical", False))
               for g in e.get("past_grants", [])]
    r = check_eligibility(AidItem(**ITEMS[e["item_no"]]), app, history)
    assert r.eligible == e["expected_eligible"]
    assert sorted(c.rule for c in r.failed) == sorted(e["expected_failed"])
    if "expected_message" in e:
        assert any(e["expected_message"] in c.message for c in r.failed)
