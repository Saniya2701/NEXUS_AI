import json

from app.agents.prompts import RESEARCH_PROMPT
from app.agents.rule_planner import build_rule_plan, choose_document
from app.models.schemas import ChatTurn, ResearchPlan
from app.services.llm_service import LLMService

HISTORY_TURNS = 6
HISTORY_CHARACTERS = 1500


def format_history(history: list[ChatTurn]) -> str:
    recent = history[-HISTORY_TURNS:]
    return "\n".join(f"{turn.role}: {turn.content[:HISTORY_CHARACTERS]}" for turn in recent) or "none"


class ResearchAgent:
    name = "Research Agent"
    role = "Understands the request and produces a validated execution plan."
    responsibilities = [
        "Identify the intent of the request",
        "Break complex requests into tasks",
        "Decide whether tools are needed",
        "Select suitable tools and their inputs",
    ]
    system_prompt = RESEARCH_PROMPT

    def __init__(self, llm: LLMService | None, max_tasks: int = 5) -> None:
        self._llm = llm
        self._max_tasks = max_tasks

    async def plan(
        self, message: str, history: list[ChatTurn], documents: list[str], selected: str | None = None
    ) -> ResearchPlan:
        if self._llm is None:
            return self._normalize(build_rule_plan(message, documents, selected), message, documents, selected)
        prompt = (
            f"Available documents (newest first): {json.dumps(documents)}\n"
            f"Selected document: {selected or 'none'}\n"
            f"Conversation so far:\n{format_history(history)}\n\n"
            f"User request:\n{message}"
        )
        plan = await self._llm.generate_structured(self.system_prompt, prompt, ResearchPlan)
        return self._normalize(plan, message, documents, selected)

    def _normalize(self, plan: ResearchPlan, message: str, documents: list[str], selected: str | None) -> ResearchPlan:
        tasks = [task for task in plan.tasks if task.tool != "none"][: self._max_tasks]
        for index, task in enumerate(tasks, start=1):
            task.id = index
            if task.tool == "file_reader" and task.tool_input not in documents:
                task.tool_input = "" if task.tool_input else choose_document(message, documents, selected)
        return plan.model_copy(update={"tasks": tasks, "needs_tools": bool(tasks)})
