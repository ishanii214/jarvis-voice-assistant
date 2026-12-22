from brain.llm import Message


class ConversationMemory:
    def __init__(self, system_prompt: str | None = None, max_messages: int = 20):
        if max_messages < 2:
            raise ValueError("max_messages must be at least 2")
        self.system_prompt = system_prompt
        self.max_messages = max_messages
        self._history: list[Message] = []

    def __len__(self) -> int:
        return len(self._history)

    def add_user(self, content: str) -> None:
        self._add(Message("user", content))

    def add_assistant(self, content: str) -> None:
        self._add(Message("assistant", content))

    def messages(self) -> list[Message]:
        system = [Message("system", self.system_prompt)] if self.system_prompt else []
        return system + self._history

    def clear(self) -> None:
        self._history.clear()

    def _add(self, message: Message) -> None:
        self._history.append(message)
        if len(self._history) > self.max_messages:
            self._history = self._history[-self.max_messages :]
            # Trimming must not leave a reply without the question it answers.
            while self._history and self._history[0].role != "user":
                self._history.pop(0)
