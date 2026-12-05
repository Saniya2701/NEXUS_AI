import os
from pathlib import Path
from typing import Annotated, Any

import anyio
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from mcp_server.tools.calculator import calculate
from mcp_server.tools.errors import ToolInputError
from mcp_server.tools.file_reader import read_document
from mcp_server.tools.web_search import search_web
from mcp_server.workspace import resolve_workspace

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIRECTORY = Path(os.environ.get("NEXUS_DATA_DIR", PROJECT_ROOT / "data"))

server = MCPServer("nexus-tools", log_level="WARNING")


@server.tool(name="web_search", title="Web Search", description="Search the internet and return titles, URLs and descriptions.")
async def web_search(
    query: Annotated[str, Field(description="Search query")],
    max_results: Annotated[int, Field(description="Number of results from 1 to 10")] = 5,
) -> dict[str, Any]:
    try:
        return await anyio.to_thread.run_sync(search_web, query, max_results)
    except ToolInputError as error:
        raise ToolError(str(error)) from error


@server.tool(name="calculator", title="Calculator", description="Safely evaluate arithmetic with + - * / ^, percentages and parentheses.")
def calculator(
    expression: Annotated[str, Field(description="Mathematical expression such as 15% of 25000")],
) -> dict[str, Any]:
    try:
        return calculate(expression)
    except ToolInputError as error:
        raise ToolError(str(error)) from error


@server.tool(name="file_reader", title="File Reader", description="Extract text from a TXT, MD or PDF document in the project data directory.")
async def file_reader(
    filename: Annotated[str, Field(description="Name of a document in the data directory")],
    context: Context,
) -> dict[str, Any]:
    try:
        directory = resolve_workspace(DATA_DIRECTORY, context.request_context.meta)
        return await anyio.to_thread.run_sync(read_document, filename, directory)
    except ToolInputError as error:
        raise ToolError(str(error)) from error


if __name__ == "__main__":
    server.run("stdio")
