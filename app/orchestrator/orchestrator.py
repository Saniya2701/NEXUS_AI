import time
from dataclasses import dataclass, field

from app.agents.execution_agent import ExecutionAgent
from app.agents.research_agent import ResearchAgent
from app.agents.response_agent import ResponseAgent, compose_template
from app.mcp_client.client import MCPToolClient
from app.models.schemas import AgentRun, ChatResponse, ChatTurn, ResearchPlan, ToolExecution, WorkflowStatus
from app.services.llm_service import LLMError, LLMService
from app.services.workflow_service import EventListener, WorkflowRun
from app.utils.logger import get_logger

logger = get_logger("orchestrator")


@dataclass
class WorkflowInput:
    message: str
    conversation_id: str = ""
    history: list[ChatTurn] = field(default_factory=list)
    document: str | None = None
    documents: list[str] = field(default_factory=list)
    workspace: str | None = None


class Orchestrator:
    def __init__(self, llm: LLMService | None, mcp: MCPToolClient, max_tool_calls: int = 5) -> None:
        self._llm = llm
        self._mcp = mcp
        self._max_tool_calls = max_tool_calls

    @property
    def mode(self) -> str:
        return "demo" if self._llm is None else "live"

    async def run(self, request: WorkflowInput, listener: EventListener | None = None) -> ChatResponse:
        run = WorkflowRun(listener)
        plan: ResearchPlan | None = None
        run.emit("orchestrator", "Orchestrator", "running", "Request accepted.")
        try:
            plan = await self._research(request, run)
            executions = await self._execute(request, plan, run)
            answer = await self._respond(request, plan, executions, run)
            status = _workflow_status(executions, run)
        except Exception:
            logger.exception("Workflow %s failed", run.id)
            answer = "The workflow stopped because of an unexpected server error. Check the terminal log and retry."
            run.warn("Unexpected server error.")
            status = "failed"
        final_state = "failed" if status == "failed" else "completed"
        run.emit("orchestrator", "Completed" if final_state == "completed" else "Failed", final_state, _closing(status))
        response = ChatResponse(
            id=run.id,
            conversation_id=request.conversation_id,
            created_at=run.created_at,
            message=request.message,
            response=answer,
            mode=self.mode,
            status=status,
            plan=plan,
            agents=run.agents,
            tools=run.tools,
            events=run.events,
            warnings=run.warnings,
            duration_ms=run.elapsed_ms(),
        )
        return response

    async def _research(self, request: WorkflowInput, run: WorkflowRun) -> ResearchPlan:
        started = time.perf_counter()
        agent = ResearchAgent(self._llm, self._max_tool_calls)
        documents = request.documents
        run.emit("research", agent.name, "running", "Analyzing the request.")
        source = "rules" if self._llm is None else "gemini"
        try:
            plan = await agent.plan(request.message, request.history, documents, request.document)
        except LLMError as error:
            run.warn(f"Research Agent fell back to keyword rules. {error}")
            plan = await ResearchAgent(None, self._max_tool_calls).plan(
                request.message, request.history, documents, request.document
            )
            source = "rules"
        tools = ", ".join(task.tool for task in plan.tasks) or "no tools"
        summary = f"Intent: {plan.intent}. Selected: {tools}."
        run.emit("research", agent.name, "completed", summary)
        run.agents.append(AgentRun(name=agent.name, status="completed", summary=summary, reasoning_source=source, duration_ms=_since(started)))
        return plan

    async def _execute(self, request: WorkflowInput, plan: ResearchPlan, run: WorkflowRun) -> list[ToolExecution]:
        started = time.perf_counter()
        agent = ExecutionAgent(self._llm, self._mcp, request.workspace)
        if not plan.needs_tools:
            summary = "No tools required for this request."
            run.emit("execution", agent.name, "skipped", summary)
            run.agents.append(AgentRun(name=agent.name, status="skipped", summary=summary, reasoning_source="rules", duration_ms=0))
            return []
        run.emit("execution", agent.name, "running", f"Preparing {len(plan.tasks)} task(s).")
        executions = await agent.execute(request.message, plan, run)
        if not run.tools:
            run.tools.extend(executions)
            for execution in executions:
                run.warn(f"{execution.tool}: {execution.error}")
        succeeded = sum(execution.status == "success" for execution in executions)
        status = "completed" if succeeded else "failed"
        summary = f"{succeeded} of {len(executions)} tool call(s) succeeded."
        run.emit("execution", agent.name, status, summary)
        source = "gemini" if agent.used_llm else "mcp"
        run.agents.append(AgentRun(name=agent.name, status=status, summary=summary, reasoning_source=source, duration_ms=_since(started)))
        return executions

    async def _respond(
        self, request: WorkflowInput, plan: ResearchPlan, executions: list[ToolExecution], run: WorkflowRun
    ) -> str:
        started = time.perf_counter()
        agent = ResponseAgent(self._llm)
        run.emit("response", agent.name, "running", "Consolidating results.")
        source = "template" if self._llm is None else "gemini"
        status = "completed"
        summary = "Final response generated."
        try:
            answer = await agent.respond(request.message, request.history, plan, executions)
        except LLMError as error:
            run.warn(f"Response Agent could not use Gemini. {error}")
            answer = compose_template(executions, demo=False)
            source, status, summary = "template", "failed", str(error)
        run.emit("response", agent.name, status, summary)
        run.agents.append(AgentRun(name=agent.name, status=status, summary=summary, reasoning_source=source, duration_ms=_since(started)))
        return answer


def _since(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _workflow_status(executions: list[ToolExecution], run: WorkflowRun) -> WorkflowStatus:
    if executions and all(execution.status == "error" for execution in executions):
        return "failed"
    if run.warnings:
        return "partial"
    if not executions and any(agent.status == "failed" for agent in run.agents):
        return "failed"
    return "completed"


def _closing(status: WorkflowStatus) -> str:
    return {
        "completed": "Final response generated.",
        "partial": "Response generated with warnings.",
        "failed": "The request could not be completed successfully.",
    }[status]
