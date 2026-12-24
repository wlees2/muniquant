"""AI chat endpoint: Claude with tool use over the platform's signal data.

POST /api/v1/chat — auth-gated (router-level require_auth), streams NDJSON:
  {"type":"text","delta":...}     assistant text token(s)
  {"type":"tool","name","label"}  a data lookup started (UI breadcrumb)
  {"type":"status","text"}        "Thinking…" or a progress note between lookups
  {"type":"error","message"}      terminal error for this turn
  {"type":"done"}                 always the last line

History is client-held (ephemeral) — the request carries the whole
conversation. Tools are strictly read-only (see app/ai/tools.py).
"""

import datetime as dt
import json
import logging
import time
from collections import defaultdict, deque
from typing import Literal

import anthropic
from anthropic import AsyncAnthropic
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.ai.prompt import SYSTEM_PROMPT
from app.ai.tools import TOOL_LABELS, TOOLS, ToolContext, execute_tool
from app.config import settings
from app.core.security import require_auth
from app.database import AsyncSessionLocal
from app.models.auth import User

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/chat", tags=["chat"])

EFFORT = "medium"
MAX_TOKENS = 16_000        # thinking is always on and counts against this
BETAS = [
    "server-side-fallback-2026-07-01",      # fallbacks="default"
    "thinking-display-updates-2026-08-18",  # display="updates"
]
MAX_TOOL_ITERATIONS = 6
MAX_HISTORY = 40

# In-memory per-user rate limits. Single uvicorn worker, resets on redeploy —
# fine for a two-user app; move to Redis if the user base grows.
RPM, RPD = 8, 80
_minute: dict[str, deque] = defaultdict(deque)
_daily: dict[str, tuple[dt.date, int]] = {}

_anthropic: AsyncAnthropic | None = None


def _client() -> AsyncAnthropic:
    global _anthropic
    if _anthropic is None:
        _anthropic = AsyncAnthropic(api_key=settings.anthropic_api_key)
    return _anthropic


def _check_rate(username: str) -> None:
    now = time.monotonic()
    q = _minute[username]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= RPM:
        raise HTTPException(429, "Rate limit reached — try again in a minute.")
    today = dt.date.today()
    day, n = _daily.get(username, (today, 0))
    if day != today:
        day, n = today, 0
    if n >= RPD:
        raise HTTPException(429, "Daily chat limit reached — resets tomorrow.")
    q.append(now)
    _daily[username] = (day, n + 1)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=8000)


class PageContext(BaseModel):
    """What the user is looking at, so "why is this one rich?" resolves."""

    tab: str | None = Field(default=None, max_length=64)
    ticker: str | None = Field(default=None, max_length=10)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=MAX_HISTORY)
    context: PageContext | None = None


# Tab id -> the name the user sees, so the model can refer to it naturally
TAB_NAMES = {
    "dashboard": "Dislocation Monitor (Dashboard)",
    "tey": "TEY Monitor",
    "fund-flow": "Trading Flow Tracker",
    "returns": "Returns Monitor",
    "distribution": "Distribution Sustainability",
    "architecture": "System Architecture",
    "chat": "AI Analyst (full page)",
}


def _context_line(ctx: PageContext | None) -> str:
    if not ctx or not ctx.tab:
        return ""
    where = TAB_NAMES.get(ctx.tab, ctx.tab)
    line = f" The user is currently viewing the {where} tab."
    if ctx.ticker:
        line += (
            f" They have {ctx.ticker.upper()} selected — resolve bare references like"
            f' "this fund" or "it" to {ctx.ticker.upper()} unless they name another.'
        )
    return line


def _line(obj: dict) -> str:
    return json.dumps(obj) + "\n"


async def _stream_chat(body: ChatRequest):
    messages: list = [m.model_dump() for m in body.messages]
    # Accumulated across tool iterations and reported on the final line —
    # railway logs only surface uvicorn access lines, so the response is the
    # only place cost and cache behaviour are observable.
    usage = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    # Date as a trailing system message: operator-authority, and it sits after
    # the cached prefix so the frozen SYSTEM_PROMPT stays byte-stable.
    messages.append(
        {
            "role": "system",
            "content": (
                f"Today's date is {dt.date.today().isoformat()}."
                + _context_line(body.context)
            ),
        }
    )

    try:
        async with AsyncSessionLocal() as db:
            ctx = ToolContext(db)
            for _ in range(MAX_TOOL_ITERATIONS):
                note = ""
                async with _client().beta.messages.stream(
                    model=settings.chat_model,
                    max_tokens=MAX_TOKENS,
                    betas=BETAS,
                    # If a safety classifier declines, the API retries on the
                    # model Anthropic recommends for that category.
                    fallbacks="default",
                    # Reasoning stays hidden; notes between lookups come back as text.
                    thinking={"type": "adaptive", "display": "updates"},
                    output_config={"effort": EFFORT},
                    system=[
                        {
                            "type": "text",
                            "text": SYSTEM_PROMPT,
                            "cache_control": {"type": "ephemeral"},
                        }
                    ],
                    tools=TOOLS,
                    messages=messages,
                ) as stream:
                    async for event in stream:
                        if event.type == "content_block_start":
                            if event.content_block.type == "thinking":
                                note = ""
                                yield _line({"type": "status", "text": "Thinking…"})
                            elif event.content_block.type == "tool_use":
                                name = event.content_block.name
                                yield _line(
                                    {
                                        "type": "tool",
                                        "name": name,
                                        "label": TOOL_LABELS.get(name, "Looking up data…"),
                                    }
                                )
                        elif (
                            event.type == "content_block_delta"
                            and event.delta.type == "text_delta"
                        ):
                            yield _line({"type": "text", "delta": event.delta.text})
                        elif (
                            event.type == "content_block_delta"
                            and event.delta.type == "thinking_delta"
                            and event.delta.thinking
                        ):
                            # The UI replaces its status line, so send the note so far.
                            note += event.delta.thinking
                            yield _line({"type": "status", "text": note})
                    final = await stream.get_final_message()

                usage["input"] += final.usage.input_tokens or 0
                usage["output"] += final.usage.output_tokens or 0
                usage["cache_read"] += final.usage.cache_read_input_tokens or 0
                usage["cache_write"] += final.usage.cache_creation_input_tokens or 0

                if final.stop_reason == "tool_use":
                    # Full content back (preserves thinking blocks for the next
                    # turn on the same model); ALL tool results in ONE user msg.
                    messages.append({"role": "assistant", "content": final.content})
                    results = []
                    for block in final.content:
                        if block.type != "tool_use":
                            continue
                        try:
                            out = await execute_tool(block.name, block.input, ctx)
                            results.append(
                                {
                                    "type": "tool_result",
                                    "tool_use_id": block.id,
                                    "content": out,
                                }
                            )
                        except Exception as exc:
                            logger.exception("chat tool %s failed", block.name)
                            results.append(
                                {
                                    "type": "tool_result",
                                    "tool_use_id": block.id,
                                    "content": f"Tool error: {exc}",
                                    "is_error": True,
                                }
                            )
                    messages.append({"role": "user", "content": results})
                    continue

                if final.stop_reason == "refusal":
                    yield _line(
                        {"type": "error", "message": "The assistant declined this request."}
                    )
                elif final.stop_reason == "max_tokens":
                    yield _line(
                        {"type": "error", "message": "Response hit the length limit."}
                    )
                break
            else:
                yield _line(
                    {
                        "type": "error",
                        "message": "Stopped after too many data lookups — try a narrower question.",
                    }
                )
    except anthropic.APIStatusError as exc:
        logger.error("Anthropic API error %s: %s", exc.status_code, exc.message)
        yield _line({"type": "error", "message": "AI service error — please try again."})
    except Exception:
        logger.exception("chat stream failed")
        yield _line({"type": "error", "message": "Something went wrong — please try again."})

    yield _line({"type": "done", "usage": usage})


@router.post("")
async def chat(body: ChatRequest, user: User = Depends(require_auth)):
    if not settings.anthropic_api_key:
        raise HTTPException(503, "AI chat is not configured.")
    if body.messages[-1].role != "user":
        raise HTTPException(422, "Last message must be from the user.")
    _check_rate(user.username)
    return StreamingResponse(
        _stream_chat(body),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
