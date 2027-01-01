import asyncio
from pathlib import Path

import httpx
import pytest

from residential_design.api import (
    app,
    get_agent,
    get_settings,
    get_store,
)


async def wait_for_task(client: httpx.AsyncClient, project_id: str, task_id: str) -> dict:
    for _ in range(100):
        response = await client.get(
            f"/v1/projects/{project_id}/message-tasks/{task_id}"
        )
        assert response.status_code == 200
        task = response.json()
        if task["status"] in {"complete", "failed"}:
            return task
        await asyncio.sleep(0.01)
    raise AssertionError("message task did not reach a terminal state")


@pytest.mark.asyncio
async def test_mock_draft_endpoint(monkeypatch):
    monkeypatch.setenv("DESIGN_AGENT_MODE", "mock")
    get_settings.cache_clear()
    get_agent.cache_clear()
    get_store.cache_clear()
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            response = await client.post(
                "/v1/projects/draft",
                json={"text": "90 平方米新房，层高 2.8 米，封闭厨房，放冰箱"},
            )
        assert response.status_code == 200
        body = response.json()
        assert body["provider_source"] == "mock"
        assert len(body["questions"]) <= 3
        assert body["spec"]["project_context"]["floor_height_mm"] == 2800
        assert body["spec"]["object_intents"][0]["category"] == "refrigerator"
    finally:
        get_settings.cache_clear()
        get_agent.cache_clear()
        get_store.cache_clear()


@pytest.mark.asyncio
async def test_review_endpoint_serves_findings_rooms_and_grids(monkeypatch, tmp_path):
    monkeypatch.setenv("DESIGN_AGENT_MODE", "mock")
    monkeypatch.setenv("DESIGN_DATABASE_PATH", str(tmp_path / "review.db"))
    get_settings.cache_clear()
    get_agent.cache_clear()
    get_store.cache_clear()
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            draft = await client.post(
                "/v1/projects", json={"text": "90 平方米新房，层高 2.8 米，封闭厨房，放冰箱"}
            )
            project_id = draft.json()["spec"]["project_id"]

            review = await client.get(f"/v1/projects/{project_id}/review?grids=lighting,robot")
            assert review.status_code == 200
            body = review.json()
            assert body["project_id"] == project_id and body["spec_version"] >= 1
            assert sum(body["counts"].values()) == len(body["findings"]) >= 1
            for finding in body["findings"]:
                assert finding["fix"] and finding["verify"] and finding["id"]
            assert all(room["walkway_mm"] is not None for room in body["rooms"])
            assert "robot" in body["grids"] and any(key.startswith("lighting:") for key in body["grids"])
            robot = body["grids"]["robot"]
            assert robot["step_mm"] == 100  # decimated for transport
            # Unrequested families stay out of the payload.
            assert not any(key.startswith("airflow:") for key in body["grids"])

            unknown = await client.get("/v1/projects/prj_missing/review")
            assert unknown.status_code == 404
    finally:
        get_settings.cache_clear()
        get_agent.cache_clear()
        get_store.cache_clear()


@pytest.mark.asyncio
async def test_catalog_knowledge_and_render_download_are_project_isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("DESIGN_AGENT_MODE", "mock")
    monkeypatch.setenv("DESIGN_DATABASE_PATH", str(tmp_path / "artifacts.db"))
    get_settings.cache_clear()
    get_agent.cache_clear()
    get_store.cache_clear()
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            catalog = await client.get("/v1/catalog/assets")
            knowledge = await client.get("/v1/knowledge/search", params={"q": "DN50 排水"})
            assert catalog.status_code == 200
            assert catalog.json()["assets"]
            assert knowledge.status_code == 200
            assert knowledge.json()["entries"][0]["id"] == "CN.WATER.DRAIN.DN50.SLOPE"

            first = (await client.post("/v1/projects", json={"text": "90平方米住宅，其他尽量合理"})).json()
            second = (await client.post("/v1/projects", json={"text": "88平方米住宅，其他尽量合理"})).json()
            first_id = first["spec"]["project_id"]
            second_id = second["spec"]["project_id"]
            render_dir = Path(tmp_path) / "blender" / first_id / "v1"
            render_dir.mkdir(parents=True)
            (render_dir / "render.png").write_bytes(b"\x89PNG\r\n\x1a\n")

            listed = await client.get(f"/v1/projects/{first_id}/blender/renders")
            assert listed.status_code == 200
            assert len(listed.json()["images"]) == 1
            assert listed.json()["images"][0]["id"] == "camera_human_1"
            assert listed.json()["images"][0]["label"] == "客厅人眼视角"
            own_download = await client.get(listed.json()["images"][0]["download_url"])
            assert own_download.status_code == 200
            cross_download = await client.get(
                f"/v1/projects/{second_id}/blender/renders/v1/render.png"
            )
            assert cross_download.status_code == 404
    finally:
        get_settings.cache_clear()
        get_agent.cache_clear()
        get_store.cache_clear()


@pytest.mark.asyncio
async def test_project_workflow_reports_evidence_and_render_outputs(monkeypatch, tmp_path):
    monkeypatch.setenv("DESIGN_AGENT_MODE", "mock")
    monkeypatch.setenv("DESIGN_DATABASE_PATH", str(tmp_path / "workflow.db"))
    get_settings.cache_clear()
    get_agent.cache_clear()
    get_store.cache_clear()
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            created = await client.post(
                "/v1/projects", json={"text": "90 平方米住宅，其他尽量合理"}
            )
            assert created.status_code == 201
            project_id = created.json()["spec"]["project_id"]

            workflow = await client.get(f"/v1/projects/{project_id}/workflow")
            assert workflow.status_code == 200
            body = workflow.json()
            assert [stage["id"] for stage in body["stages"]] == [
                "brief", "source", "geometry", "mep", "scene", "render"
            ]
            assert body["overall_status"] == "blocked"
            assert body["stages"][0]["status"] == "blocked"
            assert body["stages"][1]["status"] == "ready"
            assert body["stages"][2]["evidence_count"] > 0
            assert body["stages"][3]["evidence_count"] > 0

            render_dir = tmp_path / "blender" / project_id / "v1"
            render_dir.mkdir(parents=True)
            (render_dir / "render.png").write_bytes(b"png")
            (render_dir / "scene.blend").write_bytes(b"blend")
            completed = (await client.get(f"/v1/projects/{project_id}/workflow")).json()
            render_stage = completed["stages"][-1]
            assert render_stage["status"] == "complete"
            assert render_stage["evidence_count"] == 2
    finally:
        get_settings.cache_clear()
        get_agent.cache_clear()
        get_store.cache_clear()


@pytest.mark.asyncio
async def test_persisted_project_clarification_and_version_conflict(
    monkeypatch, tmp_path
):
    monkeypatch.setenv("DESIGN_AGENT_MODE", "mock")
    monkeypatch.setenv("DESIGN_DATABASE_PATH", str(tmp_path / "api.db"))
    get_settings.cache_clear()
    get_agent.cache_clear()
    get_store.cache_clear()
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            created = await client.post(
                "/v1/projects",
                json={"text": "80 平方米，其他尽量合理"},
            )
            assert created.status_code == 201
            initial = created.json()
            project_id = initial["spec"]["project_id"]
            assert initial["spec"]["spec_version"] == 1
            assert [item["id"] for item in initial["questions"]] == [
                "required.floor_height",
                "required.structure_type",
                "required.bathrooms",
            ]

            answer_body = {
                "base_spec_version": 1,
                "answers": [
                    {
                        "question_id": "required.floor_height",
                        "value": {"value": 2.8, "unit": "m"},
                    },
                    {
                        "question_id": "required.structure_type",
                        "value": "frame",
                    },
                    {
                        "question_id": "required.bathrooms",
                        "value": {"count": 1, "locations": ["东侧"]},
                    },
                ],
            }
            answered = await client.post(
                f"/v1/projects/{project_id}/clarifications", json=answer_body
            )
            assert answered.status_code == 200
            assert answered.json()["spec"]["spec_version"] == 2
            assert answered.json()["spec"]["parent_version"] == 1

            versions = await client.get(f"/v1/projects/{project_id}/versions")
            assert versions.status_code == 200
            assert [item["spec_version"] for item in versions.json()] == [1, 2]

            stale = await client.post(
                f"/v1/projects/{project_id}/clarifications", json=answer_body
            )
            assert stale.status_code == 409
            assert stale.json()["detail"]["code"] == "SPEC_VERSION_CONFLICT"
            assert stale.json()["detail"]["actual"] == 2
    finally:
        get_settings.cache_clear()
        get_agent.cache_clear()
        get_store.cache_clear()


@pytest.mark.asyncio
async def test_message_task_records_real_stages_and_is_project_isolated(
    monkeypatch, tmp_path
):
    monkeypatch.setenv("DESIGN_AGENT_MODE", "mock")
    monkeypatch.setenv("DESIGN_DATABASE_PATH", str(tmp_path / "tasks.db"))
    get_settings.cache_clear()
    get_agent.cache_clear()
    get_store.cache_clear()
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            first = (
                await client.post(
                    "/v1/projects", json={"text": "105 平方米住宅，其他尽量合理"}
                )
            ).json()
            second = (
                await client.post(
                    "/v1/projects", json={"text": "88 平方米住宅，其他尽量合理"}
                )
            ).json()
            project_id = first["spec"]["project_id"]
            other_project_id = second["spec"]["project_id"]
            started = await client.post(
                f"/v1/projects/{project_id}/message-tasks",
                json={
                    "text": "客厅增加一盏台灯，沙发向左移动200毫米",
                    "base_spec_version": 1,
                },
            )
            assert started.status_code == 202
            task_id = started.json()["task"]["id"]
            task = await wait_for_task(client, project_id, task_id)
            assert task["status"] == "complete"
            assert task["result_spec_version"] == 2
            assert task["model"] == "mock-semantic-agent-v1"

            events_response = await client.get(
                f"/v1/projects/{project_id}/message-tasks/{task_id}/events"
            )
            assert events_response.status_code == 200
            events = events_response.json()
            assert [event["sequence"] for event in events] == list(
                range(1, len(events) + 1)
            )
            # The trace is the agent's real behaviour: pre-turn review, plan,
            # one event per operation, coupling check, commit, reply, memory
            # compaction, completion.
            assert [event["stage"] for event in events] == [
                "queued",
                "reviewing",
                "planning",
                "running_ops",
                "running_ops",
                "running_ops",
                "reviewing",
                "coupling_check",
                "committing",
                "replying",
                "compacting_memory",
                "complete",
            ]
            assert all(event["status"] == "complete" for event in events)
            op_events = [
                event for event in events if event["stage"] == "running_ops" and "op" in event["metadata"]
            ]
            assert [event["metadata"]["op"]["kind"] for event in op_events] == ["move_asset", "add_asset"]
            assert all(event["metadata"]["result"]["status"] == "applied" for event in op_events)
            completion = events[-1]["metadata"]
            assert completion["model"] == "mock-semantic-agent-v1"
            assert completion["applied"] == 2 and completion["rejected"] == 0
            assert completion["checked_rule_count"] == 13
            assert completion["hot_turns"] == 1
            assert completion["kernel_calls"] == 1
            assert completion["scene_assets"] > 0
            assert completion["mep_points"] > 0

            cross_project = await client.get(
                f"/v1/projects/{other_project_id}/message-tasks/{task_id}/events"
            )
            assert cross_project.status_code == 404
    finally:
        get_settings.cache_clear()
        get_agent.cache_clear()
        get_store.cache_clear()


@pytest.mark.asyncio
async def test_stale_message_task_fails_without_overwriting_spec(monkeypatch, tmp_path):
    monkeypatch.setenv("DESIGN_AGENT_MODE", "mock")
    monkeypatch.setenv("DESIGN_DATABASE_PATH", str(tmp_path / "stale-task.db"))
    get_settings.cache_clear()
    get_agent.cache_clear()
    get_store.cache_clear()
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            initial = (
                await client.post(
                    "/v1/projects", json={"text": "105 平方米住宅，其他尽量合理"}
                )
            ).json()
            project_id = initial["spec"]["project_id"]
            advanced = await client.post(
                f"/v1/projects/{project_id}/clarifications",
                json={
                    "base_spec_version": 1,
                    "answers": [
                        {
                            "question_id": "required.floor_height",
                            "value": {"value": 2.8, "unit": "m"},
                        }
                    ],
                },
            )
            assert advanced.status_code == 200
            assert advanced.json()["spec"]["spec_version"] == 2

            started = await client.post(
                f"/v1/projects/{project_id}/message-tasks",
                json={"text": "增加冰箱", "base_spec_version": 1},
            )
            assert started.status_code == 202
            task_id = started.json()["task"]["id"]
            task = await wait_for_task(client, project_id, task_id)
            assert task["status"] == "failed"
            assert "v1" in task["error"] and "v2" in task["error"]

            current = await client.get(f"/v1/projects/{project_id}")
            assert current.json()["spec"]["spec_version"] == 2
            events = (
                await client.get(
                    f"/v1/projects/{project_id}/message-tasks/{task_id}/events"
                )
            ).json()
            assert events[-1]["stage"] == "failed"
            assert events[-1]["metadata"] == {
                "error_type": "version_conflict",
                "expected": 1,
                "actual": 2,
            }
    finally:
        get_settings.cache_clear()
        get_agent.cache_clear()
        get_store.cache_clear()


@pytest.mark.asyncio
async def test_project_drawing_upload_and_a3_pdf_export_are_isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("DESIGN_AGENT_MODE", "mock")
    monkeypatch.setenv("DESIGN_DATABASE_PATH", str(tmp_path / "drawings.db"))
    monkeypatch.setenv("DESIGN_ASSET_ROOT", str(tmp_path / "assets"))
    get_settings.cache_clear()
    get_agent.cache_clear()
    get_store.cache_clear()
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            first = (
                await client.post("/v1/projects", json={"text": "105 平方米住宅"})
            ).json()
            second = (
                await client.post("/v1/projects", json={"text": "80 平方米住宅"})
            ).json()
            project_id = first["spec"]["project_id"]
            other_id = second["spec"]["project_id"]
            png = b"\x89PNG\r\n\x1a\n" + b"drawing-image-content"
            uploaded = await client.post(
                f"/v1/projects/{project_id}/files",
                data={"discipline": "floor_plan"},
                files={"file": ("plan.png", png, "image/png")},
            )
            assert uploaded.status_code == 201
            file_record = uploaded.json()
            assert file_record["kind"] == "image"
            assert file_record["size_bytes"] == len(png)

            download = await client.get(file_record["download_url"])
            assert download.status_code == 200
            assert download.content == png
            cross_project = await client.get(
                file_record["download_url"].replace(project_id, other_id)
            )
            assert cross_project.status_code == 404
            duplicate = await client.post(
                f"/v1/projects/{project_id}/files",
                data={"discipline": "construction_plan"},
                files={"file": ("copy.png", png, "image/png")},
            )
            assert duplicate.status_code == 409

            exported = await client.post(
                f"/v1/projects/{project_id}/exports", json={"format": "pdf"}
            )
            assert exported.status_code == 201
            artifact = exported.json()
            assert artifact["sheet"] == "A3 landscape"
            assert artifact["scale"].startswith("1:")
            pdf = await client.get(artifact["download_url"])
            assert pdf.status_code == 200
            assert pdf.content.startswith(b"%PDF-")
            cross_export = await client.get(
                artifact["download_url"].replace(project_id, other_id)
            )
            assert cross_export.status_code == 404
    finally:
        get_settings.cache_clear()
        get_agent.cache_clear()
        get_store.cache_clear()
