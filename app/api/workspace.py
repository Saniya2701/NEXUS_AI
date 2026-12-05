from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile

from app.agents.execution_agent import ExecutionAgent
from app.agents.research_agent import ResearchAgent
from app.agents.response_agent import ResponseAgent
from app.api.dependencies import Services, current_user, get_services
from app.mcp_client.client import MCPClientError
from app.models.accounts import User
from app.models.schemas import (
    AgentInfo,
    ChatResponse,
    DocumentInfo,
    HealthResponse,
    Overview,
    ToolDescriptor,
    ToolExecution,
    ToolRunRequest,
)

AGENT_CLASSES = (("research", ResearchAgent), ("execution", ExecutionAgent), ("response", ResponseAgent))
RECENT_ITEMS = 5

router = APIRouter(prefix="/api")


async def read_health(services: Services) -> tuple[HealthResponse, list[ToolDescriptor]]:
    settings = services.settings
    tools: list[ToolDescriptor] = []
    error = None
    try:
        tools = await services.mcp.list_tools()
    except MCPClientError as failure:
        error = str(failure)
    healthy = services.mcp.is_connected and services.llm_ready
    health = HealthResponse(
        status="ok" if healthy else "degraded",
        mode="demo" if settings.is_demo else "live",
        model=None if settings.is_demo else settings.gemini_model,
        api_key_configured=settings.has_api_key,
        mcp_connected=services.mcp.is_connected,
        mcp_error=error,
        tool_count=len(tools),
        max_upload_mb=settings.max_upload_mb,
    )
    return health, tools


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    return (await read_health(get_services(request)))[0]


@router.get("/overview", response_model=Overview)
async def overview(request: Request, user: User = Depends(current_user)) -> Overview:
    services = get_services(request)
    current_health, tools = await read_health(services)
    return Overview(
        **services.conversations.statistics(user.id),
        document_count=len(services.auth.documents_for(user.id).list_documents()),
        agent_count=len(AGENT_CLASSES),
        recent_conversations=services.conversations.recent(user.id, RECENT_ITEMS),
        recent_workflows=services.conversations.workflows(user.id, RECENT_ITEMS),
        health=current_health,
        tools=tools,
    )


@router.post("/upload", response_model=DocumentInfo, status_code=201)
async def upload(request: Request, file: UploadFile = File(...), user: User = Depends(current_user)) -> DocumentInfo:
    return await get_services(request).auth.documents_for(user.id).save(file)


@router.get("/documents", response_model=list[DocumentInfo])
async def list_documents(request: Request, user: User = Depends(current_user)) -> list[DocumentInfo]:
    return get_services(request).auth.documents_for(user.id).list_documents()


@router.delete("/documents/{filename}", status_code=204)
async def delete_document(filename: str, request: Request, user: User = Depends(current_user)) -> None:
    get_services(request).auth.documents_for(user.id).delete(filename)


@router.get("/tools", response_model=list[ToolDescriptor], dependencies=[Depends(current_user)])
async def list_tools(request: Request) -> list[ToolDescriptor]:
    try:
        return await get_services(request).mcp.list_tools()
    except MCPClientError as error:
        raise HTTPException(503, str(error)) from error


@router.post("/tools/{name}/run", response_model=ToolExecution)
async def run_tool(name: str, body: ToolRunRequest, request: Request, user: User = Depends(current_user)) -> ToolExecution:
    mcp = get_services(request).mcp
    try:
        if name not in {tool.name for tool in await mcp.list_tools()}:
            raise HTTPException(404, f"Unknown tool '{name}'.")
        succeeded, data, error, duration = await mcp.call_tool(name, body.arguments, user.id)
    except MCPClientError as failure:
        raise HTTPException(503, str(failure)) from failure
    return ToolExecution(
        task_id=0, tool=name, arguments=body.arguments, status="success" if succeeded else "error",
        result=data, error=error, duration_ms=duration,
    )


@router.get("/agents", response_model=list[AgentInfo], dependencies=[Depends(current_user)])
async def list_agents() -> list[AgentInfo]:
    return [
        AgentInfo(key=key, name=agent.name, role=agent.role, responsibilities=agent.responsibilities, system_prompt=agent.system_prompt)
        for key, agent in AGENT_CLASSES
    ]


@router.get("/history", response_model=list[ChatResponse])
async def get_history(request: Request, user: User = Depends(current_user)) -> list[ChatResponse]:
    return get_services(request).conversations.workflows(user.id)


@router.delete("/history", status_code=204)
async def clear_history(request: Request, user: User = Depends(current_user)) -> None:
    get_services(request).conversations.clear_workflows(user.id)
