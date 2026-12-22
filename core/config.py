import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class LLMSettings:
    provider: str
    model: str | None = None
    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None
    timeout: float = 60.0


@dataclass(frozen=True)
class STTSettings:
    provider: str
    language: str
    api_key: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class TTSSettings:
    provider: str
    voice: str | None
    rate: int


@dataclass(frozen=True)
class Settings:
    llm: LLMSettings
    stt: STTSettings
    tts: TTSSettings
    system_prompt: str
    memory_max_messages: int
    log_level: str
    log_file: Path | None


def _get(name: str, default: str | None = None) -> str | None:
    return os.getenv(name, "").strip() or default


def _number(name: str, default, cast=int):
    value = _get(name)
    if value is None:
        return default
    try:
        return cast(value)
    except ValueError:
        raise ConfigError(f"{name} must be a number, got {value!r}") from None


def load_llm_settings(provider: str | None = None) -> LLMSettings:
    """Read <PROVIDER>_MODEL, _API_KEY and _BASE_URL for the chosen provider."""
    provider = (provider or _get("LLM_PROVIDER", "groq")).lower()
    prefix = provider.upper()
    return LLMSettings(
        provider=provider,
        model=_get(f"{prefix}_MODEL"),
        api_key=_get(f"{prefix}_API_KEY"),
        base_url=_get(f"{prefix}_BASE_URL"),
        timeout=_number("LLM_TIMEOUT", 60.0, float),
    )


def load_settings() -> Settings:
    load_dotenv(BASE_DIR / ".env")
    log_file = _get("LOG_FILE")
    return Settings(
        llm=load_llm_settings(),
        stt=STTSettings(
            provider=_get("STT_PROVIDER", "google").lower(),
            language=_get("STT_LANGUAGE", "en-US"),
            api_key=_get("STT_API_KEY"),
        ),
        tts=TTSSettings(
            provider=_get("TTS_PROVIDER", "sapi").lower(),
            voice=_get("TTS_VOICE"),
            rate=_number("TTS_RATE", 0),
        ),
        system_prompt=_get(
            "SYSTEM_PROMPT",
            "You are Jarvis, a helpful voice assistant. Keep replies short and easy to say aloud.",
        ),
        memory_max_messages=_number("MEMORY_MAX_MESSAGES", 20),
        log_level=_get("LOG_LEVEL", "INFO").upper(),
        log_file=BASE_DIR / log_file if log_file else None,
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()
