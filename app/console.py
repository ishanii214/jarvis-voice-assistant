import msvcrt
import time

from app.engine import JarvisEngine
from app.presenter import Presenter
from voice.speech_to_text import listen
from voice.text_to_speech import TTSProvider

QUIT_WORDS = {"q", "quit", "exit"}


def clear_keys() -> None:
    while msvcrt.kbhit():
        msvcrt.getwch()


class ConsolePresenter(Presenter):
    """Drives Jarvis from the terminal: prints, typed input and speech."""

    def __init__(self, tts: TTSProvider | None = None):
        self.tts = tts

    def status(self, message: str) -> None:
        print(message)

    def tool_failed(self, label: str, message: str) -> None:
        print(f"[Tool failed] {label}: {message}")

    def ai_failed(self, message: str) -> None:
        print(f"[AI failed] {message}")

    def confirm(self, tool_label: str, details: dict[str, str], question: str) -> bool:
        summary = "\n".join(f"  {label}: {value}" for label, value in details.items())
        print(f"\nProposed {tool_label}:\n{summary}")
        clear_keys()
        if self.tts:
            self.tts.speak(f"{question} Please check the details and type y or n.")
        try:
            while True:
                answer = input(f"{question} (y/n): ").strip().lower()
                if answer in ("y", "yes"):
                    return True
                if answer in ("n", "no"):
                    return False
                print("Please type y or n.")
        finally:
            if self.tts:
                self.tts.stop()

    def reply(self, text: str) -> bool:
        print(f"\nJarvis: {text}")
        if not self.tts:
            return False
        print("(press any key to interrupt)")
        clear_keys()
        self.tts.speak(text.replace("_", " "))
        while self.tts.is_speaking:
            if msvcrt.kbhit():
                self.tts.stop()
                clear_keys()
                print("[Stopped]")
                return True
            time.sleep(0.05)
        return False


def run_terminal(engine: JarvisEngine, ui: ConsolePresenter) -> None:
    print("\nJarvis is ready.")
    interrupted = False
    while True:
        label = "Correct me" if interrupted else "You"
        clear_keys()
        typed = input(
            f"\n{label} [Enter = speak, or type a message, q = quit]: "
        ).strip()
        if typed.lower() in QUIT_WORDS:
            return
        text = typed or listen()
        if text:
            interrupted = engine.handle(text, ui)
