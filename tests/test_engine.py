import pytest

from app import engine as engine_module
from app.engine import JarvisEngine
from app.presenter import Presenter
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


class FakePresenter(Presenter):
    """Records what the engine presents and feeds back scripted approvals."""

    def __init__(self, approvals=(), interrupt=False):
        self._approvals = iter(approvals)
        self.interrupt = interrupt
        self.statuses: list[str] = []
        self.replies: list[str] = []
        self.confirmed: list[tuple[str, dict, str]] = []
        self.tool_failures: list[tuple[str, str]] = []
        self.ai_failures: list[str] = []

    def status(self, message):
        self.statuses.append(message)

    def confirm(self, tool_label, details, question):
        self.confirmed.append((tool_label, details, question))
        return next(self._approvals)

    def reply(self, text):
        self.replies.append(text)
        return self.interrupt

    def tool_failed(self, label, message):
        self.tool_failures.append((label, message))

    def ai_failed(self, message):
        self.ai_failures.append(message)


@pytest.fixture
def store(tmp_path):
    return tmp_path / "items.json"


@pytest.fixture
def registry(store):
    return default_registry(store_path=store)


def engine(llm, registry):
    return JarvisEngine(llm, ConversationMemory("Be brief"), registry)


def last_reply(eng):
    return eng.memory.messages()[-1].content


def test_answer_names_its_source(fake_llm, registry):
    reply = {
        "action": "answer",
        "text": "Office-Guest.",
        "sources": ["office_guide.txt"],
    }
    eng = engine(fake_llm(reply), registry)
    eng.handle("wifi password", FakePresenter())
    assert last_reply(eng) == "Office-Guest. Source: office_guide.txt."


def test_missing_answer_is_said_clearly(fake_llm, registry):
    eng = engine(fake_llm({"action": "not_found"}), registry)
    eng.handle("capital of France", FakePresenter())
    assert last_reply(eng) == engine_module.NOT_FOUND


@pytest.mark.parametrize("plan", [REMINDER, EMAIL])
def test_nothing_is_saved_without_approval(fake_llm, registry, store, plan):
    eng = engine(fake_llm(plan, DONE), registry)
    eng.handle("please", FakePresenter(approvals=[False]))
    assert not store.exists()
    assert "did not save" in last_reply(eng)


@pytest.mark.parametrize(
    ("plan", "kind"), [(REMINDER, "reminder"), (EMAIL, "email_draft")]
)
def test_approved_items_are_saved_once(fake_llm, registry, store, plan, kind):
    eng = engine(fake_llm(plan, DONE), registry)
    eng.handle("please", FakePresenter(approvals=[True]))
    assert [i["type"] for i in local_store.list_items(path=store)] == [kind]


def test_details_are_passed_to_the_approval(fake_llm, registry):
    ui = FakePresenter(approvals=[False])
    engine(fake_llm(EMAIL, DONE), registry).handle("email Sam", ui)
    _, details, _ = ui.confirmed[0]
    assert {"Sam", "Hi", "Hello"} <= set(details.values())


def test_proposed_details_are_remembered_for_corrections(fake_llm, registry):
    llm = fake_llm(REMINDER, DONE, {"action": "chat", "text": "Sure."})
    eng = engine(llm, registry)
    eng.handle("remind me", FakePresenter(approvals=[False]))
    eng.handle("make it 6 pm", FakePresenter())
    assert any("17:00" in m.content for m in llm.calls[2])


def test_failed_save_is_reported(fake_llm, registry, store):
    store.write_text("{broken", encoding="utf-8")
    ui = FakePresenter(approvals=[True])
    eng = engine(fake_llm(REMINDER, DONE), registry)
    eng.handle("remind me", ui)
    assert "could not be saved" in last_reply(eng)
    assert ui.tool_failures
    assert store.read_text(encoding="utf-8") == "{broken"


def test_multi_step_runs_tools_then_reports_truthfully(fake_llm, registry, store):
    summary = {
        "action": "answer",
        "text": "Leave is 18 days.",
        "sources": ["leave_policy.txt"],
    }
    eng = engine(fake_llm(REMINDER, EMAIL, summary), registry)
    eng.handle(
        "summarise leave, remind me, and email Priya",
        FakePresenter(approvals=[True, True]),
    )
    assert [i["type"] for i in local_store.list_items(path=store)] == [
        "reminder",
        "email_draft",
    ]
    reply = last_reply(eng)
    assert "Leave is 18 days." in reply
    assert "reminder is saved" in reply
    assert "email draft is saved" in reply


def test_finalize_failure_after_a_save_reports_truthfully(fake_llm, registry, store):
    eng = engine(fake_llm(REMINDER, LLMError("down")), registry)
    eng.handle("remind me", FakePresenter(approvals=[True]))
    assert [i["type"] for i in local_store.list_items(path=store)] == ["reminder"]
    reply = last_reply(eng)
    assert "reminder is saved" in reply
    assert "Sorry" not in reply


def test_uncertain_save_is_reported_not_claimed_done(fake_llm, monkeypatch, registry):
    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("tools.registry.save_reminder", boom)
    eng = engine(fake_llm(REMINDER, DONE), registry)
    eng.handle("remind me", FakePresenter(approvals=[True]))
    reply = last_reply(eng)
    assert "couldn't confirm" in reply
    assert "is saved" not in reply


def test_a_repeated_write_is_not_run_twice(fake_llm, registry, store):
    eng = engine(fake_llm(REMINDER, REMINDER, DONE), registry)
    eng.handle("remind me", FakePresenter(approvals=[True]))
    assert len(local_store.list_items(path=store)) == 1


def test_stops_after_too_many_steps(fake_llm, registry):
    search_step = {"action": "tool", "tool": "search", "args": {"query": "x"}}
    ui = FakePresenter()
    steps = [search_step] * (engine_module.MAX_STEPS + 2)
    engine(fake_llm(*steps), registry).handle("keep searching", ui)
    assert any("too many steps" in s for s in ui.statuses)


def test_failed_search_is_not_reported_as_missing_answer(
    fake_llm, monkeypatch, registry
):
    def broken(query):
        raise FileNotFoundError("no folder")

    monkeypatch.setattr("tools.registry.search_documents", broken)
    ui = FakePresenter()
    eng = engine(fake_llm({"action": "not_found"}), registry)
    eng.handle("wifi", ui)
    assert "search failed" in last_reply(eng)
    assert ui.tool_failures


@pytest.mark.parametrize("failure", [LLMError("down"), "not json"])
def test_ai_failure_leaves_memory_clean(fake_llm, registry, failure):
    eng = engine(fake_llm(failure), registry)
    eng.handle("hello", FakePresenter())
    assert len(eng.memory) == 0


def test_follow_up_searches_with_the_previous_question(fake_llm, monkeypatch, registry):
    queries = []

    def search(query):
        queries.append(query)
        return [SearchResult("a.txt", "text", 1)]

    monkeypatch.setattr("tools.registry.search_documents", search)
    eng = engine(fake_llm(CHAT, CHAT), registry)
    eng.handle("paid leave", FakePresenter())
    eng.handle("how many?", FakePresenter())
    assert queries[-1] == "paid leave how many?"


def test_interrupted_reply_is_remembered(fake_llm, registry):
    eng = engine(fake_llm(CHAT), registry)
    assert eng.handle("hello", FakePresenter(interrupt=True)) is True
    assert "interrupted" in last_reply(eng)


def test_uninterrupted_reply(fake_llm, registry):
    eng = engine(fake_llm(CHAT), registry)
    assert eng.handle("hello", FakePresenter(interrupt=False)) is False
    assert last_reply(eng) == "A long reply"
