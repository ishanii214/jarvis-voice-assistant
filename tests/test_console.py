import pytest

from app import console, main
from app.console import ConsolePresenter, run_terminal
from app.engine import JarvisEngine
from brain.memory import ConversationMemory
from tools.registry import default_registry

CHAT = {"action": "chat", "text": "A long reply"}
DETAILS = {"To": "Sam", "Subject": "Hi", "Body": "Hello"}


class FakeKeyboard:
    def __init__(self):
        self.pressed = False

    def kbhit(self):
        return self.pressed

    def getwch(self):
        self.pressed = False
        return "x"


class FakeTTS:
    """Speaks until stopped, or for a few checks if nobody interrupts."""

    def __init__(self, keyboard=None):
        self.keyboard = keyboard
        self.spoken = []
        self.remaining = 0

    def speak(self, text, wait=False):
        self.spoken.append(text)
        self.remaining = 3
        if self.keyboard:
            self.keyboard.pressed = True

    def stop(self):
        self.remaining = 0

    @property
    def is_speaking(self):
        self.remaining -= 1
        return self.remaining > 0


@pytest.fixture(autouse=True)
def keyboard(monkeypatch):
    fake = FakeKeyboard()
    monkeypatch.setattr(console, "msvcrt", fake)
    return fake


@pytest.fixture
def answers(monkeypatch):
    def install(*lines):
        remaining = iter(lines)
        monkeypatch.setattr("builtins.input", lambda prompt="": next(remaining))

    return install


def test_confirm_accepts_a_clear_yes(answers):
    answers("y")
    assert ConsolePresenter().confirm("email draft", DETAILS, "Save?") is True


def test_confirm_only_a_clear_yes_approves(answers):
    answers("", "maybe", "yep", "n")
    assert ConsolePresenter().confirm("email draft", DETAILS, "Save?") is False


def test_details_are_shown_before_asking(monkeypatch, capsys):
    shown = []

    def fake_input(prompt=""):
        shown.append(capsys.readouterr().out)
        return "n"

    monkeypatch.setattr("builtins.input", fake_input)
    ConsolePresenter().confirm("email draft", DETAILS, "Save?")
    assert all(value in shown[0] for value in ("Sam", "Hi", "Hello"))


def test_reply_without_tts_returns_false(capsys):
    assert ConsolePresenter(None).reply("hello there") is False
    assert "hello there" in capsys.readouterr().out


def test_reply_can_be_interrupted(keyboard, capsys):
    ui = ConsolePresenter(FakeTTS(keyboard))
    assert ui.reply("a long spoken reply") is True
    assert "[Stopped]" in capsys.readouterr().out


def test_reply_runs_to_completion(keyboard):
    ui = ConsolePresenter(FakeTTS())
    assert ui.reply("a long spoken reply") is False


def test_tool_and_ai_failures_are_printed(capsys):
    ui = ConsolePresenter()
    ui.tool_failed("Reminder", "disk full")
    ui.ai_failed("rate limited")
    out = capsys.readouterr().out
    assert "[Tool failed] Reminder: disk full" in out
    assert "[AI failed] rate limited" in out


def test_loop_speaks_on_enter_types_otherwise_and_quits(
    fake_llm, answers, monkeypatch, tmp_path
):
    heard = iter(["spoken question", None])
    monkeypatch.setattr(console, "listen", lambda: next(heard))
    answers("", "", "typed question", "Q")
    eng = JarvisEngine(
        fake_llm(CHAT, CHAT),
        ConversationMemory("Be brief"),
        default_registry(store_path=tmp_path / "items.json"),
    )
    run_terminal(eng, ConsolePresenter())
    questions = [m.content for m in eng.memory.messages() if m.role == "user"]
    assert questions == ["spoken question", "typed question"]


def test_start_without_a_key(capsys):
    assert main.main() == 1
    assert "GROQ_API_KEY" in capsys.readouterr().out
