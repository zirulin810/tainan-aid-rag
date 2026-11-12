"""後端 API：uv run uvicorn app.main:app --reload

POST /api/chat  問答，用 SSE 一段一段傳回
GET  /api/health 健康檢查（部署平台用來確認服務活著，不碰資料庫）
GET  /api/ping   保持喚醒用：查一次資料庫，讓 Render 與 Supabase 都不會因閒置而睡著

SSE 事件：
  event: token  data: {"text": "可以"}               回答的一小段
  event: done   data: {"citations": [...], "suggestions": [...]}  回答結束，附出處與相關提問
  event: error  data: {"message": "..."}              出錯，給民眾看的訊息

隱私：對話紀錄由瀏覽器每次帶來，後端用完就丟，不寫進資料庫也不寫進日誌。
日誌只記延遲、token 數與費用。
"""

import json
import logging
import os
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from anyio import to_thread
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic_ai.messages import (
    FunctionToolResultEvent,
    ModelRequest,
    ModelResponse,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
    UserPromptPart,
)
from pydantic_ai.run import AgentRunResultEvent
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app import usage
from app.agent import MODEL, Deps, agent
from app.citations import pick_citations
from app.suggestions import split_suggestions
from app.config import database_url, load_dotenv

logger = logging.getLogger("app.main")
if not logging.getLogger("app").handlers:
    # uvicorn 只設定它自己的日誌；app 的技術指標日誌要另外輸出到終端機
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.getLogger("app").addHandler(_handler)
    logging.getLogger("app").setLevel(logging.INFO)

USER_MAX_CHARS = 500        # 民眾每則訊息最多幾個字
ASSISTANT_MAX_CHARS = 6000  # 先前的回答會比較長，也一起帶回來當上下文
MAX_MESSAGES = 20           # 最多帶 10 輪（一問一答算一輪）
RATE_LIMIT = "10/minute"    # 同一個 IP 每分鐘最多 10 題

DEV_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"


def allowed_origins() -> list[str]:
    """允許呼叫的網站。正式環境在 ALLOWED_ORIGINS 填東光網站網域，用逗號分隔。"""
    load_dotenv()
    raw = os.environ.get("ALLOWED_ORIGINS", DEV_ORIGINS)
    return [o.strip() for o in raw.split(",") if o.strip()]


# ---------- 請求格式 ----------

class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str

    @field_validator("content")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("訊息不能空白")
        return v.strip()

    @model_validator(mode="after")
    def check_length(self) -> "ChatMessage":
        limit = USER_MAX_CHARS if self.role == "user" else ASSISTANT_MAX_CHARS
        if len(self.content) > limit:
            raise ValueError(f"每則訊息最多 {limit} 字")
        return self


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=MAX_MESSAGES)

    @model_validator(mode="after")
    def last_is_user(self) -> "ChatRequest":
        if self.messages[-1].role != "user":
            raise ValueError("最後一則必須是使用者的問題")
        return self


def to_history(messages: list[ChatMessage]) -> list:
    """把瀏覽器帶來的純文字對話轉成 Pydantic AI 的對話紀錄格式。"""
    history = []
    for m in messages:
        if m.role == "user":
            history.append(ModelRequest(parts=[UserPromptPart(content=m.content)]))
        else:
            history.append(ModelResponse(parts=[TextPart(content=m.content)]))
    return history


# ---------- 應用程式 ----------

@asynccontextmanager
async def lifespan(app: FastAPI):
    load_dotenv()
    app.state.pool = ConnectionPool(database_url(), min_size=1, max_size=5, open=True)
    if not getattr(app.state, "skip_warmup", False):
        # 先載入 jieba 詞典與本機 bge-m3，不然第一位使用者要多等十幾秒
        # 用 Cloudflare 算向量時不必暖機，也避免啟動時就呼叫外部 API
        from app.embedding import backend, embed
        from app.segment import segment
        await to_thread.run_sync(lambda: segment("暖機"))
        if backend() == "local":
            await to_thread.run_sync(lambda: embed(["暖機"]))
    yield
    app.state.pool.close()


limiter = Limiter(key_func=get_remote_address)
app = FastAPI(title="臺南輔具補助問答", lifespan=lifespan)
app.state.limiter = limiter
app.state.model_override = None  # 測試時換成假模型
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins(),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/ping")
def ping(request: Request) -> dict:
    """GitHub Actions 每 14 分鐘呼叫一次。

    跟 /api/health 分開：Render 部署時會一直打 /api/health，
    資料庫暫時連不上不該讓部署失敗；這裡則要真的查到資料庫才算數。
    """
    with request.app.state.pool.connection() as conn:
        n = conn.execute("SELECT count(*) FROM aid_items").fetchone()[0]
    return {"status": "ok", "aid_items": n}


@app.post("/api/chat")
@limiter.limit(RATE_LIMIT)
async def chat(request: Request, body: ChatRequest) -> StreamingResponse:
    return StreamingResponse(answer_stream(request.app, body), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


async def answer_stream(app: FastAPI, body: ChatRequest) -> AsyncIterator[str]:
    pool: ConnectionPool = app.state.pool
    conn = await to_thread.run_sync(pool.getconn)
    deps = Deps(conn=conn, lock=threading.Lock())
    started = time.perf_counter()
    reserved = False
    try:
        reserved = await to_thread.run_sync(usage.reserve_question, conn)
        if not reserved:
            yield sse("token", {"text": usage.LIMIT_MESSAGE})
            yield sse("done", {"citations": [], "limited": True})
            logger.info("chat limited")
            return

        question = body.messages[-1].content
        history = to_history(body.messages[:-1])
        tool_results: list[tuple[str, object]] = []
        answer_parts: list[str] = []
        result = None
        async with agent.run_stream_events(
            question, deps=deps, message_history=history, model=app.state.model_override,
        ) as events:
            async for event in events:
                if isinstance(event, PartStartEvent) and isinstance(event.part, TextPart):
                    if event.part.content:
                        answer_parts.append(event.part.content)
                        yield sse("token", {"text": event.part.content})
                elif isinstance(event, PartDeltaEvent) and isinstance(event.delta, TextPartDelta):
                    answer_parts.append(event.delta.content_delta)
                    yield sse("token", {"text": event.delta.content_delta})
                elif isinstance(event, FunctionToolResultEvent):
                    tool_results.append((event.part.tool_name, event.part.content))
                elif isinstance(event, AgentRunResultEvent):
                    result = event.result

        # 相關提問已經隨 token 串流出去（懸浮球遇到標記就不顯示），這裡拆出來另外送
        answer, suggestions = split_suggestions("".join(answer_parts))
        u = result.usage if result else None
        cost = usage.estimate_cost(MODEL, u.input_tokens, u.output_tokens) if u else 0.0
        await to_thread.run_sync(usage.record_cost, conn, cost)
        yield sse("done", {"citations": pick_citations(answer, tool_results), "suggestions": suggestions})
        logger.info("chat ok latency=%.1fs input_tokens=%d output_tokens=%d cost_usd=%.4f",
                    time.perf_counter() - started, u.input_tokens if u else 0,
                    u.output_tokens if u else 0, cost)
    except Exception as e:
        if reserved:
            await to_thread.run_sync(usage.release_question, conn)
        # 只記錯誤類型，不記內容（錯誤訊息裡可能夾帶使用者的問題）
        logger.error("chat failed latency=%.1fs error=%s", time.perf_counter() - started,
                     type(e).__name__)
        yield sse("error", {"message": usage.ERROR_MESSAGE})
    finally:
        await to_thread.run_sync(pool.putconn, conn)
