import logging
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from tools.document_search import search_documents
from tools.local_store import (
    STORE_PATH,
    StoreError,
    save_email_draft,
    save_reminder,
)

logger = logging.getLogger(__name__)


class Permission(Enum):
    AUTO = "auto"  # read-only and safe; runs without asking
    CONFIRM = "confirm"  # changes data or sends; shown and approved first


@dataclass(frozen=True)
class Param:
    name: str
    description: str
    required: bool = True


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    message: str = ""
    data: object = None
    unknown: bool = False  # the action may or may not have taken effect


@dataclass(frozen=True)
class Tool:
    name: str
    label: str
    verb: str
    description: str
    permission: Permission
    params: tuple[Param, ...]
    run: Callable[..., ToolResult]
    summarize: Callable[..., dict]

    @property
    def needs_approval(self) -> bool:
        return self.permission is Permission.CONFIRM

    @property
    def approve_question(self) -> str:
        return f"{self.verb.capitalize()} this {self.label}?"

    @property
    def decline_message(self) -> str:
        return f"Okay, I did not {self.verb} the {self.label}."


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    def __iter__(self):
        return iter(self._tools.values())

    def proposable(self) -> tuple[Tool, ...]:
        """Tools that need the user's approval before they run."""
        return tuple(t for t in self if t.permission is Permission.CONFIRM)

    def describe_tools(self) -> str:
        """List every callable tool for the planner, marking those needing approval."""
        lines = []
        for tool in self:
            args = ", ".join(
                p.name if p.required else f"{p.name} (optional)" for p in tool.params
            )
            mark = " [needs your approval]" if tool.needs_approval else ""
            lines.append(f"- {tool.name}{mark}: {tool.description} args: {args}")
        return "\n".join(lines)


def default_registry(store_path: Path | None = None) -> ToolRegistry:
    path = store_path or STORE_PATH

    def run_search(query: str) -> ToolResult:
        try:
            return ToolResult(True, data=search_documents(query))
        except OSError as error:
            return ToolResult(False, message=str(error), data=[])

    def run_reminder(text: str, due: str | None = None) -> ToolResult:
        try:
            save_reminder(text, due, path=path)
            return ToolResult(True, "Done. The reminder is saved.")
        except (StoreError, ValueError) as error:
            # Rejected before writing: nothing was saved.
            return ToolResult(False, str(error))
        except OSError as error:
            # Failed mid-write: the outcome is uncertain.
            logger.debug("Saving reminder failed", exc_info=True)
            return ToolResult(False, str(error), unknown=True)

    def run_email_draft(to: str, body: str, subject: str = "") -> ToolResult:
        try:
            save_email_draft(to, subject, body, path=path)
            return ToolResult(True, "Done. The email draft is saved.")
        except (StoreError, ValueError) as error:
            return ToolResult(False, str(error))
        except OSError as error:
            logger.debug("Saving email draft failed", exc_info=True)
            return ToolResult(False, str(error), unknown=True)

    registry = ToolRegistry()
    registry.register(
        Tool(
            name="search",
            label="document search",
            verb="run",
            description="Search the user's documents.",
            permission=Permission.AUTO,
            params=(Param("query", "What to search for"),),
            run=run_search,
            summarize=lambda query: {"Query": query},
        )
    )
    registry.register(
        Tool(
            name="reminder",
            label="reminder",
            verb="save",
            description="Save a reminder when the user asks to be reminded of something.",
            permission=Permission.CONFIRM,
            params=(
                Param("text", "What to be reminded about"),
                Param("due", "When, as YYYY-MM-DD HH:MM", required=False),
            ),
            run=run_reminder,
            summarize=lambda text, due=None: {"Text": text, "Due": due or "(not set)"},
        )
    )
    registry.register(
        Tool(
            name="email_draft",
            label="email draft",
            verb="save",
            description="Save an email draft locally; nothing is sent.",
            permission=Permission.CONFIRM,
            params=(
                Param("to", "Recipient, exactly as the user gave it"),
                Param("subject", "Subject line", required=False),
                Param("body", "Email body"),
            ),
            run=run_email_draft,
            summarize=lambda to, body, subject="": {
                "To": to or "(not set)",
                "Subject": subject or "(not set)",
                "Body": body,
            },
        )
    )
    return registry
