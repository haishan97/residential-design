"""Aesthetic scoring, lifestyle layout review, refine loop and style variants."""
from __future__ import annotations

import httpx
import pytest

from residential_design.api import (
    app,
    get_agent,
    get_settings,
    get_store,
)
from residential_design.aesthetics import (
    aesthetic_report,
    lifestyle_findings,
    plan_refine_fixes,
)
from residential_design.models import (
    DraftResponse,
    IntentResult,
    Point2D,
    ProjectContext,
    ProjectPreview,
    ProjectSpec,
)
from residential_design.preview import build_preview
from residential_design.rules import validate_spec
from residential_design.service import build_spec
from residential_design.store import SpecStore
from residential_design.variants import build_variant_candidates


@pytest.fixture()
async def client(monkeypatch, tmp_path):
    monkeypatch.setenv("DESIGN_AGENT_MODE", "mock")
    monkeypatch.setenv("DESIGN_DATABASE_PATH", str(tmp_path / "quality.db"))
    get_settings.cache_clear()
    get_agent.cache_clear()
    get_store.cache_clear()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test", timeout=60
    ) as session:
        yield session
    get_settings.cache_clear()
    get_agent.cache_clear()
    get_store.cache_clear()


def _default_preview() -> ProjectPreview:
    return build_preview(
        ProjectSpec(source_text="90平新房", project_context=ProjectContext(area_min_m2=90))
    )


def _aabb(asset):
    if asset.rotation_deg % 180 == 90:
        size_x, size_y = asset.depth_mm, asset.width_mm
    else:
        size_x, size_y = asset.width_mm, asset.depth_mm
    return (
        asset.position.x_mm - size_x / 2,
        asset.position.y_mm - size_y / 2,
        asset.position.x_mm + size_x / 2,
        asset.position.y_mm + size_y / 2,
    )


def _axis_gap(first_box, second_box):
    gap_x = max(second_box[0] - first_box[2], first_box[0] - second_box[2])
    gap_y = max(second_box[1] - first_box[3], first_box[1] - second_box[3])
    return max(gap_x, gap_y, 0.0)


def test_aesthetic_report_is_deterministic_and_bounded():
    preview = _default_preview()
    first = aesthetic_report(preview)
    second = aesthetic_report(preview)
    assert first == second
    assert 0.0 <= first.score <= 100.0
    assert [component.key for component in first.components] == [
        "balance", "openness", "circulation", "alignment",
    ]
    assert first.metrics["furniture_count"] >= 5


def test_default_layout_passes_lifestyle_checks():
    preview = _default_preview()
    rule_ids = {finding.rule_id for finding in lifestyle_findings(preview)}
    assert "LAYOUT.SOFA.VIEWING_DISTANCE" not in rule_ids
    assert "LAYOUT.CIRCULATION.WALKWAY" not in rule_ids


def test_bed_headboard_sits_against_a_wall():
    preview = _default_preview()
    bedroom = next(room for room in preview.render.rooms if room.type == "bedroom")
    bed = next(asset for asset in preview.render.assets if asset.category == "bed")
    room_max_y = max(point.y_mm for point in bedroom.boundary)
    room_max_x = max(point.x_mm for point in bedroom.boundary)
    if bed.rotation_deg == 0:
        headboard_gap = room_max_y - (bed.position.y_mm + bed.depth_mm / 2)
    else:
        headboard_gap = room_max_x - (bed.position.x_mm + bed.depth_mm / 2)
    assert 0 <= headboard_gap <= 300


def test_plan_refine_fixes_repairs_squeezed_walkway():
    preview = _default_preview()
    coffee = next(
        asset for asset in preview.render.assets
        if asset.category == "table" and "coffee" in asset.catalog_id
    )
    tv_cabinet = next(asset for asset in preview.render.assets if asset.category == "tv_cabinet")
    sofa = next(asset for asset in preview.render.assets if asset.category == "sofa")
    # Squeeze the walkway below 900 mm by pushing the coffee table at the cabinet.
    coffee.position = Point2D(x_mm=coffee.position.x_mm, y_mm=tv_cabinet.position.y_mm - 650)
    squeezed_gap = _axis_gap(_aabb(coffee), _aabb(tv_cabinet))
    assert squeezed_gap < 900
    fixes = plan_refine_fixes(preview)
    coffee_fix = next(fix for fix in fixes if fix.asset_id == coffee.id)
    coffee.position = Point2D(x_mm=coffee_fix.x_mm, y_mm=coffee_fix.y_mm)
    assert _axis_gap(_aabb(coffee), _aabb(tv_cabinet)) >= 900
    # And the fix must not have pushed the coffee table into the sofa.
    assert _axis_gap(_aabb(coffee), _aabb(sofa)) >= 0


def test_variant_candidates_are_sorted_and_distinct():
    candidates = build_variant_candidates(_default_preview())
    assert len(candidates) == 3
    scores = [candidate.score for candidate in candidates]
    assert scores == sorted(scores, reverse=True)
    assert len({candidate.wall_color_hex for candidate in candidates}) == 3
    assert len({candidate.style_id for candidate in candidates}) == 3
    finishes = {candidate.style_id: candidate.asset_finishes for candidate in candidates}
    sofa_finishes = {
        finishes[style][sofa_id]
        for style in finishes
        for sofa_id, value in finishes[style].items()
        if "sofa" in sofa_id
    }
    assert len(sofa_finishes) == 3


def test_design_variant_store_roundtrip(tmp_path):
    store = SpecStore(tmp_path / "variants.db")
    store.initialize()
    store.save_initial(
        DraftResponse(
            spec=build_spec("尽量合理", IntentResult()),
            questions=[],
            validation=validate_spec(build_spec("尽量合理", IntentResult())),
            provider_source="mock",
            model="mock",
        )
    )
    # Retrieve the project id from the stored initial draft.
    projects = store.list_projects()
    assert projects, "expected one seeded project"
    seeded_id = projects[0].project_id
    payload = {"wall_color_hex": "#F3EBDC", "asset_finishes": {"a": "#E4D7C3"}}
    store.replace_design_variants(seeded_id, [
        {"variant_id": "variant_1_cream", "spec_version": 1, "style_id": "cream",
         "label": "奶油风", "score": 82.5, "payload": payload},
        {"variant_id": "variant_2_modern", "spec_version": 1, "style_id": "modern",
         "label": "现代简约", "score": 78.1, "payload": payload},
    ])
    rows = store.list_design_variants(seeded_id)
    assert [row["variant_id"] for row in rows] == ["variant_1_cream", "variant_2_modern"]
    fetched = store.get_design_variant(seeded_id, "variant_1_cream")
    assert fetched is not None
    assert fetched["payload"]["wall_color_hex"] == "#F3EBDC"
    assert store.get_design_variant(seeded_id, "missing") is None


async def create_project(client: httpx.AsyncClient) -> str:
    response = await client.post(
        "/v1/projects",
        json={"text": "90平方米新房，层高2.8米，封闭厨房，一个卫生间在东侧"},
    )
    assert response.status_code == 201
    return response.json()["spec"]["project_id"]


async def test_quality_variant_refine_endpoints(client):
    project_id = await create_project(client)

    quality = await client.get(f"/v1/projects/{project_id}/quality")
    assert quality.status_code == 200
    body = quality.json()
    assert len(body["aesthetic"]["components"]) == 4
    assert isinstance(body["aesthetic"]["score"], float)

    generated = await client.post(f"/v1/projects/{project_id}/variants")
    assert generated.status_code == 200
    candidates = generated.json()
    assert len(candidates) == 3
    assert candidates == sorted(candidates, key=lambda item: item["score"], reverse=True)

    listed = await client.get(f"/v1/projects/{project_id}/variants")
    assert listed.status_code == 200
    assert [item["variant_id"] for item in listed.json()] == [
        item["variant_id"] for item in candidates
    ]

    target = candidates[0]
    applied = await client.post(
        f"/v1/projects/{project_id}/variants/{target['variant_id']}/apply"
    )
    assert applied.status_code == 200
    preview = (await client.get(f"/v1/projects/{project_id}/preview")).json()
    assert preview["render"]["wall_color_hex"] == target["wall_color_hex"].upper()
    if target["asset_positions"]:
        moved_id, position = next(iter(target["asset_positions"].items()))
        moved = next(
            asset for asset in preview["render"]["assets"] if asset["id"] == moved_id
        )
        assert [moved["position"]["x_mm"], moved["position"]["y_mm"]] == position

    refine = await client.post(
        f"/v1/projects/{project_id}/refine",
        json={"max_iterations": 2, "apply": False},
    )
    assert refine.status_code == 200
    report = refine.json()
    assert report["applied"] is False
    assert isinstance(report["final_score"], float)

    missing = await client.post(f"/v1/projects/{project_id}/variants/variant_none/apply")
    assert missing.status_code == 404
