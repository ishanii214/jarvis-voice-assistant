import importlib

import pytest


@pytest.mark.parametrize(
    "module",
    [
        "app.main",
        "app.engine",
        "app.console",
        "app.presenter",
        "brain.llm",
        "brain.memory",
        "brain.planner",
        "core.config",
        "core.logging_config",
        "tools.document_search",
        "tools.local_store",
        "tools.registry",
        "voice.speech_to_text",
        "voice.text_to_speech",
        "web.server",
    ],
)
def test_module_imports(module):
    importlib.import_module(module)
