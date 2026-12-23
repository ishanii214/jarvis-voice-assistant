import pytest

from app import main
from brain.llm import LLMError
from brain.memory import ConversationMemory
from tools import local_store
from tools.document_search import SearchResult

REMINDER = {"action": "reminder", "text": "Call bank", "due": "2026-12-24 17:00"}
EMAIL = {"action": "email_draft", "to": "Sam", "subject": "Hi", "body": "Hello"}
CHAT = {"action": "chat", "text": "A long reply"}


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
    monkeypatch.setattr(main, "msvcrt", fake)
    return fake


@pytest.fixture(autouse=True)
def store(monkeypatch, tmp_path):
    path = tmp_path / "items.json"
    monkeypatch.setattr(
        main, "save_reminder", lambda *args: local_store.save_reminder(*args, path=path)
    )
    monkeypatch.setattr(
        main,
        "save_email_draft",
        lambda *args: local_store.save_email_draft(*args, path=path),
    )
    return path


@pytest.fixture
def answers(monkeypatch):
    def install(*lines):
        remaining = iter(lines)
        monkeypatch.setattr("builtins.input", lambda prompt="": next(remaining))

    return install


def jarvis(llm, tts=None):
    return main.Jarvis(llm, ConversationMemory("Be brief"), tts)


def last_reply(bot):
    return bot.memory.messages()[-1].content


def test_answer_names_its_source(fake_llm):
    reply = {
        "action": "answer",
        "text": "Office-Guest.",
        "sources": ["office_guide.txt"],
    }
    bot = jarvis(fake_llm(reply))
    bot.handle("wifi password")
    assert last_reply(bot) == "Office-Guest. Source: office_guide.txt."


def test_missing_answer_is_said_clearly(fake_llm):
    bot = jarvis(fake_llm({"action": "not_found"}))
    bot.handle("capital of France")
    assert last_reply(bot) == main.NOT_FOUND


@pytest.mark.parametrize("plan", [REMINDER, EMAIL])
def test_nothing_is_saved_without_approval(fake_llm, answers, store, plan):
    answers("n")
    bot = jarvis(fake_llm(plan))
    bot.handle("please")
    assert not store.exists()
    assert "did not save" in last_reply(bot)


@pytest.mark.parametrize("plan", [REMINDER, EMAIL])
def test_approved_items_are_saved_once(fake_llm, answers, store, plan):
    answers("y")
    jarvis(fake_llm(plan)).handle("please")
    assert [i["type"] for i in local_store.list_items(path=store)] == [plan["action"]]


def test_only_a_clear_yes_approves(fake_llm, answers, store):
    answers("", "maybe", "yep", "n")
    jarvis(fake_llm(REMINDER)).handle("remind me")
    assert not store.exists()


def test_details_are_shown_before_asking(fake_llm, monkeypatch, capsys):
    shown = []

    def fake_input(prompt=""):
        shown.append(capsys.readouterr().out)
        return "n"

    monkeypatch.setattr("builtins.input", fake_input)
    jarvis(fake_llm(EMAIL)).handle("email Sam")
    assert all(value in shown[0] for value in ("Sam", "Hi", "Hello"))


def test_declined_details_are_remembered_for_corrections(fake_llm, answers):
    answers("n")
    llm = fake_llm(REMINDER, CHAT)
    bot = jarvis(llm)
    bot.handle("remind me")
    bot.handle("make it 6 pm")
    assert any("17:00" in m.content for m in llm.calls[1])


def test_failed_save_is_reported(fake_llm, answers, store, capsys):
    store.write_text("{broken", encoding="utf-8")
    answers("y")
    bot = jarvis(fake_llm(REMINDER))
    bot.handle("remind me")
    assert "was not saved" in last_reply(bot)
    assert "[Tool failed]" in capsys.readouterr().out


def test_failed_search_is_not_reported_as_missing_answer(fake_llm, monkeypatch, capsys):
    def broken(query):
        raise FileNotFoundError("no folder")

    monkeypatch.setattr(main, "search_documents", broken)
    bot = jarvis(fake_llm({"action": "not_found"}))
    bot.handle("wifi")
    assert "search failed" in last_reply(bot)
    assert "[Tool failed]" in capsys.readouterr().out


@pytest.mark.parametrize("failure", [LLMError("down"), "not json"])
def test_ai_failure_leaves_memory_clean(fake_llm, failure):
    bot = jarvis(fake_llm(failure))
    bot.handle("hello")
    assert len(bot.memory) == 0


def test_follow_up_searches_with_the_previous_question(fake_llm, monkeypatch):
    queries = []

    def search(query):
        queries.append(query)
        return [SearchResult("a.txt", "text", 1)]

    monkeypatch.setattr(main, "search_documents", search)
    bot = jarvis(fake_llm(CHAT, CHAT))
    bot.handle("paid leave")
    bot.handle("how many?")
    assert queries[-1] == "paid leave how many?"


def test_key_press_interrupts_and_is_remembered(fake_llm, keyboard):
    bot = jarvis(fake_llm(CHAT), FakeTTS(keyboard))
    assert bot.handle("hello") is True
    assert "interrupted" in last_reply(bot)


def test_uninterrupted_reply(fake_llm):
    bot = jarvis(fake_llm(CHAT), FakeTTS())
    assert bot.handle("hello") is False
    assert last_reply(bot) == "A long reply"


def test_loop_speaks_on_enter_types_otherwise_and_quits(fake_llm, answers, monkeypatch):
    heard = iter(["spoken question", None])
    monkeypatch.setattr(main, "listen", lambda: next(heard))
    answers("", "", "typed question", "Q")
    bot = jarvis(fake_llm(CHAT, CHAT))
    bot.run()
    questions = [m.content for m in bot.memory.messages() if m.role == "user"]
    assert questions == ["spoken question", "typed question"]


def test_start_without_a_key(capsys):
    assert main.main() == 1
    assert "GROQ_API_KEY" in capsys.readouterr().out
