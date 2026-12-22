from __future__ import annotations

import json
import logging
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from .models import BlenderRenderResult, ProjectPreview

logger = logging.getLogger(__name__)

DEFAULT_CALL_TIMEOUT_SECONDS = 300.0


def configured_command() -> list[str]:
    command = os.environ.get("BLENDER_MCP_COMMAND")
    if command:
        # posix=False keeps backslashes intact on Windows but retains quote
        # characters inside tokens, so "C:\Program Files\..." stays one token.
        return [token.strip('"') for token in shlex.split(command, posix=False)]
    return [sys.executable, "-m", "residential_design.blender_mcp_server"]


def call_tool(name: str, arguments: dict, *, timeout_seconds: float = DEFAULT_CALL_TIMEOUT_SECONDS) -> dict:
    request_id = 1
    command = configured_command()
    environment = os.environ.copy()
    staging_root = _ascii_runtime_package()
    environment["PYTHONPATH"] = staging_root
    environment["PYTHONUTF8"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8:backslashreplace"
    # Redirect stderr to a file: a PIPE nobody drains would deadlock the
    # server once the OS pipe buffer fills while we block on stdout.
    # TemporaryFile is intentional; it is closed in the finally block.
    stderr_file = tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace")  # noqa: SIM115
    try:
        process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr_file,
            text=True, encoding="utf-8", errors="replace", cwd=tempfile.gettempdir(), env=environment,
        )
    except OSError:
        stderr_file.close()
        shutil.rmtree(staging_root, ignore_errors=True)
        raise
    # Watchdog: kill the server when the deadline passes so a stuck readline
    # cannot hang the worker thread forever.
    watchdog = threading.Timer(timeout_seconds, _kill_process, args=(process,))
    watchdog.daemon = True
    watchdog.start()
    try:
        _send(process, {"jsonrpc": "2.0", "id": request_id, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "residential-design", "version": "0.1.0"}}})
        _read_response(process, request_id, stderr_file)
        _send(process, {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
        request_id += 1
        _send(process, {"jsonrpc": "2.0", "id": request_id, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
        response = _read_response(process, request_id, stderr_file)
        if "error" in response:
            raise RuntimeError(response["error"].get("message", "MCP tool failed"))
        return response["result"].get("structuredContent", {})
    finally:
        watchdog.cancel()
        if process.poll() is None:
            _kill_process(process)
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            logger.warning("MCP server process %s did not exit after kill", process.pid)
        process.stdin.close()
        process.stdout.close()
        stderr_file.close()
        shutil.rmtree(staging_root, ignore_errors=True)


def render_via_mcp(
    preview: ProjectPreview,
    output_root: Path,
    blender_executable: Path | None = None,
    *,
    timeout_seconds: float = DEFAULT_CALL_TIMEOUT_SECONDS,
) -> BlenderRenderResult:
    payload = {"preview": preview.model_dump(mode="json"), "output_dir": str(output_root)}
    if blender_executable:
        payload["blender_executable"] = str(blender_executable)
    result = call_tool("render_scene", payload, timeout_seconds=timeout_seconds)
    return BlenderRenderResult.model_validate(result)


def _kill_process(process: subprocess.Popen) -> None:
    try:
        process.kill()
    except OSError:
        pass


def _send(process, payload: dict) -> None:
    process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
    process.stdin.flush()


def _read_response(process, request_id: int, stderr_file) -> dict:
    while True:
        line = process.stdout.readline()
        if not line:
            stderr_file.seek(0)
            detail = stderr_file.read().strip()
            raise RuntimeError(detail[-2000:] or "MCP server closed stdout")
        response = json.loads(line)
        if response.get("id") == request_id:
            return response
        if response.get("id") is None and "error" in response:
            # id=null means the server could not parse a request at all;
            # waiting for our own id would never succeed.
            raise RuntimeError(response["error"].get("message", "MCP protocol error"))


def _ascii_runtime_package() -> str:
    """Stage the package under a per-call unique ASCII path for Windows subprocess encoding."""
    source_package = Path(__file__).resolve().parent
    staging_root = Path(tempfile.mkdtemp(prefix="residential_design_mcp_"))
    target_package = staging_root / "residential_design"
    target_package.mkdir(parents=True, exist_ok=True)
    for source_file in source_package.glob("*.py"):
        shutil.copyfile(source_file, target_package / source_file.name)
    return str(staging_root)
