"""Claude integrations against a fake HTTP transport (real SDK, no API calls).

Run from backend/:  python -m pytest tests
"""

import asyncio
import json

import anthropic
import httpx
import pytest

from app.api.v1.endpoints import chat
from app.config import settings
from app.ml import sentiment

GOOD = {"sentiment_score": -1.4, "quality_score": 71, "summary": "Fine.", "key_risks": ["a"]}
THINKING = {"type": "thinking", "thinking": "", "signature": "sig"}


def _message(content, stop="end_turn"):
    return {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "served-model",
        "content": content, "stop_reason": stop, "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 5},
    }


def _sse(blocks, stop):
    """blocks: (content_block, [deltas])"""
    events = [{"type": "message_start", "message": _message([], None)}]
    for i, (block, deltas) in enumerate(blocks):
        events.append({"type": "content_block_start", "index": i, "content_block": block})
        events += [{"type": "content_block_delta", "index": i, "delta": d} for d in deltas]
        events.append({"type": "content_block_stop", "index": i})
    events.append({"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
                   "usage": {"output_tokens": 5}})
    events.append({"type": "message_stop"})
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)


@pytest.fixture
def analyse(monkeypatch):
    def run(reply):
        sent = []

        def handler(request):
            sent.append(json.loads(request.content))
            return httpx.Response(200, json=reply)

        real = anthropic.Anthropic
        monkeypatch.setattr(settings, "anthropic_api_key", "test")
        monkeypatch.setattr(sentiment.anthropic, "Anthropic", lambda **kw: real(
            **kw, http_client=httpx.Client(transport=httpx.MockTransport(handler))))
        return sentiment.analyse_filing("Fund: X"), sent[0]

    return run


def test_sentiment_skips_thinking_and_clamps(analyse):
    result, sent = analyse(_message([THINKING, {"type": "text", "text": json.dumps(GOOD)}]))
    assert (result.sentiment_score, result.quality_score) == (-1.0, 71.0)
    assert result.claude_model == "served-model"
    assert sent["model"] == settings.sentiment_model
    assert sent["output_config"]["format"]["schema"]["additionalProperties"] is False


@pytest.mark.parametrize("content,stop", [
    ([], "refusal"),
    ([THINKING], "max_tokens"),
    ([{"type": "text", "text": '{"sentiment'}], "schema_enforcement_failed"),
    ([{"type": "text", "text": '{"sentiment'}], "end_turn"),
])
def test_sentiment_unusable_reply_returns_none(analyse, content, stop):
    assert analyse(_message(content, stop))[0] is None


def _chat(monkeypatch, replies):
    sent, headers = [], []

    def handler(request):
        sent.append(json.loads(request.content))
        headers.append(request.headers)
        return httpx.Response(200, text=replies[len(sent) - 1],
                              headers={"content-type": "text/event-stream"})

    async def fake_tool(name, args, ctx):
        return "{}"

    monkeypatch.setattr(chat, "execute_tool", fake_tool)
    monkeypatch.setattr(chat, "_anthropic", anthropic.AsyncAnthropic(
        api_key="test",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))))
    body = chat.ChatRequest(messages=[{"role": "user", "content": "What is cheap?"}])

    async def collect():
        return [json.loads(line) async for line in chat._stream_chat(body)]

    return asyncio.run(collect()), sent, headers


def test_chat_tool_round(monkeypatch):
    first = _sse([
        (THINKING, [{"type": "signature_delta", "signature": "reasoning"}]),
        (THINKING, [{"type": "thinking_delta", "thinking": "Checking "},
                    {"type": "thinking_delta", "thinking": "the board."},
                    {"type": "signature_delta", "signature": "note"}]),
        ({"type": "tool_use", "id": "toolu_1", "name": "get_fund_overview", "input": {}},
         [{"type": "input_json_delta", "partial_json": "{}"}]),
    ], "tool_use")
    second = _sse([({"type": "text", "text": ""}, [{"type": "text_delta", "text": "NAC."}])], "end_turn")
    lines, sent, headers = _chat(monkeypatch, [first, second])

    assert {"type": "status", "text": "Checking the board."} in lines
    assert {"type": "text", "delta": "NAC."} in lines
    assert not [x for x in lines if x["type"] == "error"]
    assert lines[-1]["type"] == "done" and lines[-1]["usage"]["input"] == 20

    assert sent[0]["model"] == settings.chat_model
    assert sent[0]["fallbacks"] == "default"
    for beta in chat.BETAS:
        assert beta in headers[0]["anthropic-beta"]

    # History must be append-only, with thinking blocks (empty ones too) sent back.
    n = len(sent[0]["messages"])
    assert sent[1]["messages"][:n] == sent[0]["messages"]
    assert [sent[1][k] for k in ("system", "tools")] == [sent[0][k] for k in ("system", "tools")]
    assert [(b["type"], b.get("thinking")) for b in sent[1]["messages"][n]["content"]] == [
        ("thinking", ""), ("thinking", "Checking the board."), ("tool_use", None)]


def test_chat_refusal(monkeypatch):
    lines, _, _ = _chat(monkeypatch, [_sse([], "refusal")])
    assert [x["type"] for x in lines] == ["error", "done"]
