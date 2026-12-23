import json

import httpx
import pytest

import brain.llm as llm_module
from brain.llm import (
    PROVIDERS,
    LLMError,
    Message,
    TransientLLMError,
    create_llm,
)
from core.config import LLMSettings

MESSAGES = [Message("system", "Be brief"), Message("user", "Hi")]
CHAT_REPLY = {"choices": [{"message": {"content": " Hello "}}]}


@pytest.fixture(autouse=True)
def fast_retries(monkeypatch):
    """Record backoff delays without actually sleeping."""
    delays = []
    monkeypatch.setattr(llm_module.time, "sleep", delays.append)
    return delays


def provider(name, handler, api_key="test-key"):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return PROVIDERS[name](LLMSettings(name, api_key=api_key), client)


def responder(*responses):
    """A handler that returns each response in turn and records the requests."""
    seen = []
    queue = list(responses)

    def handler(request):
        seen.append(request)
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, Exception):
            raise item
        return item

    handler.seen = seen
    return handler


@pytest.mark.parametrize("name", ["groq", "openai", "ollama"])
def test_openai_compatible_request(name):
    handler = responder(httpx.Response(200, json=CHAT_REPLY))
    key = None if name == "ollama" else "test-key"
    llm = provider(name, handler, key)
    assert llm.chat(MESSAGES) == "Hello"

    body = json.loads(handler.seen[0].content)
    assert handler.seen[0].url.path.endswith("/chat/completions")
    assert handler.seen[0].headers.get("authorization") == (key and "Bearer test-key")
    assert body["model"] == llm.default_model
    assert [m["role"] for m in body["messages"]] == ["system", "user"]


def test_anthropic_request():
    blocks = [
        {"type": "thinking", "thinking": "hm"},
        {"type": "text", "text": "Hello"},
    ]
    handler = responder(httpx.Response(200, json={"content": blocks}))
    assert provider("anthropic", handler).chat(MESSAGES) == "Hello"
    body = json.loads(handler.seen[0].content)
    assert handler.seen[0].headers["x-api-key"] == "test-key"
    assert body["system"] == "Be brief"
    assert [m["role"] for m in body["messages"]] == ["user"]


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(401, text="bad key"), "401"),
        (httpx.Response(200, text="not json"), "invalid JSON"),
        (httpx.Response(200, json={}), "unexpected response"),
    ],
)
def test_permanent_errors_are_not_retried(response, message):
    handler = responder(response)
    with pytest.raises(LLMError) as info:
        provider("groq", handler).chat(MESSAGES)
    assert message in str(info.value)
    assert not isinstance(info.value, TransientLLMError)
    assert len(handler.seen) == 1


def test_retries_then_succeeds(fast_retries):
    handler = responder(
        httpx.Response(503, text="busy"),
        httpx.Response(200, json=CHAT_REPLY),
    )
    assert provider("groq", handler).chat(MESSAGES) == "Hello"
    assert len(handler.seen) == 2
    assert len(fast_retries) == 1


def test_empty_reply_is_retried_then_raises(fast_retries):
    handler = responder(
        httpx.Response(200, json={"choices": [{"message": {"content": None}}]})
    )
    with pytest.raises(TransientLLMError, match="empty"):
        provider("groq", handler).chat(MESSAGES)
    assert len(handler.seen) == 3


def test_rate_limit_honours_retry_after(fast_retries):
    handler = responder(
        httpx.Response(429, headers={"retry-after": "4"}, text="slow down"),
        httpx.Response(200, json=CHAT_REPLY),
    )
    assert provider("groq", handler).chat(MESSAGES) == "Hello"
    assert fast_retries == [4.0]


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ReadTimeout])
def test_network_failures_are_retried_then_raise(error, fast_retries):
    handler = responder(error("failed"))
    with pytest.raises(TransientLLMError, match="Could not reach groq"):
        provider("groq", handler).chat(MESSAGES)
    assert len(handler.seen) == 3


@pytest.mark.parametrize("name", ["groq", "openai", "anthropic"])
def test_missing_key(name):
    with pytest.raises(LLMError, match=f"{name.upper()}_API_KEY"):
        create_llm(LLMSettings(name))


def test_unknown_provider():
    with pytest.raises(LLMError, match="Unknown LLM_PROVIDER"):
        create_llm(LLMSettings("nope"))
