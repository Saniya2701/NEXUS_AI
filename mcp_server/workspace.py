import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from mcp_server.tools.errors import ToolInputError

WORKSPACE_META_KEY = "nexus/workspace"
WORKSPACE_PATTERN = re.compile(r"[0-9a-f]{32}")


def resolve_workspace(data_directory: Path, meta: Mapping[str, Any] | None) -> Path:
    workspace = (meta or {}).get(WORKSPACE_META_KEY)
    if workspace is None:
        return data_directory
    if not isinstance(workspace, str) or not WORKSPACE_PATTERN.fullmatch(workspace):
        raise ToolInputError("Access denied. The workspace identifier is invalid.")
    return data_directory / "users" / workspace
