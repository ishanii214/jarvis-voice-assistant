import json

import httpx
import pytest

from brain.llm import PROVIDERS, LLMError, Message, create_llm
from core.config import LLMSettings

MESSAGES = [Message("system", "Be brief"), Message("user", "Hi")]
CHAT_REPLY = {"choices": [{"message": {"content": " Hello "}}]}


def provider(name, handler, api_key="test-key"):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return PROVIDERS[name](LLMSettings(name, api_key=api_key), client)


@pytest.mark.parametrize("name", ["groq", "openai", "ollama"])
def test_openai_compatible_request(name):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=CHAT_REPLY)

    key = None if name == "ollama" else "test-key"
    llm = provider(name, handler, key)
    assert llm.chat(MESSAGES) == "Hello"

    body = json.loads(seen[0].content)
    assert seen[0].url.path.endswith("/chat/completions")
    assert seen[0].headers.get("authorization") == (key and "Bearer test-key")
    assert body["model"] == llm.default_model
    assert [m["role"] for m in body["messages"]] == ["system", "user"]


def test_anthropic_request():
    seen = []

    def handler(request):
        seen.append(request)
        blocks = [
            {"type": "thinking", "thinking": "hm"},
            {"type": "text", "text": "Hello"},
        ]
        return httpx.Response(200, json={"content": blocks})

    assert provider("anthropic", handler).chat(MESSAGES) == "Hello"
    body = json.loads(seen[0].content)
    assert seen[0].headers["x-api-key"] == "test-key"
    assert body["system"] == "Be brief"
    assert [m["role"] for m in body["messages"]] == ["user"]


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(401, text="bad key"), "401"),
        (httpx.Response(200, text="not json"), "invalid JSON"),
        (httpx.Response(200, json={}), "unexpected response"),
        (
            httpx.Response(200, json={"choices": [{"message": {"content": None}}]}),
            "empty",
        ),
    ],
)
def test_bad_responses_become_llm_errors(response, message):
    with pytest.raises(LLMError, match=message):
        provider("groq", lambda request: response).chat(MESSAGES)


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ReadTimeout])
def test_network_failures_become_llm_errors(error):
    def handler(request):
        raise error("failed", request=request)

    with pytest.raises(LLMError, match="Could not reach groq"):
        provider("groq", handler).chat(MESSAGES)


@pytest.mark.parametrize("name", ["groq", "openai", "anthropic"])
def test_missing_key(name):
    with pytest.raises(LLMError, match=f"{name.upper()}_API_KEY"):
        create_llm(LLMSettings(name))


def test_unknown_provider():
    with pytest.raises(LLMError, match="Unknown LLM_PROVIDER"):
        create_llm(LLMSettings("nope"))
