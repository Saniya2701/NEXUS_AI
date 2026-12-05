import json

from app.agents.prompts import EXECUTION_PROMPT
from app.mcp_client.client import MCPClientError, MCPToolClient
from app.models.schemas import PlanTask, ResearchPlan, ToolDescriptor, ToolExecution, ToolSelection
from app.services.llm_service import LLMError, LLMService
from app.services.workflow_service import WorkflowRun

PRIMARY_ARGUMENTS = {"web_search": "query", "calculator": "expression", "file_reader": "filename"}
LOCKED_ARGUMENT_TOOLS = ("calculator", "file_reader")


class ExecutionAgent:
    name = "Execution Agent"
    role = "Discovers MCP tools, prepares tool calls and executes them."
    responsibilities = [
        "Connect to the MCP server",
        "Discover available tools",
        "Prepare arguments that match each tool schema",
        "Execute calls, handle errors and collect results",
    ]
    system_prompt = EXECUTION_PROMPT

    def __init__(self, llm: LLMService | None, mcp: MCPToolClient, workspace: str | None = None) -> None:
        self._llm = llm
        self._mcp = mcp
        self._workspace = workspace
        self.used_llm = False

    async def execute(self, message: str, plan: ResearchPlan, run: WorkflowRun) -> list[ToolExecution]:
        run.emit("mcp", "MCP Server", "running", "Discovering available tools.")
        try:
            tools = await self._mcp.list_tools()
        except MCPClientError as error:
            run.emit("mcp", "MCP Server", "failed", str(error))
            return [_failed(task.id, task.tool, {}, str(error)) for task in plan.tasks]
        names = ", ".join(tool.name for tool in tools)
        run.emit("mcp", "MCP Server", "completed", f"Discovered {len(tools)} tools: {names}.")
        calls = await self._prepare_calls(message, plan, tools, run)
        return [await self._execute_call(task, arguments, tools, run) for task, arguments in calls]

    async def _prepare_calls(
        self, message: str, plan: ResearchPlan, tools: list[ToolDescriptor], run: WorkflowRun
    ) -> list[tuple[PlanTask, dict]]:
        defaults = {task.id: {PRIMARY_ARGUMENTS[task.tool]: task.tool_input} for task in plan.tasks}
        self.used_llm = False
        if self._llm is not None and any(task.tool not in LOCKED_ARGUMENT_TOOLS for task in plan.tasks):
            try:
                refined = await self._select_with_llm(message, plan, tools)
                defaults.update(refined)
                self.used_llm = bool(refined)
            except LLMError as error:
                run.warn(f"Execution Agent used the research plan inputs directly. {error}")
        return [(task, defaults[task.id]) for task in plan.tasks]

    async def _select_with_llm(self, message: str, plan: ResearchPlan, tools: list[ToolDescriptor]) -> dict[int, dict]:
        prompt = (
            f"User request:\n{message}\n\n"
            f"Research plan:\n{plan.model_dump_json()}\n\n"
            f"Discovered MCP tools:\n{json.dumps([tool.model_dump() for tool in tools])}"
        )
        selection = await self._llm.generate_structured(self.system_prompt, prompt, ToolSelection)
        tasks = {task.id: task for task in plan.tasks}
        schemas = {tool.name: tool.input_schema for tool in tools}
        accepted: dict[int, dict] = {}
        for call in selection.calls:
            task = tasks.get(call.task_id)
            if task is None or call.tool_name != task.tool or task.tool in LOCKED_ARGUMENT_TOOLS:
                continue
            arguments = _parse_arguments(call.arguments_json, schemas.get(call.tool_name, {}))
            if arguments is not None:
                accepted[task.id] = arguments
        return accepted

    async def _execute_call(
        self, task: PlanTask, arguments: dict, tools: list[ToolDescriptor], run: WorkflowRun
    ) -> ToolExecution:
        descriptor = next((tool for tool in tools if tool.name == task.tool), None)
        actor = f"tool:{task.tool}"
        title = descriptor.title if descriptor else task.tool
        if descriptor is None:
            return self._record_failure(run, task, arguments, actor, title, "The MCP server does not offer this tool.")
        if task.tool == "file_reader" and not arguments.get("filename"):
            reason = "No matching uploaded document was found. Upload a PDF, TXT or MD file first."
            return self._record_failure(run, task, arguments, actor, title, reason)
        run.emit(actor, title, "running", f"{task.description}.")
        try:
            succeeded, data, error, duration = await self._mcp.call_tool(task.tool, arguments, self._workspace)
        except MCPClientError as failure:
            succeeded, data, error, duration = False, None, str(failure), 0
        if not succeeded:
            return self._record_failure(run, task, arguments, actor, title, error or "The tool failed.", duration)
        run.emit(actor, title, "completed", _summarize(task.tool, data or {}))
        execution = ToolExecution(
            task_id=task.id, tool=task.tool, arguments=arguments, status="success", result=data, duration_ms=duration
        )
        run.tools.append(execution)
        return execution

    def _record_failure(
        self, run: WorkflowRun, task: PlanTask, arguments: dict, actor: str, title: str, reason: str, duration: int = 0
    ) -> ToolExecution:
        run.emit(actor, title, "failed", reason)
        run.warn(f"{title}: {reason}")
        execution = _failed(task.id, task.tool, arguments, reason, duration)
        run.tools.append(execution)
        return execution


def _failed(task_id: int, tool: str, arguments: dict, reason: str, duration: int = 0) -> ToolExecution:
    return ToolExecution(task_id=task_id, tool=tool, arguments=arguments, status="error", error=reason, duration_ms=duration)


def _parse_arguments(arguments_json: str, schema: dict) -> dict | None:
    try:
        arguments = json.loads(arguments_json)
    except json.JSONDecodeError:
        return None
    if not isinstance(arguments, dict):
        return None
    properties = schema.get("properties", {})
    if any(key not in properties for key in arguments):
        return None
    if any(not arguments.get(key) for key in schema.get("required", [])):
        return None
    return arguments


def _summarize(tool: str, data: dict) -> str:
    if tool == "calculator":
        return f"Result: {data.get('result')}."
    if tool == "web_search":
        return f"Received {data.get('result_count', 0)} search results."
    return f"Extracted {data.get('total_characters', 0)} characters from {data.get('filename')}."
