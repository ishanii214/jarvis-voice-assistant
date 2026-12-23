import pytest

from brain.memory import ConversationMemory


def test_system_prompt_comes_first():
    memory = ConversationMemory("Be brief")
    memory.add_user("Hi")
    memory.add_assistant("Hello")
    assert [m.role for m in memory.messages()] == ["system", "user", "assistant"]


def test_trimming_keeps_newest_and_starts_with_a_question():
    memory = ConversationMemory("Be brief", max_messages=4)
    for i in range(5):
        memory.add_user(f"q{i}")
        memory.add_assistant(f"a{i}")
        assert len(memory) <= 4
        assert memory.messages()[1].role == "user"
    assert [m.content for m in memory.messages()] == [
        "Be brief",
        "q3",
        "a3",
        "q4",
        "a4",
    ]


def test_clear_keeps_system_prompt():
    memory = ConversationMemory("Be brief")
    memory.add_user("Hi")
    memory.clear()
    assert [m.role for m in memory.messages()] == ["system"]


def test_rejects_tiny_limit():
    with pytest.raises(ValueError):
        ConversationMemory(max_messages=1)
