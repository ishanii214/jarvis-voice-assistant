import logging
import time
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import httpx

from core.config import LLMSettings, get_settings

logger = logging.getLogger(__name__)

Role = Literal["system", "user", "assistant"]

MAX_ATTEMPTS = 3
MAX_BACKOFF = 10.0
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


@dataclass(frozen=True)
class Message:
    role: Role
    content: str


class LLMError(RuntimeError):
    pass


class TransientLLMError(LLMError):
    """A failure worth retrying: a timeout, rate limit, 5xx or empty reply."""

    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class LLMProvider(ABC):
    name: str
    default_model: str
    default_base_url: str
    requires_api_key = True
    retry_base = 1.0

    def __init__(self, settings: LLMSettings, client: httpx.Client | None = None):
        if self.requires_api_key and not settings.api_key:
            raise LLMError(f"{self.name.upper()}_API_KEY is not set in .env")
        self.model = settings.model or self.default_model
        self.base_url = (settings.base_url or self.default_base_url).rstrip("/")
        self._api_key = settings.api_key
        self._client = client or httpx.Client(timeout=settings.timeout)

    def chat(self, messages: Sequence[Message]) -> str:
        """Return the assistant's reply, retrying transient failures."""
        last: TransientLLMError | None = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                return self._chat_once(messages)
            except TransientLLMError as error:
                last = error
                if attempt == MAX_ATTEMPTS:
                    break
                delay = error.retry_after
                if delay is None:
                    delay = self.retry_base * attempt
                logger.warning(
                    "%s attempt %d/%d failed (%s); retrying in %.1fs",
                    self.name,
                    attempt,
                    MAX_ATTEMPTS,
                    error,
                    delay,
                )
                time.sleep(min(delay, MAX_BACKOFF))
        raise last

    @abstractmethod
    def _chat_once(self, messages: Sequence[Message]) -> str:
        """One attempt at getting the assistant's reply."""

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
            status = error.response.status_code
            if status in RETRYABLE_STATUS:
                raise TransientLLMError(
                    f"{self.name} returned {status}", _retry_after(error.response)
                ) from error
            detail = error.response.text[:300]
            raise LLMError(f"{self.name} returned {status}: {detail}") from error
        except httpx.TransportError as error:
            # Timeouts and network errors are worth another try.
            raise TransientLLMError(f"Could not reach {self.name}: {error}") from error
        except httpx.HTTPError as error:
            raise LLMError(f"Could not reach {self.name}: {error}") from error
        except ValueError as error:
            raise LLMError(f"{self.name} returned invalid JSON") from error

    def _require_text(self, text: str | None) -> str:
        if not text or not text.strip():
            raise TransientLLMError(f"{self.name} returned an empty reply")
        return text.strip()


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after")
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


PROVIDERS: dict[str, type[LLMProvider]] = {}


def register(cls: type[LLMProvider]) -> type[LLMProvider]:
    PROVIDERS[cls.name] = cls
    return cls


class OpenAICompatibleProvider(LLMProvider):
    def _chat_once(self, messages: Sequence[Message]) -> str:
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

    def _chat_once(self, messages: Sequence[Message]) -> str:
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
