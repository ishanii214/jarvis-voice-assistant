import msvcrt
import time

from brain.llm import LLMError, LLMProvider, create_llm
from brain.memory import ConversationMemory
from brain.planner import Plan, PlanError, make_plan
from core.config import ConfigError, get_settings
from core.logging_config import setup_logging
from tools.document_search import SearchResult
from tools.registry import ToolRegistry, default_registry
from voice.speech_to_text import listen
from voice.text_to_speech import TTSError, TTSProvider, create_tts

NOT_FOUND = "I couldn't find the answer to that in your documents."
QUIT_WORDS = {"q", "quit", "exit"}


def clear_keys() -> None:
    while msvcrt.kbhit():
        msvcrt.getwch()


class Jarvis:
    def __init__(
        self,
        llm: LLMProvider,
        memory: ConversationMemory,
        tts: TTSProvider | None,
        tools: ToolRegistry,
    ):
        self.llm = llm
        self.memory = memory
        self.tts = tts
        self.tools = tools
        self.last_question = ""

    def run(self) -> None:
        print("\nJarvis is ready.")
        interrupted = False
        while True:
            label = "Correct me" if interrupted else "You"
            clear_keys()
            typed = input(
                f"\n{label} [Enter = speak, or type a message, q = quit]: "
            ).strip()
            if typed.lower() in QUIT_WORDS:
                return
            text = typed or listen()
            if text:
                interrupted = self.handle(text)

    def handle(self, text: str) -> bool:
        """Answer one message. Returns True if the user interrupted the reply."""
        excerpts, search_error = self.search(text)
        if search_error:
            print(f"[Tool failed] Document search: {search_error}")

        print("Thinking...")
        try:
            plan = make_plan(
                self.llm, self.memory.messages(), text, excerpts, self.tools
            )
        except (LLMError, PlanError) as error:
            print(f"[AI failed] {error}")
            return self.say(
                "Sorry, I couldn't get a usable answer from the AI. Please try again."
            )

        self.last_question = text
        details = ""
        if plan.action == "tool":
            reply, details = self.run_tool(plan)
        elif plan.action == "not_found":
            reply = (
                "Document search failed, so I can't check that."
                if search_error
                else NOT_FOUND
            )
        else:
            reply = plan.text
            if plan.sources:
                reply += f" Source: {', '.join(plan.sources)}."
        interrupted = self.say(reply)

        note = " (The user interrupted this.)" if interrupted else ""
        self.memory.add_user(text)
        self.memory.add_assistant(f"{reply}{note}\n{details}".strip())
        return interrupted

    def search(self, text: str) -> tuple[list[SearchResult], str | None]:
        tool = self.tools.get("search")
        first = tool.run(query=text)
        if not first.ok:
            return [], first.message
        results = list(first.data)
        # A follow-up such as "how many?" may only match with its context.
        combined = tool.run(query=f"{self.last_question} {text}")
        if combined.ok:
            for extra in combined.data:
                if all(extra.text != found.text for found in results):
                    results.append(extra)
        return results, None

    def run_tool(self, plan: Plan) -> tuple[str, str]:
        """Run a proposed tool after approval. Returns the reply and the details."""
        tool = self.tools.get(plan.tool)
        details = tool.summarize(**plan.args)
        summary = "\n".join(f"  {label}: {value}" for label, value in details.items())

        if tool.needs_approval:
            print(f"\nProposed {tool.label}:\n{summary}")
            if not self.approve(tool.approve_question):
                return tool.decline_message, summary

        result = tool.run(**plan.args)
        if not result.ok:
            print(f"[Tool failed] {tool.label}: {result.message}")
            return f"The {tool.label} could not be saved, so nothing changed.", summary
        return result.message, summary

    def approve(self, question: str) -> bool:
        clear_keys()
        if self.tts:
            self.tts.speak(f"{question} Please check the details and type y or n.")
        try:
            while True:
                answer = input(f"{question} (y/n): ").strip().lower()
                if answer in ("y", "yes"):
                    return True
                if answer in ("n", "no"):
                    return False
                print("Please type y or n.")
        finally:
            if self.tts:
                self.tts.stop()

    def say(self, text: str) -> bool:
        """Speak text. Returns True if a key press cut it short."""
        print(f"\nJarvis: {text}")
        if not self.tts:
            return False
        print("(press any key to interrupt)")
        clear_keys()
        self.tts.speak(text.replace("_", " "))
        while self.tts.is_speaking:
            if msvcrt.kbhit():
                self.tts.stop()
                clear_keys()
                print("[Stopped]")
                return True
            time.sleep(0.05)
        return False


def main() -> int:
    try:
        settings = get_settings()
        setup_logging(settings)
        llm = create_llm(settings.llm)
        memory = ConversationMemory(
            settings.system_prompt, settings.memory_max_messages
        )
    except (ConfigError, LLMError, ValueError) as error:
        print(f"Jarvis can't start: {error}")
        return 1

    try:
        tts = create_tts(settings.tts)
    except TTSError as error:
        print(f"[Speech unavailable, showing text only] {error}")
        tts = None

    try:
        Jarvis(llm, memory, tts, default_registry()).run()
    except (KeyboardInterrupt, EOFError):
        print()
    finally:
        if tts:
            tts.close()
        llm.close()
    print("Goodbye.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
