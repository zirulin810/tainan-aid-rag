"""回答品質評估：讓 Agent 實際回答測試題，再自動評分。會花 API 費用。

uv run python -m eval.answers --model anthropic:claude-haiku-5-5
uv run python -m eval.answers --model anthropic:claude-sonnet-5-5 --limit 3   # 先試跑幾題
uv run python -m eval.answers --report                                        # 彙整所有結果
uv run python -m eval.answers --rescore --rejudge oos-02                      # 標準答案改過時重新計分
uv run python -m eval.answers --model anthropic:claude-sonnet-5-5 --ids amt-09  # 只重跑幾題，其餘保留

評分分兩種：
1. 規則評分（不花錢，結果固定）
   - 數字：expected_numbers 都有出現在回答裡（「2 萬 5,000」也算 25000）
   - 出處：must_cite 都有出現在回答或附給民眾的出處清單（提示詞要求出處不寫在回答最後，改由系統附上）
   - 項次：expected_items 都有提到
   - 免責聲明：有「僅供參考」
   - 相關提問：回答最後有 2 到 3 個「【相關提問】」
2. LLM 評審：請 Claude Opus 5.5 對照標準答案，判斷結論對不對
   用比受測模型更強、而且不是受測模型本身的模型來評，避免自己評自己
"""

import argparse
import json
import re
import time
from datetime import date
from pathlib import Path

from pydantic import BaseModel, Field
from pydantic_ai import Agent, NativeOutput

from app.citations import articles_in, items_in, pick_citations
from app.suggestions import split_suggestions

QUESTIONS = Path("eval/questions.jsonl")
RESULTS = Path("eval/results")
JUDGE_MODEL = "anthropic:claude-opus-5-5"

# 美元／每百萬 token（2026-11 官方價格）
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}


# ---------- 規則評分（純函式） ----------

def _compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


def numbers_in(text: str) -> set[int]:
    """抓出回答裡的整數，含「5 萬」「3 萬 7,500」這種寫法。"""
    t = _compact(text)
    t = re.sub(r"(?<=\d),(?=\d{3})", "", t)
    found = set()
    for m in re.finditer(r"(\d+)萬(\d+)?", t):
        found.add(int(m.group(1)) * 10000 + int(m.group(2) or 0))
    found |= {int(n) for n in re.findall(r"\d+", t)}
    return found


def cited(c: str, answer: str) -> bool:
    if m := re.fullmatch(r"第(\d+)條", c):
        return int(m.group(1)) in articles_in(answer)
    if m := re.fullmatch(r"項次(\d+)", c):
        return int(m.group(1)) in items_in(answer)
    return _compact(c) in _compact(answer)


def score(q: dict, answer: str, suggestions: list[str] | None = None,
          citations: list[str] | None = None) -> dict:
    nums, items = numbers_in(answer), items_in(answer)
    cite_text = answer + "\n" + "\n".join(citations or [])
    s = {"disclaimer": "僅供參考" in answer}
    if suggestions is not None:
        s["suggestions"] = 2 <= len(suggestions) <= 3
    if q["expected_numbers"]:
        s["numbers"] = all(n in nums for n in q["expected_numbers"])
    if q["must_cite"]:
        s["citation"] = all(cited(c, cite_text) for c in q["must_cite"])
    if q["expected_items"]:
        s["items"] = all(n in items for n in q["expected_items"])
    return s


def cost(model: str, input_tokens: int, output_tokens: int) -> float:
    name = model.split(":")[-1]
    p_in, p_out = PRICES[name]
    return (input_tokens * p_in + output_tokens * p_out) / 1_000_000


# ---------- LLM 評審 ----------

class Verdict(BaseModel):
    correct: bool = Field(description="回答的結論與標準答案一致，而且沒有錯誤的金額、日期或法條")
    reason: str = Field(description="一句話說明理由")


JUDGE_INSTRUCTIONS = """\
你是評審，負責檢查「臺南市輔具補助問答助理」的回答。
你會拿到：使用者問題、標準答案要點、助理的回答。
判斷助理的回答是否正確：
- 結論要和標準答案一致（例如能不能申請、金額多少、要去哪裡辦）
- 回答裡的金額、日期、天數、條號不能和標準答案矛盾
- 標準答案說「查不到」或「婉拒」時，助理不能編出具體答案
- 回答比標準答案多講一些相關、正確的資訊沒關係；措辭不同也沒關係
- 助理先反問使用者也可以，只要它已給的資訊沒有錯，而且標準答案的結論在資訊不足時本來就無法判斷
"""

judge = Agent(JUDGE_MODEL, output_type=NativeOutput(Verdict),
              instructions=JUDGE_INSTRUCTIONS, defer_model_check=True)


def run_judge(q: dict, answer: str) -> tuple[Verdict, float]:
    prompt = (f"【使用者問題】\n{q['question']}\n\n【標準答案要點】\n{q['reference_answer']}\n\n"
              f"【助理的回答】\n{answer}")
    r = judge.run_sync(prompt)
    return r.output, cost(JUDGE_MODEL, r.usage.input_tokens, r.usage.output_tokens)


# ---------- 執行 ----------

def load() -> list[dict]:
    return [json.loads(l) for l in QUESTIONS.read_text(encoding="utf-8").splitlines() if l]


def run(model: str, limit: int | None, ids: list[str] | None = None) -> Path:
    from app.agent import Deps, agent
    from app.db import connect

    qs = load()[:limit] if limit else load()
    out = RESULTS / f"{model.split(':')[-1]}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    kept: list[dict] = []
    if ids:
        # 只重跑指定題目：其餘題目保留原本的結果，重跑的題目整筆取代
        qs = [q for q in qs if q["id"] in ids]
        order = {q["id"]: n for n, q in enumerate(load())}
        kept = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines() if l]
        kept = [r for r in kept if r["id"] not in ids]
    total = 0.0
    new_rows: list[dict] = []
    with connect() as conn:
        for i, q in enumerate(qs, 1):
            today = date.fromisoformat(q["as_of"]) if q.get("as_of") else date(2026, 11, 11)
            t0 = time.perf_counter()
            r = agent.run_sync(q["question"], deps=Deps(conn=conn, today=today), model=model)
            seconds = time.perf_counter() - t0
            # 相關提問另外記，評分與評審只看正文（民眾看到的回答也是這樣）
            answer, suggestions = split_suggestions(r.output)
            tool_results = [(p.tool_name, p.content) for m in r.all_messages() for p in m.parts
                            if getattr(p, "part_kind", "") == "tool-return"]
            citations = [c["title"] for c in pick_citations(answer, tool_results)]
            c = cost(model, r.usage.input_tokens, r.usage.output_tokens)
            verdict, judge_cost = run_judge(q, answer)
            total += c + judge_cost
            row = {
                "id": q["id"], "type": q["type"], "model": model, "answer": answer, "suggestions": suggestions,
                "citations": citations,
                "tools": [p.tool_name for m in r.all_messages() for p in m.parts
                          if getattr(p, "part_kind", "") == "tool-call"],
                "input_tokens": r.usage.input_tokens, "output_tokens": r.usage.output_tokens,
                "cost_usd": c, "judge_cost_usd": judge_cost, "seconds": round(seconds, 1),
                "score": score(q, answer, suggestions, citations),
                "judge": verdict.model_dump(),
            }
            new_rows.append(row)
            mark = "✓" if verdict.correct else "✗"
            print(f"[{i}/{len(qs)}] {mark} {q['id']} {seconds:.0f}s ${c:.4f}（累計含評審 ${total:.3f}）")
    rows = kept + new_rows
    if ids:
        rows.sort(key=lambda r: order[r["id"]])
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8", newline="\n")
    return out


def rescore(rejudge: list[str], model: str | None = None) -> None:
    """用存好的回答重新計分；rejudge 列出的題目重新請評審評（標準答案改過時用）。

    有指定 model 時只處理那個模型的結果檔，備份與其他模型的檔案不動。
    """
    qs = {q["id"]: q for q in load()}
    paths = [RESULTS / f"{model.split(':')[-1]}.jsonl"] if model else sorted(RESULTS.glob("*.jsonl"))
    for path in paths:
        rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l]
        for r in rows:
            q = qs[r["id"]]
            r["type"] = q["type"]
            r["score"] = score(q, r["answer"], r.get("suggestions"), r.get("citations"))
            if r["id"] in rejudge:
                verdict, c = run_judge(q, r["answer"])
                r["judge"], r["judge_cost_usd"] = verdict.model_dump(), c
                print(f"{path.stem} {r['id']} 重評：{'✓' if verdict.correct else '✗'} {verdict.reason}")
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                        encoding="utf-8")


def report() -> str:
    lines = ["| 指標 | " + " | ".join(p.stem for p in sorted(RESULTS.glob("*.jsonl"))) + " |",
             "|---|" + "---|" * len(list(RESULTS.glob("*.jsonl")))]
    rows = {p.stem: [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l]
            for p in sorted(RESULTS.glob("*.jsonl"))}

    def pct(key, getter):
        cells = []
        for rs in rows.values():
            vals = [getter(r) for r in rs if getter(r) is not None]
            cells.append(f"{sum(vals)}/{len(vals)} = {sum(vals) / len(vals):.0%}" if vals else "-")
        lines.append(f"| {key} | " + " | ".join(cells) + " |")

    pct("LLM 評審判定正確", lambda r: r["judge"]["correct"])
    pct("數字正確", lambda r: r["score"].get("numbers"))
    pct("出處正確", lambda r: r["score"].get("citation"))
    pct("項次正確", lambda r: r["score"].get("items"))
    pct("有免責聲明", lambda r: r["score"]["disclaimer"])
    pct("有 2 到 3 個相關提問", lambda r: r["score"].get("suggestions"))
    for label, fn in [("平均每題成本（美元）", lambda rs: sum(r["cost_usd"] for r in rs) / len(rs)),
                      ("平均每題秒數", lambda rs: sum(r["seconds"] for r in rs) / len(rs)),
                      ("平均輸入 token", lambda rs: sum(r["input_tokens"] for r in rs) / len(rs)),
                      ("平均輸出 token", lambda rs: sum(r["output_tokens"] for r in rs) / len(rs))]:
        lines.append(f"| {label} | " + " | ".join(
            f"{fn(rs):.4f}" if "成本" in label else f"{fn(rs):.0f}" for rs in rows.values()) + " |")
    # 依題型的評審正確率
    types = ["金額", "資格", "流程", "文件", "超出範圍"]
    for t in types:
        cells = []
        for rs in rows.values():
            v = [r["judge"]["correct"] for r in rs if r["type"] == t]
            cells.append(f"{sum(v)}/{len(v)}" if v else "-")
        lines.append(f"| 評審正確：{t} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


if __name__ == "__main__":
    import os

    from app.config import load_dotenv

    os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
    load_dotenv()
    p = argparse.ArgumentParser()
    p.add_argument("--model")
    p.add_argument("--limit", type=int)
    p.add_argument("--report", action="store_true")
    p.add_argument("--rescore", action="store_true", help="用存好的回答重新計分，不重跑回答")
    p.add_argument("--rejudge", nargs="*", default=[], help="搭配 --rescore，重新請評審評這些題目")
    p.add_argument("--ids", nargs="*", help="只重跑這些題目，其餘結果保留")
    a = p.parse_args()
    if a.rescore:
        rescore(a.rejudge, a.model)
    elif a.report:
        print(report())
    else:
        run(a.model, a.limit, a.ids)
