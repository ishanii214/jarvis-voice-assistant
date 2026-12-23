import logging

import pytest

from core.config import ConfigError, load_llm_settings, load_settings
from core.logging_config import setup_logging


def test_defaults():
    settings = load_settings()
    assert settings.llm.provider == "groq"
    assert settings.llm.api_key is None
    assert settings.memory_max_messages == 20
    assert settings.log_file is None


def test_blank_values_use_defaults(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "  ")
    assert load_settings().llm.provider == "groq"


def test_each_provider_reads_only_its_own_key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "groq-key")
    assert load_llm_settings("groq").api_key == "groq-key"
    assert load_llm_settings("openai").api_key is None


def test_api_keys_are_hidden_when_printed(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "groq-secret")
    monkeypatch.setenv("STT_API_KEY", "stt-secret")
    assert "secret" not in repr(load_settings())


def test_bad_number_names_the_setting(monkeypatch):
    monkeypatch.setenv("TTS_RATE", "fast")
    with pytest.raises(ConfigError, match="TTS_RATE"):
        load_settings()


@pytest.fixture
def restore_logging():
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    for handler in root.handlers:
        if handler not in handlers:
            handler.close()
    root.handlers[:] = handlers
    root.setLevel(level)


def test_log_file_is_written(monkeypatch, tmp_path, restore_logging):
    log_file = tmp_path / "logs" / "jarvis.log"
    monkeypatch.setenv("LOG_FILE", str(log_file))
    setup_logging(load_settings())
    logging.getLogger("test").info("hello")
    assert "hello" in log_file.read_text(encoding="utf-8")


def test_unknown_log_level(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "LOUD")
    with pytest.raises(ConfigError, match="LOUD"):
        setup_logging(load_settings())
