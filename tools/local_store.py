import json
import os
import threading
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from core.config import BASE_DIR

STORE_PATH = BASE_DIR / "data" / "saved_items.json"

_lock = threading.Lock()


class StoreError(RuntimeError):
    pass


def save_reminder(text: str, due: str | None = None, path: Path = STORE_PATH) -> dict:
    if not text.strip():
        raise ValueError("Reminder text is empty")
    return _save({"type": "reminder", "text": text.strip(), "due": due}, path)


def save_email_draft(
    to: str, subject: str, body: str, path: Path = STORE_PATH
) -> dict:
    """Save a draft locally. Nothing is sent."""
    if not body.strip():
        raise ValueError("Email body is empty")
    draft = {
        "type": "email_draft",
        "to": to.strip(),
        "subject": subject.strip(),
        "body": body.strip(),
    }
    return _save(draft, path)


def list_items(item_type: str | None = None, path: Path = STORE_PATH) -> list[dict]:
    with _lock:
        items = _load(path)
    return [item for item in items if item_type in (None, item["type"])]


def _load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        items = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise StoreError(f"{path} is not valid JSON; fix or move it first") from error
    if not isinstance(items, list):
        raise StoreError(f"{path} should contain a JSON list")
    return items


def _save(fields: dict, path: Path) -> dict:
    item = {
        "id": uuid4().hex[:8],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        **fields,
    }
    with _lock:
        items = _load(path)
        items.append(item)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Replacing a finished temp file avoids a half-written store after a crash.
        temp = path.with_suffix(".tmp")
        temp.write_text(
            json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        os.replace(temp, path)
    return item
