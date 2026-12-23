import pytest

from brain.llm import Message
from brain.planner import PlanError, make_plan
from tools.document_search import SearchResult

EXCERPT = SearchResult("office.txt", "The WiFi is Office-Guest.", 1)


def plan(fake_llm, reply, excerpts=(EXCERPT,)):
    return make_plan(fake_llm(reply), [], "question", excerpts)


def test_prompt_has_history_excerpts_and_question(fake_llm):
    llm = fake_llm({"action": "chat", "text": "Hi"})
    make_plan(llm, [Message("user", "earlier")], "wifi?", [EXCERPT])
    first, last = llm.calls[0]
    assert first.content == "earlier"
    assert "[office.txt]" in last.content
    assert "Office-Guest" in last.content
    assert "User: wifi?" in last.content


def test_answer_with_real_source(fake_llm):
    reply = {"action": "answer", "text": "Office-Guest", "sources": ["office.txt"]}
    result = plan(fake_llm, reply)
    assert (result.action, result.sources) == ("answer", ("office.txt",))


@pytest.mark.parametrize("sources", [[], ["made_up.txt"], None, "office.txt"])
def test_answer_without_a_real_source_is_not_found(fake_llm, sources):
    reply = {"action": "answer", "text": "Paris", "sources": sources}
    assert plan(fake_llm, reply).action == "not_found"


def test_json_inside_extra_text(fake_llm):
    assert (
        plan(fake_llm, 'Sure:\n```json\n{"action": "not_found"}\n```').action
        == "not_found"
    )


def test_reminder_without_due_time(fake_llm):
    result = plan(fake_llm, {"action": "reminder", "text": "Call bank", "due": None})
    assert result.due is None


@pytest.mark.parametrize(
    "reply",
    [
        "no json here",
        "{broken}",
        {"action": "delete_everything"},
        {"text": "no action"},
        {"action": "chat"},
        {"action": "reminder", "text": "  "},
        {"action": "email_draft", "to": "Sam", "body": 5},
    ],
)
def test_unusable_replies_are_rejected(fake_llm, reply):
    with pytest.raises(PlanError):
        plan(fake_llm, reply)
