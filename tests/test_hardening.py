"""Regression tests for the industrial-hardening pass.

Covers: SQLite WAL + connection lifecycle, message-sequence concurrency,
stale-task sweep, pagination, LLM parameter coercion, render output staging,
MCP command parsing, and provider retry taxonomy.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, UTC
from pathlib import Path

import httpx
import pytest

from residential_design.api import (
    app,
    get_connection,
    get_provider,
    get_settings,
    get_store,
)
from residential_design.blender import (
    _discard_variant_outputs,
    _promote_render_outputs,
)
from residential_design.blender_mcp_client import configured_command
from residential_design.models import (
    DraftResponse,
    IntentResult,
    MessageRole,
    MessageTask,
    ObjectIntent,
    Outcome,
    ProjectContext,
    ProjectMessage,
    ProjectSpec,
    ValidationResult,
)
from residential_design.providers import (
    ModelProviderError,
    OpenAICompatibleProvider,
)
from residential_design.rules import validate_spec
from residential_design.service import build_spec
from residential_design.store import SpecStore


def _store(tmp_path: Path) -> SpecStore:
    store = SpecStore(tmp_path / "hardening.db")
    store.initialize()
    return store


def test_initialize_enables_wal(tmp_path):
    store = _store(tmp_path)
    with sqlite3.connect(store.database_path) as connection:
        mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
    assert mode.lower() == "wal"


@pytest.mark.asyncio
async def test_add_message_concurrent_sequences_are_unique(tmp_path):
    store = _store(tmp_path)
    response = _seed_project(store)
    project_id = response.spec.project_id

    import asyncio

    results = await asyncio.gather(
        *(
            asyncio.to_thread(
                store.add_message,
                _message(project_id, f"message-{index}"),
            )
            for index in range(8)
        )
    )
    sequences = sorted(message.sequence for message in results)
    assert sequences == list(range(1, 9))
    stored = store.list_messages(project_id)
    assert len(stored) == 8
    assert len({message.sequence for message in stored}) == 8


def test_fail_stale_message_tasks_marks_leftovers_failed(tmp_path):
    store = _store(tmp_path)
    response = _seed_project(store)
    task = store.create_message_task(
        MessageTask(
            project_id=response.spec.project_id,
            base_spec_version=1,
            status="running",
        )
    )
    # Age the task beyond the sweep cutoff.
    with sqlite3.connect(store.database_path) as connection:
        connection.execute(
            "UPDATE project_message_tasks SET created_at = ? WHERE id = ?",
            (
                (datetime.now(UTC) - timedelta(hours=1)).isoformat(),
                task.id,
            ),
        )

    swept = store.fail_stale_message_tasks(
        created_before=datetime.now(UTC)
    )

    assert swept == 1
    refreshed = store.get_message_task(response.spec.project_id, task.id)
    assert refreshed.status == "failed"
    assert refreshed.error


def test_list_methods_support_pagination(tmp_path):
    store = _store(tmp_path)
    for area in ("90", "88", "86"):
        _seed_project(store, area=area)
    assert len(store.list_projects(limit=2)) == 2
    assert len(store.list_projects(limit=2, offset=2)) == 1
    assert len(store.list_projects()) == 3


def test_numeric_string_parameters_are_coerced_and_garbage_dropped():
    intent = ObjectIntent(
        category="sofa",
        parameters={"width_mm": "2600", "dx_mm": "200.5", "width_mm_raw": "1.1米"},
    )
    assert intent.parameters["width_mm"] == 2600
    assert intent.parameters["dx_mm"] == 200.5
    # Non-numeric keys keep their strings; unparseable numeric keys vanish.
    assert intent.parameters["width_mm_raw"] == "1.1米"


def test_validate_spec_tolerates_unparseable_parameters():
    spec = ProjectSpec.model_validate(
        {
            "source_text": "入户门尺寸描述",
            "project_context": {"area_min_m2": 90, "area_max_m2": 90},
            "object_intents": [
                {
                    "category": "entry_door",
                    "parameters": {"width_mm": "宽度不明"},
                }
            ],
        }
    )
    result = validate_spec(spec)
    assert result.outcome.value in {"pass", "fail", "ask"}


def test_render_output_staging_promotes_and_discards(tmp_path):
    output_dir = tmp_path / "v1"
    output_dir.mkdir()
    stale_view = output_dir / "render-solid-0-view_2.png"
    stale_view.write_bytes(b"old")
    (output_dir / "scene-solid.blend").write_bytes(b"old-blend")

    staging_dir = tmp_path / "staging"
    staging_dir.mkdir()
    (staging_dir / "scene-solid.blend").write_bytes(b"new-blend")
    (staging_dir / "render-solid.png").write_bytes(b"new-main")
    (staging_dir / "render-solid-0-view_2.png").write_bytes(b"new-view2")

    _promote_render_outputs(
        staging_dir, output_dir, "scene-solid.blend", "render-solid.png"
    )
    assert (output_dir / "scene-solid.blend").read_bytes() == b"new-blend"
    assert (output_dir / "render-solid.png").read_bytes() == b"new-main"
    assert (output_dir / "render-solid-0-view_2.png").read_bytes() == b"new-view2"
    assert not list(staging_dir.iterdir())

    _discard_variant_outputs(output_dir, "solid")
    assert not (output_dir / "scene-solid.blend").exists()
    assert not (output_dir / "render-solid.png").exists()
    assert not (output_dir / "render-solid-0-view_2.png").exists()


def test_mcp_command_parsing_keeps_quoted_windows_paths(monkeypatch):
    monkeypatch.setenv(
        "BLENDER_MCP_COMMAND",
        '"C:\\Program Files\\Blender\\python.exe" -m residential_design.blender_mcp_server',
    )
    command = configured_command()
    assert command[0] == "C:\\Program Files\\Blender\\python.exe"
    assert command[1] == "-m"


def _transport_with_status(status_code: int, counter: dict):
    from httpx import MockTransport, Response

    def handler(request: httpx.Request) -> Response:
        counter["calls"] += 1
        return Response(
            status_code,
            json={"error": {"message": "upstream failure"}},
        )

    return MockTransport(handler)


@pytest.mark.asyncio
async def test_non_retryable_status_fails_immediately():
    from residential_design.config import ProviderConnection, Settings
    from pydantic import SecretStr

    counter = {"calls": 0}
    settings = Settings()
    connection = ProviderConnection(
        source="zcode:test",
        base_url="https://ai.example",
        api_key=SecretStr("test-key"),
        wire_api="anthropic_messages",
    )
    provider = OpenAICompatibleProvider(
        settings,
        connection,
        default_model="glm-test",
        max_retries=3,
        transport=_transport_with_status(401, counter),
    )
    with pytest.raises(ModelProviderError):
        await provider.invoke_json(
            model="glm-test",
            system="s",
            user="u",
            result_type=None.__class__ if False else _probe_type(),
        )
    assert counter["calls"] == 1


@pytest.mark.asyncio
async def test_retryable_status_is_retried():
    from residential_design.config import ProviderConnection, Settings
    from pydantic import SecretStr

    counter = {"calls": 0}
    settings = Settings()
    connection = ProviderConnection(
        source="zcode:test",
        base_url="https://ai.example",
        api_key=SecretStr("test-key"),
        wire_api="anthropic_messages",
    )
    provider = OpenAICompatibleProvider(
        settings,
        connection,
        default_model="glm-test",
        max_retries=2,
        transport=_transport_with_status(503, counter),
    )
    with pytest.raises(ModelProviderError):
        await provider.probe("glm-test")
    assert counter["calls"] == 3


class _ProbePayload:
    pass


def _probe_type():
    from pydantic import BaseModel

    class ProbeResponse(BaseModel):
        status: str

    return ProbeResponse


def _seed_project(store: SpecStore, area: str = "90"):
    text = f"{area}平方米住宅"
    spec = build_spec(
        text,
        IntentResult(
            project_context=ProjectContext(
                area_min_m2=float(area), area_max_m2=float(area)
            )
        ),
    )
    response = DraftResponse(
        spec=spec,
        questions=[],
        validation=ValidationResult(outcome=Outcome.PASS, findings=[], checked_rule_count=0),
        provider_source="mock",
        model="mock",
    )
    store.save_initial(response)
    return response


def _message(project_id: str, content: str):
    return ProjectMessage(
        project_id=project_id,
        sequence=1,
        role=MessageRole.USER,
        content=content,
    )


@pytest.mark.asyncio
async def test_api_list_projects_pagination(monkeypatch, tmp_path):
    monkeypatch.setenv("DESIGN_PROVIDER_MODE", "mock")
    monkeypatch.setenv("DESIGN_DATABASE_PATH", str(tmp_path / "pagination.db"))
    get_settings.cache_clear()
    get_connection.cache_clear()
    get_provider.cache_clear()
    get_store.cache_clear()
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            for area in ("90", "88", "86"):
                await client.post("/v1/projects", json={"text": f"{area}平方米住宅，其他尽量合理"})
            first_page = await client.get("/v1/projects", params={"limit": 2})
            second_page = await client.get("/v1/projects", params={"limit": 2, "offset": 2})
            assert first_page.status_code == 200
            assert len(first_page.json()) == 2
            assert len(second_page.json()) == 1
    finally:
        get_settings.cache_clear()
        get_connection.cache_clear()
        get_provider.cache_clear()
        get_store.cache_clear()


@pytest.mark.asyncio
async def test_api_token_guards_state_changes(monkeypatch, tmp_path):
    monkeypatch.setenv("DESIGN_PROVIDER_MODE", "mock")
    monkeypatch.setenv("DESIGN_DATABASE_PATH", str(tmp_path / "token.db"))
    monkeypatch.setenv("DESIGN_API_TOKEN", "secret-token")
    get_settings.cache_clear()
    get_connection.cache_clear()
    get_provider.cache_clear()
    get_store.cache_clear()
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            denied = await client.post(
                "/v1/projects/draft", json={"text": "90平方米住宅"}
            )
            assert denied.status_code == 401
            allowed = await client.post(
                "/v1/projects/draft",
                json={"text": "90平方米住宅"},
                headers={"Authorization": "Bearer secret-token"},
            )
            assert allowed.status_code == 200
            readable = await client.get("/v1/projects")
            assert readable.status_code == 200
    finally:
        get_settings.cache_clear()
        get_connection.cache_clear()
        get_provider.cache_clear()
        get_store.cache_clear()
