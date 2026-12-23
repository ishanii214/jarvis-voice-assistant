import pytest

from tools.document_search import SearchResult
from tools.local_store import list_items
from tools.registry import Permission, default_registry


@pytest.fixture
def store(tmp_path):
    return tmp_path / "items.json"


@pytest.fixture
def registry(store):
    return default_registry(store_path=store)


def test_permission_levels(registry):
    assert registry.get("search").permission is Permission.AUTO
    assert registry.get("reminder").permission is Permission.CONFIRM
    assert not registry.get("search").needs_approval
    assert registry.get("reminder").needs_approval


def test_only_confirm_tools_are_proposable(registry):
    names = {tool.name for tool in registry.proposable()}
    assert names == {"reminder", "email_draft"}


def test_description_lists_every_tool_and_marks_approval(registry):
    described = registry.describe_tools()
    assert "- search:" in described
    assert "- reminder [needs your approval]:" in described
    assert "- email_draft [needs your approval]:" in described
    assert "due (optional)" in described
    # The read-only search tool is not marked as needing approval.
    assert "search [needs" not in described


def test_approval_wording(registry):
    reminder = registry.get("reminder")
    assert reminder.approve_question == "Save this reminder?"
    assert reminder.decline_message == "Okay, I did not save the reminder."


def test_unknown_tool_is_none(registry):
    assert registry.get("missing") is None
    assert "reminder" in registry
    assert "missing" not in registry


def test_reminder_tool_saves(registry, store):
    result = registry.get("reminder").run(text="Call bank", due="2026-12-24 17:00")
    assert result.ok
    assert "saved" in result.message
    assert [i["type"] for i in list_items(path=store)] == ["reminder"]


def test_email_tool_saves_without_a_subject(registry, store):
    result = registry.get("email_draft").run(to="Sam", body="Hello")
    assert result.ok
    saved = list_items(path=store)[0]
    assert saved["to"] == "Sam"
    assert saved["subject"] == ""


def test_tool_failure_is_returned_not_raised(registry, store):
    store.write_text("{broken", encoding="utf-8")
    result = registry.get("reminder").run(text="Call bank")
    assert not result.ok
    assert result.message
    assert store.read_text(encoding="utf-8") == "{broken"


def test_empty_reminder_fails_cleanly(registry):
    result = registry.get("reminder").run(text="   ")
    assert not result.ok
    assert not result.unknown


def test_write_error_mid_save_is_flagged_as_uncertain(registry, monkeypatch):
    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("tools.registry.save_reminder", boom)
    result = registry.get("reminder").run(text="Call bank")
    assert not result.ok
    assert result.unknown


def test_search_tool_returns_results(registry):
    result = registry.get("search").run(query="wifi password")
    assert result.ok
    assert isinstance(result.data, list)
    assert all(isinstance(item, SearchResult) for item in result.data)


def test_search_tool_reports_a_missing_folder(registry, monkeypatch):
    def broken(query):
        raise FileNotFoundError("no folder")

    monkeypatch.setattr("tools.registry.search_documents", broken)
    result = registry.get("search").run(query="wifi")
    assert not result.ok
    assert result.data == []


def test_summarize_shows_proposed_details(registry):
    details = registry.get("email_draft").summarize(
        to="Sam", subject="Hi", body="Hello"
    )
    assert details == {"To": "Sam", "Subject": "Hi", "Body": "Hello"}
