import queue
import threading
import time

import pytest
from fastapi.testclient import TestClient

import web.server as server
from app.engine import JarvisEngine
from brain.memory import ConversationMemory
from tools import local_store
from tools.registry import default_registry

CHAT = {"action": "chat", "text": "A long reply"}
REMINDER = {
    "action": "tool",
    "tool": "reminder",
    "args": {"text": "Call bank", "due": "2026-12-24 17:00"},
}
DONE = {"action": "chat", "text": "Anything else?"}


@pytest.fixture
def store(tmp_path):
    return tmp_path / "items.json"


@pytest.fixture
def wire(monkeypatch, store):
    """Put a fake-LLM engine behind the websocket, saving into a temp store."""

    def install(llm):
        llm.model = "fake-model"
        llm.close = lambda: None
        engine = JarvisEngine(
            llm, ConversationMemory("Be brief"), default_registry(store_path=store)
        )
        monkeypatch.setattr(server, "build_engine", lambda: (engine, llm))

    return install


def recv_until(ws, kind):
    events = []
    while True:
        event = ws.receive_json()
        events.append(event)
        if event["type"] == kind:
            return events


def test_presenter_emits_an_event_per_call():
    sent = []
    ui = server.WebPresenter(sent.append, queue.Queue())
    ui.status("Thinking...")
    ui.tool_failed("Reminder", "disk full")
    ui.ai_failed("rate limited")
    assert ui.reply("hello") is False
    assert [e["type"] for e in sent] == ["status", "tool_failed", "ai_failed", "reply"]


def test_presenter_confirm_waits_for_the_browser():
    answers = queue.Queue()
    sent = []
    ui = server.WebPresenter(sent.append, answers)

    def approve_after_prompt():
        while not sent:  # answer only once the prompt has been shown
            time.sleep(0.005)
        answers.put(True)

    worker = threading.Thread(target=approve_after_prompt)
    worker.start()
    result = ui.confirm("email draft", {"To": "Sam"}, "Save?")
    worker.join()
    assert result is True
    assert sent[0]["type"] == "approval"
    assert sent[0]["details"] == {"To": "Sam"}


def test_confirm_ignores_a_stale_answer():
    # A leftover approval from before must never auto-approve the next action.
    answers = queue.Queue()
    sent = []
    ui = server.WebPresenter(sent.append, answers)
    answers.put(True)  # stale, e.g. a double-click on an earlier card

    def respond_after_prompt():
        while not sent:  # wait until confirm has drained and asked
            time.sleep(0.005)
        time.sleep(0.02)
        answers.put(False)

    worker = threading.Thread(target=respond_after_prompt)
    worker.start()
    result = ui.confirm("reminder", {}, "Save?")
    worker.join()
    assert result is False


def test_websocket_answers_a_simple_question(fake_llm, wire):
    wire(fake_llm(CHAT))
    with TestClient(server.app).websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "user", "text": "hi"})
        events = recv_until(ws, "reply")
    reply = next(e for e in events if e["type"] == "reply")
    assert reply["text"] == "A long reply"


def test_websocket_saves_only_after_approval(fake_llm, wire, store):
    wire(fake_llm(REMINDER, DONE))
    with TestClient(server.app).websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "user", "text": "remind me"})
        events = recv_until(ws, "approval")
        approval = next(e for e in events if e["type"] == "approval")
        assert approval["label"]
        ws.send_json({"type": "approval", "approved": True})
        recv_until(ws, "done")
    assert [i["type"] for i in local_store.list_items(path=store)] == ["reminder"]


def test_websocket_declined_approval_saves_nothing(fake_llm, wire, store):
    wire(fake_llm(REMINDER, DONE))
    with TestClient(server.app).websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "user", "text": "remind me"})
        recv_until(ws, "approval")
        ws.send_json({"type": "approval", "approved": False})
        recv_until(ws, "done")
    assert not store.exists()
