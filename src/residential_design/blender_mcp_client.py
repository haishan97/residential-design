from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import tempfile
import shutil
from pathlib import Path

from .models import BlenderRenderResult, ProjectPreview


def configured_command() -> list[str]:
    command = os.environ.get("BLENDER_MCP_COMMAND")
    if command:
        return shlex.split(command, posix=False)
    return [sys.executable, "-m", "residential_design.blender_mcp_server"]


def call_tool(name: str, arguments: dict) -> dict:
    request_id = 1
    command = configured_command()
    environment = os.environ.copy()
    source_root = _ascii_runtime_package()
    environment["PYTHONPATH"] = source_root
    environment["PYTHONUTF8"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8:backslashreplace"
    process = subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace", cwd=tempfile.gettempdir(), env=environment,
    )
    try:
        _send(process, {"jsonrpc": "2.0", "id": request_id, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "residential-design", "version": "0.1.0"}}})
        _read_response(process, request_id)
        _send(process, {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
        request_id += 1
        _send(process, {"jsonrpc": "2.0", "id": request_id, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
        response = _read_response(process, request_id)
        if "error" in response:
            raise RuntimeError(response["error"].get("message", "MCP tool failed"))
        return response["result"].get("structuredContent", {})
    finally:
        process.kill()
        process.wait(timeout=5)


def render_via_mcp(preview: ProjectPreview, output_root: Path, blender_executable: Path | None = None) -> BlenderRenderResult:
    payload = {"preview": preview.model_dump(mode="json"), "output_dir": str(output_root)}
    if blender_executable:
        payload["blender_executable"] = str(blender_executable)
    result = call_tool("render_scene", payload)
    return BlenderRenderResult.model_validate(result)


def _send(process, payload: dict) -> None:
    process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
    process.stdin.flush()


def _read_response(process, request_id: int) -> dict:
    while True:
        line = process.stdout.readline()
        if not line:
            detail = process.stderr.read().strip()
            raise RuntimeError(detail or "MCP server closed stdout")
        response = json.loads(line)
        if response.get("id") == request_id:
            return response


def _ascii_runtime_package() -> str:
    """Stage the package under an ASCII path for Windows subprocess encoding."""
    source_package = Path(__file__).resolve().parent
    target_package = Path(tempfile.gettempdir()) / "residential_design_mcp" / "residential_design"
    target_package.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source_package, target_package, dirs_exist_ok=True)
    return str(target_package.parent)
