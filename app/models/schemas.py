import json
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

ToolChoice = Literal["web_search", "calculator", "file_reader", "none"]
StepStatus = Literal["running", "completed", "failed", "skipped"]
WorkflowStatus = Literal["completed", "partial", "failed"]
ReasoningSource = Literal["gemini", "rules", "template", "mcp"]


class PlanTask(BaseModel):
    id: int
    description: str
    tool: ToolChoice
    tool_input: str = Field(description="Search query, math expression or document filename")


class ResearchPlan(BaseModel):
    intent: str
    summary: str
    required_information: list[str]
    needs_tools: bool
    tasks: list[PlanTask]


class SelectedCall(BaseModel):
    task_id: int
    tool_name: str
    arguments_json: str = Field(description="JSON object matching the tool input schema")


class ToolSelection(BaseModel):
    calls: list[SelectedCall]


class ToolDescriptor(BaseModel):
    name: str
    title: str
    description: str
    input_schema: dict[str, Any]


class ToolExecution(BaseModel):
    task_id: int
    tool: str
    arguments: dict[str, Any]
    status: Literal["success", "error"]
    result: dict[str, Any] | None = None
    error: str | None = None
    duration_ms: int = 0


class AgentRun(BaseModel):
    name: str
    status: StepStatus
    summary: str
    reasoning_source: ReasoningSource
    duration_ms: int


class WorkflowEvent(BaseModel):
    sequence: int
    actor: str
    title: str
    status: StepStatus
    message: str
    elapsed_ms: int


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=20000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = Field(default=None, max_length=64)
    document: str | None = Field(default=None, max_length=200)

    @field_validator("message")
    @classmethod
    def message_must_have_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message cannot be blank.")
        return value.strip()


class ChatResponse(BaseModel):
    id: str
    conversation_id: str = ""
    created_at: str
    message: str
    response: str
    mode: Literal["live", "demo"]
    status: WorkflowStatus
    plan: ResearchPlan | None
    agents: list[AgentRun]
    tools: list[ToolExecution]
    events: list[WorkflowEvent]
    warnings: list[str]
    duration_ms: int


class DocumentInfo(BaseModel):
    filename: str
    file_type: str
    size_bytes: int
    uploaded_at: str


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    mode: Literal["live", "demo"]
    model: str | None
    api_key_configured: bool
    mcp_connected: bool
    mcp_error: str | None
    tool_count: int
    max_upload_mb: int


class AgentInfo(BaseModel):
    key: str
    name: str
    role: str
    responsibilities: list[str]
    system_prompt: str


class ToolRunRequest(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)

    @field_validator("arguments")
    @classmethod
    def require_encodable_text(cls, value: dict[str, Any]) -> dict[str, Any]:
        try:
            json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (UnicodeEncodeError, ValueError, RecursionError) as error:
            raise ValueError("Tool arguments contain text or numbers that cannot be transmitted.") from error
        return value


class ConversationSummary(BaseModel):
    id: str
    title: str
    created_at: str
    updated_at: str
    message_count: int


class Message(BaseModel):
    id: int
    role: Literal["user", "assistant"]
    content: str
    document: str | None
    created_at: str
    result: ChatResponse | None = None


class Conversation(ConversationSummary):
    messages: list[Message]
    pending: bool = False


class ConversationRename(BaseModel):
    title: str = Field(max_length=80)

    @field_validator("title")
    @classmethod
    def title_must_have_text(cls, value: str) -> str:
        title = " ".join(value.split())
        if not title:
            raise ValueError("Title cannot be blank.")
        return title


class Overview(BaseModel):
    conversation_count: int
    message_count: int
    workflow_count: int
    tool_call_count: int
    successful_tool_calls: int
    document_count: int
    agent_count: int
    recent_conversations: list[ConversationSummary]
    recent_workflows: list[ChatResponse]
    health: HealthResponse
    tools: list[ToolDescriptor]
