from __future__ import annotations

import asyncio
import logging
import queue
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from app.engine import JarvisEngine
from app.presenter import Presenter
from brain.llm import LLMError, LLMProvider, create_llm
from brain.memory import ConversationMemory
from core.config import ConfigError, get_settings
from core.logging_config import setup_logging
from tools.registry import default_registry

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"

# An approval the engine is waiting on, but the user never answered.
_NO_ANSWER = object()


class WebPresenter(Presenter):
    """Drives the engine over a WebSocket.

    The engine runs on a worker thread and calls these methods; each one pushes
    a JSON event to the browser. ``confirm`` blocks that thread until the browser
    sends the user's decision back through ``answers``.
    """

    def __init__(self, send: Callable[[dict], None], answers: queue.Queue):
        self._send = send
        self._answers = answers

    def status(self, message: str) -> None:
        self._send({"type": "status", "message": message})

    def confirm(self, tool_label: str, details: dict[str, str], question: str) -> bool:
        # Drop any stale answers so a leftover click can never auto-approve this
        # action; only a decision made after this prompt counts.
        while not self._answers.empty():
            try:
                self._answers.get_nowait()
            except queue.Empty:
                break
        self._send(
            {
                "type": "approval",
                "label": tool_label,
                "details": details,
                "question": question,
            }
        )
        answer = self._answers.get()
        return answer is True

    def reply(self, text: str) -> bool:
        self._send({"type": "reply", "text": text})
        return False  # the browser handles interruption on its side

    def tool_failed(self, label: str, message: str) -> None:
        self._send({"type": "tool_failed", "label": label, "message": message})

    def ai_failed(self, message: str) -> None:
        self._send({"type": "ai_failed", "message": message})


def build_engine() -> tuple[JarvisEngine, LLMProvider]:
    settings = get_settings()
    setup_logging(settings)
    llm = create_llm(settings.llm)
    memory = ConversationMemory(settings.system_prompt, settings.memory_max_messages)
    engine = JarvisEngine(llm, memory, default_registry())
    return engine, llm


app = FastAPI(title="Jarvis")


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    loop = asyncio.get_running_loop()
    answers: queue.Queue = queue.Queue()

    def send(event: dict) -> None:
        asyncio.run_coroutine_threadsafe(websocket.send_json(event), loop)

    try:
        engine, llm = build_engine()
    except (ConfigError, LLMError, ValueError) as error:
        await websocket.send_json({"type": "fatal", "message": str(error)})
        await websocket.close()
        return

    settings = get_settings()
    await websocket.send_json(
        {"type": "ready", "provider": settings.llm.provider, "model": llm.model}
    )

    ui = WebPresenter(send, answers)
    busy = False
    try:
        while True:
            message = await websocket.receive_json()
            kind = message.get("type")
            if kind == "approval":
                answers.put(message.get("approved") is True)
            elif kind == "user" and not busy:
                text = (message.get("text") or "").strip()
                if not text:
                    continue
                busy = True

                def run(text: str = text) -> None:
                    nonlocal busy
                    try:
                        engine.handle(text, ui)
                    finally:
                        busy = False
                        send({"type": "done"})

                asyncio.get_running_loop().run_in_executor(None, run)
    except WebSocketDisconnect:
        pass
    finally:
        # Unblock the worker if it is waiting on an approval that will never come.
        answers.put(_NO_ANSWER)
        llm.close()


app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
