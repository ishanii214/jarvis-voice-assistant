from abc import ABC, abstractmethod


class Presenter(ABC):
    """How the engine talks to a user interface.

    The engine never prints, reads input or speaks directly; it calls these
    methods instead, so the same engine drives the terminal, a GUI or a web app.
    """

    @abstractmethod
    def status(self, message: str) -> None:
        """Show a transient status such as 'Thinking...'."""

    @abstractmethod
    def confirm(self, tool_label: str, details: dict[str, str], question: str) -> bool:
        """Show a proposed action's details and return the user's yes/no."""

    @abstractmethod
    def reply(self, text: str) -> bool:
        """Present the assistant's reply. Return True if the user cut it short."""

    @abstractmethod
    def tool_failed(self, label: str, message: str) -> None:
        """Report that a tool failed."""

    @abstractmethod
    def ai_failed(self, message: str) -> None:
        """Report that the AI call failed."""
