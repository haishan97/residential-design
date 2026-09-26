"""Minimal stdio MCP server for the native Blender worker.

This deliberately implements the small JSON-RPC surface required by MCP
without adding a runtime dependency. It can be launched by any MCP host with:
`python -m residential_design.blender_mcp_server`.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from .blender import blender_info, render_preview
from .config import Settings
from .models import ProjectPreview


SERVER_INFO = {"name": "residential-design-blender", "version": "0.1.0"}


def _response(identifier, result=None, error=None):
    payload = {"jsonrpc": "2.0", "id": identifier}
    if error is not None:
        payload["error"] = error
    else:
        payload["result"] = result
    return payload


def _tools():
    return [
        {
            "name": "blender_version",
            "description": "Return the detected native Blender executable and version.",
            "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        },
        {
            "name": "render_scene",
            "description": "Render a deterministic residential Scene IR with native Blender.",
            "inputSchema": {
                "type": "object",
                "required": ["preview", "output_dir"],
                "properties": {
                    "preview": {"type": "object", "description": "ProjectPreview JSON object"},
                    "output_dir": {"type": "string"},
                    "blender_executable": {"type": "string"},
                },
                "additionalProperties": False,
            },
        },
    ]


def _text_result(value: object):
    return {"content": [{"type": "text", "text": json.dumps(value, ensure_ascii=True)}], "structuredContent": value}


def _call_tool(name: str, arguments: dict) -> dict:
    if name == "blender_version":
        return _text_result(blender_info(Settings()).model_dump(mode="json"))
    if name != "render_scene":
        raise ValueError(f"Unknown tool: {name}")
    preview = ProjectPreview.model_validate(arguments.get("preview"))
    output_dir = Path(arguments["output_dir"]).expanduser().resolve()
    executable = arguments.get("blender_executable")
    settings = Settings(blender_executable=Path(executable) if executable else None)
    result = asyncio.run(render_preview(preview, settings, output_dir))
    return _text_result(result.model_dump(mode="json"))


def serve() -> None:
    # MCP payloads carry non-ASCII (Chinese labels); without this a zh-CN
    # Windows host decodes UTF-8 requests as cp936 and kills the serve loop.
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    for raw_line in sys.stdin:
        if not raw_line.strip():
            continue
        request = {}
        try:
            request = json.loads(raw_line)
            identifier = request.get("id")
            method = request.get("method")
            if method == "notifications/initialized" or identifier is None:
                continue
            if method == "initialize":
                result = {
                    "protocolVersion": request.get("params", {}).get("protocolVersion", "2024-11-05"),
                    "capabilities": {"tools": {}},
                    "serverInfo": SERVER_INFO,
                }
            elif method == "tools/list":
                result = {"tools": _tools()}
            elif method == "tools/call":
                params = request.get("params", {})
                result = _call_tool(params.get("name", ""), params.get("arguments", {}))
            else:
                raise ValueError(f"Unsupported method: {method}")
            sys.stdout.write(json.dumps(_response(identifier, result=result), ensure_ascii=True) + "\n")
            sys.stdout.flush()
        except Exception as exc:  # MCP clients receive structured JSON-RPC errors.
            sys.stdout.write(json.dumps(_response(request.get("id") if isinstance(request, dict) else None, error={"code": -32000, "message": str(exc)}), ensure_ascii=True) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    serve()
