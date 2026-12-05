import mimetypes
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import auth, chat, workspace
from app.api.dependencies import SESSION_COOKIE, SIGN_IN_REQUIRED, Services
from app.config import Settings, get_settings
from app.database import Database
from app.mcp_client.client import MCPClientError, MCPToolClient
from app.orchestrator.orchestrator import Orchestrator
from app.services.auth_service import AuthService
from app.services.chat_service import ChatService
from app.services.conversation_service import ConversationService
from app.services.llm_service import LLMService
from app.utils.logger import get_logger

logger = get_logger("api")

SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
SECURITY_HEADERS = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer"}
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)
DOCS_PATHS = ("/docs", "/redoc")
UPLOAD_PATH = "/api/upload"
MAX_JSON_BYTES = 256 * 1024
MULTIPART_OVERHEAD_BYTES = 64 * 1024

mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("font/woff2", ".woff2")


def create_app(settings: Settings | None = None, llm: LLMService | None = None) -> FastAPI:
    settings = settings or get_settings()
    if llm is None and not settings.is_demo and settings.has_api_key:
        llm = LLMService(settings)
    database = Database(settings.database_path)
    accounts = AuthService(database, settings)
    conversations = ConversationService(database)
    mcp = MCPToolClient(settings.data_directory, settings.tool_timeout_seconds)
    orchestrator = Orchestrator(llm, mcp, settings.max_tool_calls)
    chat_service = ChatService(orchestrator, conversations, accounts)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        logger.info("Starting NEXUS AI in %s mode", "demo" if settings.is_demo else "live")
        try:
            await mcp.start()
        except MCPClientError as error:
            logger.error("MCP server unavailable at startup: %s", error)
        yield
        await chat_service.shutdown()
        await mcp.stop()
        logger.info("MCP server stopped")

    application = FastAPI(
        title="NEXUS AI", description="Multi-Agent Intelligent Assistant", version="2.0.0", lifespan=lifespan,
        docs_url="/docs" if settings.enable_api_docs else None, redoc_url=None,
        openapi_url="/openapi.json" if settings.enable_api_docs else None,
    )
    application.state.services = Services(
        settings=settings, auth=accounts, conversations=conversations, chat=chat_service, mcp=mcp,
        llm_ready=llm is not None or settings.is_demo,
    )
    _add_protection(application, settings)
    for module in (auth, chat, workspace):
        application.include_router(module.router)
    application.mount("/static", StaticFiles(directory=settings.frontend_directory), name="static")

    @application.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(settings.frontend_directory / "index.html", headers={"Cache-Control": "no-cache"})

    return application


def _add_protection(application: FastAPI, settings: Settings) -> None:
    @application.middleware("http")
    async def protect(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method not in SAFE_METHODS and origin and not _is_trusted_origin(origin, request, settings):
            return JSONResponse({"detail": "Request origin is not allowed."}, status_code=403)
        refusal = _refuse_body(request, settings) if request.method not in SAFE_METHODS else None
        if refusal:
            return refusal
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        if request.url.path not in DOCS_PATHS:
            response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        elif request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    application.add_middleware(
        CORSMiddleware,
        allow_origins=[origin for origin in settings.allowed_origins if origin != "*"],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )
    application.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

    @application.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
        problems = [
            {"field": str(item["loc"][-1]), "msg": item["msg"].removeprefix("Value error, ")} for item in error.errors()
        ]
        return JSONResponse({"detail": problems}, status_code=422)

    @application.exception_handler(Exception)
    async def unexpected_error(request: Request, error: Exception) -> JSONResponse:
        logger.error("Unhandled error on %s", request.url.path, exc_info=error)
        return JSONResponse({"detail": "Unexpected server error."}, status_code=500)


def _refuse_body(request: Request, settings: Settings) -> JSONResponse | None:
    if "transfer-encoding" in request.headers:
        return JSONResponse({"detail": "A Content-Length header is required."}, status_code=411)
    limit = MAX_JSON_BYTES
    if request.url.path == UPLOAD_PATH:
        services = request.app.state.services
        if services.auth.user_for_token(request.cookies.get(SESSION_COOKIE)) is None:
            return JSONResponse({"detail": SIGN_IN_REQUIRED}, status_code=401)
        limit = settings.max_upload_mb * 1024 * 1024 + MULTIPART_OVERHEAD_BYTES
    length = request.headers.get("content-length", "0")
    if not length.isdigit() or int(length) > limit:
        return JSONResponse({"detail": "The request body is too large."}, status_code=413)
    return None


def _is_trusted_origin(origin: str, request: Request, settings: Settings) -> bool:
    return urlsplit(origin).netloc == request.headers.get("host") or origin in settings.allowed_origins


app = create_app()
