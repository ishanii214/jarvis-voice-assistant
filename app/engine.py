from app.presenter import Presenter
from brain.llm import LLMError, LLMProvider, Message
from brain.memory import ConversationMemory
from brain.planner import Plan, PlanError, make_plan
from tools.document_search import SearchResult
from tools.registry import ToolRegistry

NOT_FOUND = "I couldn't find the answer to that in your documents."
MAX_STEPS = 5


class JarvisEngine:
    """The assistant's brain: understand, plan, run tools, report. No I/O.

    All user interaction goes through a Presenter, so the same engine runs
    behind the terminal, a desktop GUI or a web app.
    """

    def __init__(
        self,
        llm: LLMProvider,
        memory: ConversationMemory,
        tools: ToolRegistry,
    ):
        self.llm = llm
        self.memory = memory
        self.tools = tools
        self.last_question = ""

    def handle(self, text: str, ui: Presenter) -> bool:
        """Complete one request, over several tool steps if needed.

        Returns True if the user interrupted the spoken reply.
        """
        excerpts, search_error = self.search(text)
        if search_error:
            ui.tool_failed("Document search", search_error)

        steps: list[Message] = []
        outcomes: list[str] = []
        proposals: list[str] = []
        handled: set[str] = set()
        reply = "Sorry, I couldn't finish that. Please try again."
        ai_failed = False

        for _ in range(MAX_STEPS):
            ui.status("Thinking...")
            try:
                plan = make_plan(
                    self.llm,
                    [*self.memory.messages(), *steps],
                    text,
                    excerpts,
                    self.tools,
                )
            except (LLMError, PlanError) as error:
                ui.ai_failed(str(error))
                ai_failed = True
                # If actions already happened, let their truthful results speak;
                # only apologise when nothing was accomplished.
                reply = (
                    ""
                    if outcomes
                    else "Sorry, I couldn't get a usable answer from the AI. Please try again."
                )
                break

            if plan.action != "tool":
                reply = self._final_text(plan, search_error)
                break

            note, outcome, found, proposal = self._run_step(plan, handled, ui)
            steps.append(Message("assistant", note))
            if outcome:
                outcomes.append(outcome)
            if proposal:
                proposals.append(proposal)
            for extra in found:
                if all(extra.text != e.text for e in excerpts):
                    excerpts.append(extra)
        else:
            ui.status("Stopped: too many steps.")

        self.last_question = text
        reply = self._compose(reply, outcomes)
        interrupted = ui.reply(reply)

        # Don't record a turn that failed before anything happened.
        if not (ai_failed and not steps):
            tail = " (The user interrupted this.)" if interrupted else ""
            # Keep proposed details in memory so a later turn can correct them.
            remembered = "\n".join([f"{reply}{tail}", *proposals]).strip()
            self.memory.add_user(text)
            self.memory.add_assistant(remembered)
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

    def _run_step(
        self, plan: Plan, handled: set[str], ui: Presenter
    ) -> tuple[str, str | None, list[SearchResult], str]:
        """Run one planned tool.

        Returns a note for the AI, a truthful outcome to report (or None), any
        documents the tool found, and the proposed details to remember.
        """
        tool = self.tools.get(plan.tool)

        if not tool.needs_approval:
            result = tool.run(**plan.args)
            if not result.ok:
                ui.tool_failed(tool.label, result.message)
                return f"[{tool.name}] failed: {result.message}", None, [], ""
            found = result.data if isinstance(result.data, list) else []
            return f"[{tool.name}] found {len(found)} excerpt(s).", None, found, ""

        # Each action is proposed once a turn, so a confused model can't ask the
        # user to approve the same kind of save twice.
        if tool.name in handled:
            return (
                f"[{tool.name}] already handled in this request; do not propose it again.",
                None,
                [],
                "",
            )
        handled.add(tool.name)

        details = tool.summarize(**plan.args)
        summary = "\n".join(f"  {label}: {value}" for label, value in details.items())
        if not ui.confirm(tool.label, details, tool.approve_question):
            return (
                f"[{tool.name}] the user declined it.",
                tool.decline_message,
                [],
                summary,
            )

        result = tool.run(**plan.args)
        if not result.ok:
            ui.tool_failed(tool.label, result.message)
            if result.unknown:
                warn = (
                    f"I couldn't confirm whether the {tool.label} was saved. "
                    "Please check it before trying again."
                )
                return (
                    f"[{tool.name}] outcome unknown: {result.message}",
                    warn,
                    [],
                    summary,
                )
            fail = f"The {tool.label} could not be saved, so nothing changed."
            return f"[{tool.name}] failed: {result.message}", fail, [], summary
        return (
            f"[{tool.name}] done; this action is complete.",
            result.message,
            [],
            summary,
        )

    def _final_text(self, plan: Plan, search_error: str | None) -> str:
        if plan.action == "not_found":
            return (
                "Document search failed, so I can't check that."
                if search_error
                else NOT_FOUND
            )
        reply = plan.text
        if plan.sources:
            reply += f" Source: {', '.join(plan.sources)}."
        return reply

    def _compose(self, reply: str, outcomes: list[str]) -> str:
        """Add the truthful result of each attempted action to the spoken reply."""
        parts = [reply] if reply else []
        for outcome in outcomes:
            if outcome not in reply:
                parts.append(outcome)
        return " ".join(parts).strip()
