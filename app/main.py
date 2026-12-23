from app.console import ConsolePresenter, run_terminal
from app.engine import JarvisEngine
from brain.llm import LLMError, create_llm
from brain.memory import ConversationMemory
from core.config import ConfigError, get_settings
from core.logging_config import setup_logging
from tools.registry import default_registry
from voice.text_to_speech import TTSError, create_tts


def main() -> int:
    try:
        settings = get_settings()
        setup_logging(settings)
        llm = create_llm(settings.llm)
        memory = ConversationMemory(
            settings.system_prompt, settings.memory_max_messages
        )
    except (ConfigError, LLMError, ValueError) as error:
        print(f"Jarvis can't start: {error}")
        return 1

    try:
        tts = create_tts(settings.tts)
    except TTSError as error:
        print(f"[Speech unavailable, showing text only] {error}")
        tts = None

    ui = ConsolePresenter(tts)
    engine = JarvisEngine(llm, memory, default_registry())
    try:
        run_terminal(engine, ui)
    except (KeyboardInterrupt, EOFError):
        print()
    finally:
        if tts:
            tts.close()
        llm.close()
    print("Goodbye.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
