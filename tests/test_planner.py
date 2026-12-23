import pytest

from brain.llm import Message
from brain.planner import PlanError, make_plan
from tools.document_search import SearchResult
from tools.registry import default_registry

EXCERPT = SearchResult("office.txt", "The WiFi is Office-Guest.", 1)


@pytest.fixture
def registry():
    return default_registry()


def plan(fake_llm, reply, registry, excerpts=(EXCERPT,)):
    return make_plan(fake_llm(reply), [], "question", excerpts, registry)


def test_prompt_has_history_excerpts_question_and_tools(fake_llm, registry):
    llm = fake_llm({"action": "chat", "text": "Hi"})
    make_plan(llm, [Message("user", "earlier")], "wifi?", [EXCERPT], registry)
    first, last = llm.calls[0]
    assert first.content == "earlier"
    assert "[office.txt]" in last.content
    assert "Office-Guest" in last.content
    assert "User: wifi?" in last.content
    # Every callable tool is described, with approval markers where needed.
    assert "- search:" in last.content
    assert "reminder [needs your approval]" in last.content
    assert "email_draft [needs your approval]" in last.content


def test_answer_with_real_source(fake_llm, registry):
    reply = {"action": "answer", "text": "Office-Guest", "sources": ["office.txt"]}
    result = plan(fake_llm, reply, registry)
    assert (result.action, result.sources) == ("answer", ("office.txt",))


@pytest.mark.parametrize("sources", [[], ["made_up.txt"], None, "office.txt"])
def test_answer_without_a_real_source_is_not_found(fake_llm, registry, sources):
    reply = {"action": "answer", "text": "Paris", "sources": sources}
    assert plan(fake_llm, reply, registry).action == "not_found"


def test_json_inside_extra_text(fake_llm, registry):
    reply = 'Sure:\n```json\n{"action": "not_found"}\n```'
    assert plan(fake_llm, reply, registry).action == "not_found"


def test_tool_call_collects_only_declared_arguments(fake_llm, registry):
    reply = {
        "action": "tool",
        "tool": "reminder",
        "args": {"text": "Call bank", "due": "2026-12-24 17:00", "extra": "ignored"},
    }
    result = plan(fake_llm, reply, registry)
    assert result.action == "tool"
    assert result.tool == "reminder"
    assert result.args == {"text": "Call bank", "due": "2026-12-24 17:00"}


def test_tool_call_omits_blank_optional_arguments(fake_llm, registry):
    reply = {"action": "tool", "tool": "reminder", "args": {"text": "Call bank"}}
    assert plan(fake_llm, reply, registry).args == {"text": "Call bank"}


def test_flat_tool_call_is_accepted(fake_llm, registry):
    # The model often replies {"action": "<tool>", ...args...} without nesting.
    reply = {"action": "reminder", "text": "Call bank", "due": "2026-12-24 17:00"}
    result = plan(fake_llm, reply, registry)
    assert result.action == "tool"
    assert result.tool == "reminder"
    assert result.args == {"text": "Call bank", "due": "2026-12-24 17:00"}


def test_email_draft_tool_call(fake_llm, registry):
    reply = {
        "action": "tool",
        "tool": "email_draft",
        "args": {"to": "Sam", "subject": "Hi", "body": "Hello"},
    }
    result = plan(fake_llm, reply, registry)
    assert result.tool == "email_draft"
    assert result.args == {"to": "Sam", "subject": "Hi", "body": "Hello"}


@pytest.mark.parametrize(
    "reply",
    [
        "no json here",
        "{broken}",
        {"action": "delete_everything"},
        {"text": "no action"},
        {"action": "chat"},
        {"action": "answer", "text": "  ", "sources": ["office.txt"]},
        {"action": "tool", "tool": "search"},
        {"action": "tool", "tool": "unknown"},
        {"action": "tool", "tool": "reminder", "args": {"text": "  "}},
        {"action": "tool", "tool": "reminder", "args": "not a dict"},
        {"action": "tool", "tool": "email_draft", "args": {"to": "Sam", "body": 5}},
    ],
)
def test_unusable_replies_are_rejected(fake_llm, registry, reply):
    with pytest.raises(PlanError):
        plan(fake_llm, reply, registry)
