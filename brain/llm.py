from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import httpx

from core.config import LLMSettings, get_settings

Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class Message:
    role: Role
    content: str


class LLMError(RuntimeError):
    pass


class LLMProvider(ABC):
    name: str
    default_model: str
    default_base_url: str
    requires_api_key = True

    def __init__(self, settings: LLMSettings, client: httpx.Client | None = None):
        if self.requires_api_key and not settings.api_key:
            raise LLMError(f"{self.name.upper()}_API_KEY is not set in .env")
        self.model = settings.model or self.default_model
        self.base_url = (settings.base_url or self.default_base_url).rstrip("/")
        self._api_key = settings.api_key
        self._client = client or httpx.Client(timeout=settings.timeout)

    @abstractmethod
    def chat(self, messages: Sequence[Message]) -> str:
        """Return the assistant's reply to the conversation."""

    def close(self) -> None:
        self._client.close()

    def _post(self, path: str, payload: dict, headers: dict[str, str]) -> dict:
        try:
            response = self._client.post(
                f"{self.base_url}{path}", json=payload, headers=headers
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as error:
            detail = error.response.text[:300]
            raise LLMError(
                f"{self.name} returned {error.response.status_code}: {detail}"
            ) from error
        except httpx.HTTPError as error:
            raise LLMError(f"Could not reach {self.name}: {error}") from error
        except ValueError as error:
            raise LLMError(f"{self.name} returned invalid JSON") from error

    def _require_text(self, text: str | None) -> str:
        if not text or not text.strip():
            raise LLMError(f"{self.name} returned an empty reply")
        return text.strip()


PROVIDERS: dict[str, type[LLMProvider]] = {}


def register(cls: type[LLMProvider]) -> type[LLMProvider]:
    PROVIDERS[cls.name] = cls
    return cls


class OpenAICompatibleProvider(LLMProvider):
    def chat(self, messages: Sequence[Message]) -> str:
        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}
        payload = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        data = self._post("/chat/completions", payload, headers)
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise LLMError(f"{self.name} returned an unexpected response") from error
        return self._require_text(text)


@register
class GroqProvider(OpenAICompatibleProvider):
    name = "groq"
    default_model = "openai/gpt-oss-120b"
    default_base_url = "https://api.groq.com/openai/v1"


@register
class OllamaProvider(OpenAICompatibleProvider):
    name = "ollama"
    default_model = "llama3.2"
    default_base_url = "http://localhost:11434/v1"
    requires_api_key = False


@register
class OpenAIProvider(OpenAICompatibleProvider):
    name = "openai"
    default_model = "gpt-6.1-terra"
    default_base_url = "https://api.openai.com/v1"


@register
class AnthropicProvider(LLMProvider):
    name = "anthropic"
    default_model = "claude-sonnet-5-6"
    default_base_url = "https://api.anthropic.com/v1"
    max_tokens = 4096

    def chat(self, messages: Sequence[Message]) -> str:
        payload = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "messages": [
                {"role": m.role, "content": m.content}
                for m in messages
                if m.role != "system"
            ],
        }
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        if system:
            payload["system"] = system
        headers = {"x-api-key": self._api_key, "anthropic-version": "2023-06-01"}
        data = self._post("/messages", payload, headers)
        try:
            text = "".join(b["text"] for b in data["content"] if b["type"] == "text")
        except (KeyError, TypeError) as error:
            raise LLMError(f"{self.name} returned an unexpected response") from error
        return self._require_text(text)


def create_llm(settings: LLMSettings | None = None) -> LLMProvider:
    settings = settings or get_settings().llm
    try:
        provider = PROVIDERS[settings.provider]
    except KeyError:
        raise LLMError(
            f"Unknown LLM_PROVIDER {settings.provider!r}. "
            f"Available: {', '.join(sorted(PROVIDERS))}"
        ) from None
    return provider(settings)
