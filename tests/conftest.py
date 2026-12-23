import json

import pytest

from core import config

PREFIXES = (
    "LLM_",
    "GROQ_",
    "OLLAMA_",
    "OPENAI_",
    "ANTHROPIC_",
    "STT_",
    "TTS_",
    "LOG_",
    "MEMORY_",
    "SYSTEM_PROMPT",
)


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch):
    """Keep tests away from the real .env and any real API keys."""
    for name in list(config.os.environ):
        if name.upper().startswith(PREFIXES):
            monkeypatch.delenv(name)
    monkeypatch.setattr(config, "load_dotenv", lambda *args, **kwargs: False)
    config.get_settings.cache_clear()
    yield
    config.get_settings.cache_clear()


class FakeLLM:
    """Returns scripted replies in order and records what it was sent."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def chat(self, messages):
        self.calls.append(list(messages))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, str) else json.dumps(reply)


@pytest.fixture
def fake_llm():
    return FakeLLM
