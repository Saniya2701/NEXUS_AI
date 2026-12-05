import json

from app.agents.prompts import RESPONSE_PROMPT
from app.agents.research_agent import format_history
from app.models.schemas import ChatTurn, ResearchPlan, ToolExecution
from app.services.llm_service import LLMService

TOOL_TEXT_LIMIT = 30000
EXCERPT_CHARACTERS = 900


class ResponseAgent:
    name = "Response Agent"
    role = "Consolidates the plan and tool results into the final answer."
    responsibilities = [
        "Read the request, plan and tool results",
        "Write one clear consolidated response",
        "Cite sources returned by tools",
        "State limitations and never invent tool results",
    ]
    system_prompt = RESPONSE_PROMPT

    def __init__(self, llm: LLMService | None) -> None:
        self._llm = llm

    async def respond(
        self, message: str, history: list[ChatTurn], plan: ResearchPlan, executions: list[ToolExecution]
    ) -> str:
        if self._llm is None:
            return compose_template(executions, demo=True)
        results = [execution.model_dump(exclude={"duration_ms"}) for execution in executions]
        prompt = (
            f"Conversation so far:\n{format_history(history)}\n\n"
            f"User request:\n{message}\n\n"
            f"Research plan:\n{plan.model_dump_json()}\n\n"
            f"Tool execution results:\n{_serialize(results)}"
        )
        return await self._llm.generate_text(self.system_prompt, prompt)


def _serialize(results: list[dict]) -> str:
    if not results:
        return "No tools were executed."
    share = TOOL_TEXT_LIMIT // len(results)
    for item in results:
        data = item.get("result")
        if data and isinstance(data.get("text"), str) and len(data["text"]) > share:
            item["result"] = {**data, "text": data["text"][:share], "truncated": True}
    return json.dumps(results, ensure_ascii=False)


def compose_template(executions: list[ToolExecution], demo: bool) -> str:
    heading = (
        "**Demo mode:** no language model was used. This reply is assembled from a fixed template."
        if demo
        else "**Language model unavailable:** the raw tool results are shown below without AI analysis."
    )
    if not executions:
        return f"{heading}\n\n{_no_tool_message(demo)}"
    return "\n\n".join([heading, *(_section(execution) for execution in executions)])


def _no_tool_message(demo: bool) -> str:
    if not demo:
        return "No tools were needed, and a written answer could not be generated. Please retry shortly."
    return (
        "Hello. Open conversation needs a Gemini API key. In demo mode you can try:\n\n"
        "- `Calculate 15% of 25000`\n"
        "- `Search for recent information about AI agents`\n"
        "- `Summarize the document sample_project_brief.md`"
    )


def _section(execution: ToolExecution) -> str:
    title = execution.tool.replace("_", " ").title()
    if execution.status == "error":
        return f"### {title} failed\n{execution.error}"
    data = execution.result or {}
    if execution.tool == "calculator":
        return f"### Calculation\n`{data.get('expression')}` = **{data.get('result')}**"
    if execution.tool == "web_search":
        return _search_section(data)
    return _document_section(data)


def _search_section(data: dict) -> str:
    results = data.get("results", [])
    if not results:
        return f"### Web search\nNo results were found for \"{data.get('query')}\"."
    lines = [f"- [{_flatten(item['title'])}]({item['url']})\n  {_flatten(item['description'])[:240]}" for item in results]
    return f"### Web search: {data.get('query')}\n" + "\n".join(lines)


def _document_section(data: dict) -> str:
    text = data.get("text", "")
    excerpt = text[:EXCERPT_CHARACTERS].strip()
    suffix = "..." if len(text) > EXCERPT_CHARACTERS else ""
    quoted = "\n".join(f"> {line}" for line in f"{excerpt}{suffix}".splitlines() if line.strip())
    return (
        f"### Document: {data.get('filename')}\n"
        f"Extracted {data.get('total_characters')} characters. This is an excerpt, not a summary.\n\n{quoted}"
    )


def _flatten(text: str) -> str:
    return " ".join(text.replace("[", "(").replace("]", ")").split())
