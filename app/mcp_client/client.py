import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from mcp import Client, StdioServerParameters

from app.config import PROJECT_ROOT
from app.models.schemas import ToolDescriptor
from app.utils.logger import get_logger
from mcp_server.workspace import WORKSPACE_META_KEY

logger = get_logger("mcp_client")

CONNECT_TIMEOUT_SECONDS = 30
SERVER_HIDDEN_VARIABLES = ("GEMINI_API_KEY", "GOOGLE_API_KEY")


class MCPClientError(RuntimeError):
    pass


class MCPToolClient:
    def __init__(self, data_directory: Path, tool_timeout_seconds: float = 40.0) -> None:
        self._parameters = StdioServerParameters(
            command=sys.executable,
            args=["-m", "mcp_server.server"],
            cwd=PROJECT_ROOT,
            env=_server_environment(data_directory),
        )
        self._tool_timeout = tool_timeout_seconds
        self._client: Client | None = None
        self._session_task: asyncio.Task | None = None
        self._ready = asyncio.Event()
        self._shutdown = asyncio.Event()
        self._lock = asyncio.Lock()
        self.last_error: str | None = None

    @property
    def is_connected(self) -> bool:
        return self._client is not None

    async def start(self) -> None:
        async with self._lock:
            if self.is_connected:
                return
            await self._close_session()
            self._ready = asyncio.Event()
            self._shutdown = asyncio.Event()
            self.last_error = None
            self._session_task = asyncio.create_task(self._run_session())
            try:
                await asyncio.wait_for(self._ready.wait(), CONNECT_TIMEOUT_SECONDS)
            except asyncio.TimeoutError:
                await self._close_session()
                self.last_error = "Timed out while starting the MCP server."
            if not self.is_connected:
                raise MCPClientError(self.last_error or "The MCP server did not start.")

    async def stop(self) -> None:
        async with self._lock:
            await self._close_session()

    async def _close_session(self) -> None:
        if self._session_task is None:
            return
        self._shutdown.set()
        try:
            await asyncio.wait_for(self._session_task, 10)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            logger.warning("MCP session did not close in time and was cancelled")
        self._session_task = None
        self._client = None

    async def _run_session(self) -> None:
        try:
            async with Client(self._parameters, read_timeout_seconds=self._tool_timeout) as client:
                self._client = client
                logger.info("Connected to MCP server")
                self._ready.set()
                await self._shutdown.wait()
        except Exception as error:
            self.last_error = f"MCP connection failed: {type(error).__name__}"
            logger.exception("MCP session ended with an error")
        finally:
            self._client = None
            self._ready.set()

    async def _require_client(self) -> Client:
        if not self.is_connected:
            await self.start()
        if self._client is None:
            raise MCPClientError("The MCP server is not connected.")
        return self._client

    async def list_tools(self) -> list[ToolDescriptor]:
        client = await self._require_client()
        try:
            listing = await client.list_tools(cache_mode="bypass")
        except Exception as error:
            await self._reset_after_failure(error)
            raise MCPClientError("Tool discovery failed.") from error
        return [
            ToolDescriptor(
                name=tool.name,
                title=tool.title or tool.name,
                description=tool.description or "",
                input_schema=tool.input_schema,
            )
            for tool in listing.tools
        ]

    async def call_tool(
        self, name: str, arguments: dict[str, Any], workspace: str | None = None
    ) -> tuple[bool, dict[str, Any] | None, str | None, int]:
        client = await self._require_client()
        started = time.perf_counter()
        meta = {WORKSPACE_META_KEY: workspace} if workspace else None
        try:
            outcome = await client.call_tool(name, arguments, meta=meta)
        except Exception as error:
            await self._reset_after_failure(error)
            return False, None, f"The MCP call to '{name}' failed or timed out.", _elapsed(started)
        text = "\n".join(block.text for block in outcome.content if getattr(block, "type", "") == "text")
        if outcome.is_error:
            return False, None, text.removeprefix(f"Error executing tool {name}: ") or "The tool reported an error.", _elapsed(started)
        data = outcome.structured_content or _parse_json_object(text)
        return True, data, None, _elapsed(started)

    async def _reset_after_failure(self, error: Exception) -> None:
        logger.error("MCP request failed: %s", error)
        self.last_error = f"MCP request failed: {type(error).__name__}"
        await self.stop()


def _server_environment(data_directory: Path) -> dict[str, str]:
    inherited = {key: value for key, value in os.environ.items() if key.upper() not in SERVER_HIDDEN_VARIABLES}
    return {**inherited, "NEXUS_DATA_DIR": str(data_directory.resolve()), "PYTHONIOENCODING": "utf-8"}


def _elapsed(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _parse_json_object(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return {"text": text}
    return value if isinstance(value, dict) else {"value": value}
