import pytest

from app import main
from brain.llm import LLMError
from brain.memory import ConversationMemory
from tools import local_store
from tools.document_search import SearchResult
from tools.registry import default_registry

REMINDER = {
    "action": "tool",
    "tool": "reminder",
    "args": {"text": "Call bank", "due": "2026-12-24 17:00"},
}
EMAIL = {
    "action": "tool",
    "tool": "email_draft",
    "args": {"to": "Sam", "subject": "Hi", "body": "Hello"},
}
CHAT = {"action": "chat", "text": "A long reply"}
# A short final reply the model gives once a tool step is done.
DONE = {"action": "chat", "text": "Anything else?"}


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


@pytest.fixture
def store(tmp_path):
    return tmp_path / "items.json"


@pytest.fixture
def registry(store):
    return default_registry(store_path=store)


@pytest.fixture
def answers(monkeypatch):
    def install(*lines):
        remaining = iter(lines)
        monkeypatch.setattr("builtins.input", lambda prompt="": next(remaining))

    return install


def jarvis(llm, registry, tts=None):
    return main.Jarvis(llm, ConversationMemory("Be brief"), tts, registry)


def last_reply(bot):
    return bot.memory.messages()[-1].content


def test_answer_names_its_source(fake_llm, registry):
    reply = {
        "action": "answer",
        "text": "Office-Guest.",
        "sources": ["office_guide.txt"],
    }
    bot = jarvis(fake_llm(reply), registry)
    bot.handle("wifi password")
    assert last_reply(bot) == "Office-Guest. Source: office_guide.txt."


def test_missing_answer_is_said_clearly(fake_llm, registry):
    bot = jarvis(fake_llm({"action": "not_found"}), registry)
    bot.handle("capital of France")
    assert last_reply(bot) == main.NOT_FOUND


@pytest.mark.parametrize("plan", [REMINDER, EMAIL])
def test_nothing_is_saved_without_approval(fake_llm, answers, registry, store, plan):
    answers("n")
    bot = jarvis(fake_llm(plan, DONE), registry)
    bot.handle("please")
    assert not store.exists()
    assert "did not save" in last_reply(bot)


@pytest.mark.parametrize(
    ("plan", "kind"), [(REMINDER, "reminder"), (EMAIL, "email_draft")]
)
def test_approved_items_are_saved_once(fake_llm, answers, registry, store, plan, kind):
    answers("y")
    jarvis(fake_llm(plan, DONE), registry).handle("please")
    assert [i["type"] for i in local_store.list_items(path=store)] == [kind]


def test_only_a_clear_yes_approves(fake_llm, answers, registry, store):
    answers("", "maybe", "yep", "n")
    jarvis(fake_llm(REMINDER, DONE), registry).handle("remind me")
    assert not store.exists()


def test_details_are_shown_before_asking(fake_llm, monkeypatch, registry, capsys):
    shown = []

    def fake_input(prompt=""):
        shown.append(capsys.readouterr().out)
        return "n"

    monkeypatch.setattr("builtins.input", fake_input)
    jarvis(fake_llm(EMAIL, DONE), registry).handle("email Sam")
    assert all(value in shown[0] for value in ("Sam", "Hi", "Hello"))


def test_proposed_details_are_remembered_for_corrections(fake_llm, answers, registry):
    answers("n")
    llm = fake_llm(REMINDER, DONE, {"action": "chat", "text": "Sure."})
    bot = jarvis(llm, registry)
    bot.handle("remind me")
    bot.handle("make it 6 pm")
    assert any("17:00" in m.content for m in llm.calls[2])


def test_failed_save_is_reported(fake_llm, answers, registry, store, capsys):
    store.write_text("{broken", encoding="utf-8")
    answers("y")
    bot = jarvis(fake_llm(REMINDER, DONE), registry)
    bot.handle("remind me")
    assert "could not be saved" in last_reply(bot)
    assert "[Tool failed]" in capsys.readouterr().out
    assert store.read_text(encoding="utf-8") == "{broken"


def test_multi_step_runs_tools_then_reports_truthfully(
    fake_llm, answers, registry, store
):
    answers("y", "y")
    summary = {
        "action": "answer",
        "text": "Leave is 18 days.",
        "sources": ["leave_policy.txt"],
    }
    bot = jarvis(fake_llm(REMINDER, EMAIL, summary), registry)
    bot.handle("summarise leave, remind me, and email Priya")
    assert [i["type"] for i in local_store.list_items(path=store)] == [
        "reminder",
        "email_draft",
    ]
    reply = last_reply(bot)
    assert "Leave is 18 days." in reply
    assert "reminder is saved" in reply
    assert "email draft is saved" in reply


def test_finalize_failure_after_a_save_reports_truthfully(
    fake_llm, answers, registry, store
):
    answers("y")
    bot = jarvis(fake_llm(REMINDER, LLMError("down")), registry)
    bot.handle("remind me")
    assert [i["type"] for i in local_store.list_items(path=store)] == ["reminder"]
    reply = last_reply(bot)
    assert "reminder is saved" in reply
    assert "Sorry" not in reply


def test_uncertain_save_is_reported_not_claimed_done(
    fake_llm, answers, monkeypatch, registry
):
    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("tools.registry.save_reminder", boom)
    answers("y")
    bot = jarvis(fake_llm(REMINDER, DONE), registry)
    bot.handle("remind me")
    reply = last_reply(bot)
    assert "couldn't confirm" in reply
    assert "is saved" not in reply


def test_a_repeated_write_is_not_run_twice(fake_llm, answers, registry, store):
    answers("y")
    bot = jarvis(fake_llm(REMINDER, REMINDER, DONE), registry)
    bot.handle("remind me")
    assert len(local_store.list_items(path=store)) == 1


def test_stops_after_too_many_steps(fake_llm, registry, capsys):
    search_step = {"action": "tool", "tool": "search", "args": {"query": "x"}}
    bot = jarvis(fake_llm(*([search_step] * (main.MAX_STEPS + 2))), registry)
    bot.handle("keep searching")
    assert "[Stopped]" in capsys.readouterr().out


def test_failed_search_is_not_reported_as_missing_answer(
    fake_llm, monkeypatch, registry, capsys
):
    def broken(query):
        raise FileNotFoundError("no folder")

    monkeypatch.setattr("tools.registry.search_documents", broken)
    bot = jarvis(fake_llm({"action": "not_found"}), registry)
    bot.handle("wifi")
    assert "search failed" in last_reply(bot)
    assert "[Tool failed]" in capsys.readouterr().out


@pytest.mark.parametrize("failure", [LLMError("down"), "not json"])
def test_ai_failure_leaves_memory_clean(fake_llm, registry, failure):
    bot = jarvis(fake_llm(failure), registry)
    bot.handle("hello")
    assert len(bot.memory) == 0


def test_follow_up_searches_with_the_previous_question(fake_llm, monkeypatch, registry):
    queries = []

    def search(query):
        queries.append(query)
        return [SearchResult("a.txt", "text", 1)]

    monkeypatch.setattr("tools.registry.search_documents", search)
    bot = jarvis(fake_llm(CHAT, CHAT), registry)
    bot.handle("paid leave")
    bot.handle("how many?")
    assert queries[-1] == "paid leave how many?"


def test_key_press_interrupts_and_is_remembered(fake_llm, registry, keyboard):
    bot = jarvis(fake_llm(CHAT), registry, FakeTTS(keyboard))
    assert bot.handle("hello") is True
    assert "interrupted" in last_reply(bot)


def test_uninterrupted_reply(fake_llm, registry):
    bot = jarvis(fake_llm(CHAT), registry, FakeTTS())
    assert bot.handle("hello") is False
    assert last_reply(bot) == "A long reply"


def test_loop_speaks_on_enter_types_otherwise_and_quits(
    fake_llm, answers, monkeypatch, registry
):
    heard = iter(["spoken question", None])
    monkeypatch.setattr(main, "listen", lambda: next(heard))
    answers("", "", "typed question", "Q")
    bot = jarvis(fake_llm(CHAT, CHAT), registry)
    bot.run()
    questions = [m.content for m in bot.memory.messages() if m.role == "user"]
    assert questions == ["spoken question", "typed question"]


def test_start_without_a_key(capsys):
    assert main.main() == 1
    assert "GROQ_API_KEY" in capsys.readouterr().out
