from __future__ import annotations

import os
from pathlib import Path
import sys


def blender_mcp_info() -> dict[str, object]:
    """Discover an explicitly configured Blender MCP bridge, if present.

    No hidden process is started and no fake MCP success is returned. A real
    bridge can be supplied through BLENDER_MCP_ENDPOINT or BLENDER_MCP_COMMAND.
    """
    endpoint = os.environ.get("BLENDER_MCP_ENDPOINT")
    command = os.environ.get("BLENDER_MCP_COMMAND") or f'"{sys.executable}" -m residential_design.blender_mcp_server'
    return {
        "configured": bool(endpoint or command),
        "endpoint": endpoint,
        "command": command,
        "transport": "http" if endpoint else "stdio",
        "built_in": not bool(endpoint or os.environ.get("BLENDER_MCP_COMMAND")),
    }
