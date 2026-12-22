"""Offline clipping / clearance audit tests for Residential Design v0.4.0.

These tests never start a browser or Blender: they build the representative
90 / 128 / 160 m² previews through ``build_preview`` and run the pure-geometry
auditor in ``scripts/audit_clipping.py``.  Besides the clean baselines they
inject concrete defects (furniture pushed into a wall, blocking a door,
stacked on each other, bed in front of a window, oversized ceiling panel, TV
over a window, floating AC, side table grazing the wall, curtain assembly
embedded in a wall) and assert the auditor reports them with the right type,
objects, penetration and severity.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest
from shapely.geometry import box as shapely_box

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import audit_clipping as audit  # noqa: E402

AREAS = ((90, 1), (128, 2), (160, 3))
KNOWN_CURTAIN_PENDING = {"curtain_wall", "curtain_opening", "curtain_door_clearance"}
EXPECTED_ROOMS = {
    90: {"客餐厅", "厨房", "天井", "卫生间", "次卧", "主卧"},
    128: {"客餐厅", "厨房", "天井", "公卫", "主卫", "次卧", "主卧"},
    160: {"客餐厅", "厨房", "天井", "公卫", "次卫2", "主卫", "次卧", "主卧"},
}


@pytest.fixture(scope="module")
def fixtures() -> dict[int, dict]:
    return {area: audit.build_fixture(area, baths) for area, baths in AREAS}


@pytest.fixture(scope="module")
def reports(fixtures) -> dict[int, dict]:
    return {area: audit.audit_preview(fixtures[area], title=f"{area}㎡") for area, _ in AREAS}


def _tampered(fixtures, area: int) -> dict:
    return copy.deepcopy(fixtures[area])


def _asset(payload: dict, asset_id: str) -> dict:
    return next(asset for asset in payload["render"]["assets"] if asset["id"] == asset_id)


def _find(
    report: dict, vtype: str, *, objects: tuple[str, ...] | None = None, owner: str | None = None
) -> list[dict]:
    found = []
    for item in report["violations"]:
        if item["type"] != vtype:
            continue
        if owner is not None and item["owner"] != owner:
            continue
        if objects is not None and not all(name in item["objects"] for name in objects):
            continue
        found.append(item)
    return found


# ---------------------------------------------------------------------------
# Clean baselines
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("area", [90, 128, 160])
def test_representative_projects_have_zero_preview_owned_clipping(reports, area):
    report = reports[area]
    summary = report["summary"]
    assert summary["preview_owned_s1_s2"] == 0, [
        v for v in report["violations"] if v["owner"] == "preview"
    ]
    assert not [item for item in report["violations"] if item["owner"] == "preview"]
    # The generated geometry is fully covered: walls, openings, furniture, wall-mounted, decor, fixtures, ceilings.
    objects = summary["objects_checked"]
    assert objects["walls"] >= 19
    assert objects["openings"] >= 6
    assert objects["floor_assets"] >= 9
    assert objects["wall_mounted_assets"] == 2
    assert objects["derived_decor_and_fixtures"] >= 25
    assert objects["ceiling_zones"] >= 5
    assert objects["light_fixtures"] >= 5
    # Per-room roll-up is complete and consistent.
    assert {row["room"] for row in report["rooms"]} >= EXPECTED_ROOMS[area]
    assert sum(row["violations_total"] for row in report["rooms"]) == summary["violations_total"]
    assert (
        sum(row["whitelisted_total"] for row in report["rooms"])
        == summary["design_overlaps_whitelisted"]
    )
    for row in report["rooms"]:
        assert row["violations_total"] == len(row["violations"])
        assert row["whitelisted_total"] == len(row["whitelisted"])
    # Rooms without any finding must be explicitly zero.
    for name in EXPECTED_ROOMS[area]:
        row = next(item for item in report["rooms"] if item["room"] == name)
        if not row["violations"]:
            assert row["by_severity"] == {}
        for item in row["violations"]:
            assert {
                "room",
                "objects",
                "type",
                "severity",
                "penetration_mm",
                "overlap_area_mm2",
                "owner",
                "suggestion",
            } <= set(item)
            assert item["severity"] in {"S1", "S2", "S3"}
            assert item["suggestion"]


def test_baseline_design_overlaps_are_whitelisted_not_flagged(reports):
    for area, report in reports.items():
        summary = report["summary"]
        categories = summary["whitelist_by_category"]
        for required in (
            "rug_under_furniture",
            "plant_on_side_table",
            "tv_wall_bracket_anchor",
            "downlight_trim_recessed",
        ):
            assert categories.get(required, 0) >= 1, (area, required, categories)
        assert categories.get("rug_in_door_approach", 0) >= 1
        # Rugs, plants and other soft layers never appear in a hard-collision violation.
        soft_prefixes = ("rug_", "plant_")
        for item in report["violations"]:
            if item["owner"] != "preview":
                continue
            assert not any(name.startswith(soft_prefixes) for name in item["objects"]), item
        # No preview-owned furniture / decor / ceiling / fixture hard collision at all.
        assert not [
            item
            for item in report["violations"]
            if item["type"]
            in {
                "furniture_wall",
                "furniture_door",
                "furniture_furniture",
                "furniture_blocks_window",
                "furniture_outside_room",
                "decor_wall",
                "decor_door",
                "decor_furniture",
                "decor_wall_mounted",
                "decor_decor",
                "ceiling_wall",
                "ceiling_ceiling",
                "ceiling_outside_room",
                "fixture_ceiling",
                "fixture_wall",
                "fixture_furniture",
                "wall_wall_overlap",
                "opening_overlap",
                "curtain_furniture",
            }
        ]


def test_remaining_findings_are_only_renderer_owned_curtain_items(reports):
    for area, report in reports.items():
        pending = report["pending_external"]
        assert pending == [item for item in report["violations"] if item["owner"] != "preview"]
        for item in pending:
            assert item["owner"] == "workbench.js"
            assert item["type"] in KNOWN_CURTAIN_PENDING
            assert item["severity"] in {"S1", "S2"}
            assert item["room"] in EXPECTED_ROOMS[area]
        assert report["summary"]["true_clipping_s1_s2"] == len(pending)


def test_whitelist_registry_is_external_and_auditable(reports):
    registry = audit.load_whitelist_registry()
    entries = {entry["category"]: entry for entry in registry["entries"]}
    assert registry["schema"] == "clipping-whitelist/v1"
    assert registry["expires_at"]
    for category, entry in entries.items():
        assert entry["owner"].strip(), category
        assert entry["reason"].strip(), category
        assert entry["expires_at"].strip(), category
    for _area, report in reports.items():
        summary = report["summary"]
        assert summary["whitelist_unregistered"] == []
        assert summary["whitelist_registry_version"] == registry["version"]
        assert set(summary["whitelist_by_category"]) <= set(entries)
        for item in report["whitelisted"]:
            assert item["registered"] is True
            assert item["category"] in entries
            assert item["owner"] and item["reason"] and item["expires_at"]
            assert item["type"] == "design_overlap"


def test_audit_accepts_project_preview_model_and_is_deterministic(fixtures):
    from residential_design.preview import build_preview

    model = build_preview(audit.representative_spec(90, 1))
    first = audit.audit_preview(model, title="90㎡")
    second = audit.audit_preview(fixtures[90], title="90㎡")
    assert first == second
    assert audit.audit_preview(model, title="90㎡") == first


# ---------------------------------------------------------------------------
# Injected defects: the auditor must catch each of them
# ---------------------------------------------------------------------------
def test_auditor_detects_furniture_pushed_into_wall(fixtures):
    payload = _tampered(fixtures, 128)
    sofa = _asset(payload, "asset_room_living_sofa")
    sofa["position"]["x_mm"] = 1300  # body now spans x 100..2500, wall_6 face is at x = 120
    report = audit.audit_preview(payload, title="tamper-wall")
    hits = _find(
        report, "furniture_wall", objects=("asset_room_living_sofa", "wall_6"), owner="preview"
    )
    assert hits, report["violations"]
    hit = hits[0]
    assert hit["severity"] == "S1"
    assert hit["penetration_mm"] == pytest.approx(20.0, abs=0.6)
    assert hit["overlap_area_mm2"] >= 15_000
    assert hit["room"] == "客餐厅"
    assert "wall_6" in hit["suggestion"]
    # The side table that follows the sofa is flagged too (it now sits inside the wall).
    decor = _find(
        report, "decor_wall", objects=("decor_side_table_asset_room_living_sofa", "wall_6")
    )
    assert decor and decor[0]["severity"] == "S1"


def test_auditor_detects_furniture_blocking_door(fixtures):
    payload = _tampered(fixtures, 128)
    dining = _asset(payload, "asset_room_living_dining")
    dining["position"].update({"x_mm": 5400, "y_mm": 1700})
    report = audit.audit_preview(payload, title="tamper-door")
    hits = _find(
        report,
        "furniture_door",
        objects=("asset_room_living_dining", "door_kitchen"),
        owner="preview",
    )
    assert hits, report["violations"]
    assert hits[0]["severity"] == "S1"
    assert hits[0]["overlap_area_mm2"] >= 20_000
    assert hits[0]["penetration_mm"] >= 50.0


def test_auditor_detects_dining_chair_envelope_blocking_door(fixtures):
    # v0.4.0 pre-fix position of the 90 m² dining table: the table box itself cleared
    # the kitchen door zone by 40 mm, but the procedural chair on that side intruded 236 mm.
    payload = _tampered(fixtures, 90)
    dining = _asset(payload, "asset_room_living_dining")
    dining["position"].update({"x_mm": 4650, "y_mm": 2475})
    report = audit.audit_preview(payload, title="tamper-chair")
    hits = [
        item
        for item in _find(
            report, "furniture_door", objects=("asset_room_living_dining", "door_kitchen")
        )
        if ":chair" in str(item.get("evidence", {}).get("part", ""))
    ]
    assert hits, report["violations"]
    assert hits[0]["severity"] == "S1"
    assert hits[0]["overlap_area_mm2"] > 90_000
    assert hits[0]["penetration_mm"] == pytest.approx(215.0, abs=2.0)
    # The nominal table body itself is clear of the door zone at that position.
    body_hits = [
        item
        for item in _find(
            report, "furniture_door", objects=("asset_room_living_dining", "door_kitchen")
        )
        if item.get("evidence", {}).get("part") == "asset_room_living_dining"
    ]
    assert not body_hits


def test_auditor_detects_furniture_furniture_overlap(fixtures):
    payload = _tampered(fixtures, 128)
    sofa = _asset(payload, "asset_room_living_sofa")
    coffee = _asset(payload, "asset_room_living_coffee")
    coffee["position"].update({"x_mm": sofa["position"]["x_mm"], "y_mm": sofa["position"]["y_mm"]})
    report = audit.audit_preview(payload, title="tamper-stack")
    hits = _find(
        report,
        "furniture_furniture",
        objects=("asset_room_living_sofa", "asset_room_living_coffee"),
        owner="preview",
    )
    assert hits, report["violations"]
    assert hits[0]["severity"] == "S1"
    assert hits[0]["overlap_area_mm2"] == pytest.approx(1200 * 650, rel=0.02)
    assert hits[0]["penetration_mm"] >= 600.0


def test_auditor_detects_side_table_grazing_wall(fixtures):
    # v0.4.0 pre-fix sofa x = 2040: the rotated side table reached x = 116.4 and sank 3.6 mm into the west wall face.
    payload = _tampered(fixtures, 128)
    _asset(payload, "asset_room_living_sofa")["position"]["x_mm"] = 2040
    report = audit.audit_preview(payload, title="tamper-side-table")
    hits = _find(
        report,
        "decor_wall",
        objects=("decor_side_table_asset_room_living_sofa", "wall_6"),
        owner="preview",
    )
    assert hits, report["violations"]
    assert hits[0]["severity"] == "S2"
    assert hits[0]["penetration_mm"] == pytest.approx(3.6, abs=0.3)
    # The 8° yaw turns the intrusion into a corner graze: 3.6 mm deep, ~48 mm².
    assert 20.0 <= hits[0]["overlap_area_mm2"] <= 120.0
    # The sofa body itself is still clear of the wall at x = 2040 (only the vignette table grazes it).
    assert not _find(report, "furniture_wall", objects=("asset_room_living_sofa", "wall_6"))


def test_auditor_detects_bed_standing_in_front_of_window(fixtures):
    # v0.4.0 pre-fix master bedroom: bed rot 0 at (7500, 10805) covered window_bed (sill 900 < headboard 1050).
    payload = _tampered(fixtures, 128)
    bed = _asset(payload, "asset_room_bed_2_bed")
    bed["rotation_deg"] = 0
    bed["position"].update({"x_mm": 7500, "y_mm": 10805})
    report = audit.audit_preview(payload, title="tamper-bed-window")
    hits = _find(
        report,
        "furniture_blocks_window",
        objects=("asset_room_bed_2_bed", "window_bed"),
        owner="preview",
    )
    assert hits, report["violations"]
    assert hits[0]["severity"] == "S1"
    assert hits[0]["penetration_mm"] == pytest.approx(100.0, abs=1.0)
    assert hits[0]["overlap_area_mm2"] == pytest.approx(1800 * 100, rel=0.02)
    # Curtains of window_bed now intersect the headboard as well.
    curtain_hits = _find(report, "curtain_furniture", objects=("asset_room_bed_2_bed",))
    assert curtain_hits, report["violations"]


def test_auditor_detects_ceiling_panel_crossing_walls_and_overlapping(fixtures):
    payload = _tampered(fixtures, 128)
    zone = payload["render"]["ceiling_zones"][0]
    zone_id = zone["id"]
    zone["width_mm"] = (
        9000  # was clamped to 3540; now runs through the west wall and into the dining soffit
    )
    report = audit.audit_preview(payload, title="tamper-ceiling")
    wall_hits = [
        item
        for item in _find(report, "ceiling_wall", objects=(zone_id,), owner="preview")
        if item["severity"] == "S1"
    ]
    assert wall_hits, report["violations"]
    assert wall_hits[0]["penetration_mm"] >= 100.0
    assert _find(report, "ceiling_ceiling", objects=(zone_id,), owner="preview")


def test_auditor_detects_wall_mounted_tv_covering_a_window(fixtures):
    payload = _tampered(fixtures, 128)
    payload["construction"]["openings"].append(
        {
            "id": "win_test",
            "kind": "window",
            "position": {"x_mm": 2064, "y_mm": 6600},
            "width_mm": 1200,
            "height_mm": 1420,
            "rotation_deg": 0,
            "host_wall_id": "wall_4",
            "sill_height_mm": 900,
            "eligible_for_blender": True,
            "validation_status": "pass",
        }
    )
    report = audit.audit_preview(payload, title="tamper-tv-window")
    hits = _find(
        report,
        "wall_mounted_opening",
        objects=("asset_room_living_tv:body", "win_test"),
        owner="preview",
    )
    assert hits, report["violations"]
    assert hits[0]["severity"] == "S1"
    assert hits[0]["overlap_area_mm2"] >= 30_000
    # The injected opening itself is topologically valid — only the TV conflict is reported.
    assert not _find(report, "opening_outside_wall_extent", objects=("win_test",))
    assert not _find(report, "opening_overlap", objects=("win_test",))


def test_auditor_detects_floating_wall_mounted_ac(fixtures):
    payload = _tampered(fixtures, 128)
    _asset(payload, "asset_room_living_ac")["position"]["y_mm"] = 300
    report = audit.audit_preview(payload, title="tamper-ac")
    hits = _find(
        report,
        "wall_mounted_floating",
        objects=("asset_room_living_ac:backplate",),
        owner="preview",
    )
    assert hits, report["violations"]
    assert hits[0]["severity"] == "S2"
    assert hits[0]["penetration_mm"] == pytest.approx(93.6, abs=1.0)


def test_auditor_detects_fixture_embedded_too_deep_in_ceiling(fixtures):
    payload = _tampered(fixtures, 128)
    payload["render"]["ceiling_zones"][0]["elevation_mm"] = (
        2700  # soffit underside drops to 2580, through the 2655 fixtures
    )
    report = audit.audit_preview(payload, title="tamper-fixture")
    hits = _find(report, "fixture_ceiling", objects=("fixture_zone_1:trim",), owner="preview")
    assert hits, report["violations"]
    assert hits[0]["severity"] == "S1"
    assert hits[0]["penetration_mm"] == pytest.approx(106.0, abs=1.0)


# ---------------------------------------------------------------------------
# Workbench curtain mirror (host-wall normal offset + lateral clipping)
# ---------------------------------------------------------------------------
def test_workbench_mirror_curtains_clear_host_walls_and_adjacent_door(fixtures):
    report = audit.audit_preview(fixtures[128], curtain_rule="workbench", title="mirror")
    for vtype in ("curtain_wall", "curtain_opening", "curtain_door_clearance", "curtain_furniture"):
        assert not _find(report, vtype), report["violations"]
    assert report["summary"]["violations_total"] == 0
    assert report["pending_external"] == []
    # Geometry contract (window_living centre x=4600, door_entry right edge x=3550):
    # the left stack slides inward and the rod/finial shorten so the whole
    # assembly stops 20 mm short of the door.
    ctx = audit.AuditContext(fixtures[128])
    parts = {part.id: part for part in audit._workbench_decor(ctx) if part.kind.startswith("curtain_")}
    assert parts["curtain_panel_window_living_L"].polygon.bounds[0] == pytest.approx(3570.0, abs=0.5)
    assert parts["curtain_finial_window_living_L"].polygon.bounds[0] == pytest.approx(3570.0, abs=0.5)
    assert parts["curtain_rod_window_living"].polygon.bounds[0] == pytest.approx(3596.0, abs=0.5)
    assert parts["curtain_panel_window_living_L"].polygon.bounds[0] >= 3550.0 + 20.0 - 0.5
    # Bedroom window is on the -Z inward side: sheer sits 35 mm further into
    # the room than the rod (wall_22 centreline y=12000, room y<12000).
    rod_bed = parts["curtain_rod_window_bed"]
    sheer_bed = parts["curtain_sheer_window_bed"]
    assert rod_bed.polygon.bounds[3] <= 12000.0 - 192.0 + 14.0 + 0.01
    assert sheer_bed.polygon.bounds[3] <= rod_bed.polygon.bounds[3] - 30.0


def test_auditor_still_detects_regressed_curtain_geometry(fixtures, monkeypatch):
    # Regression probe: if the normal offset falls back to the old fixed 130 mm
    # on a 240 mm wall, the mirror must flag the 42 mm pleat embedding again.
    monkeypatch.setattr(audit, "WB_CURTAIN_INSIDE_EXTRA_MM", 10.0)
    wall_report = audit.audit_preview(fixtures[128], curtain_rule="workbench", title="regression-wall")
    hits = _find(wall_report, "curtain_wall", objects=("curtain_panel_window_living_L", "wall_1"), owner="workbench.js")
    assert hits and hits[0]["penetration_mm"] == pytest.approx(42.0, abs=0.5)
    # If lateral clipping is disabled (old full-width stack), the door overlap returns.
    monkeypatch.setattr(audit, "WB_CURTAIN_INSIDE_EXTRA_MM", 72.0)
    monkeypatch.setattr(audit, "WB_CURTAIN_SIDE_CLEARANCE_MM", -500.0)
    lateral_report = audit.audit_preview(fixtures[128], curtain_rule="workbench", title="regression-lateral")
    door_hits = _find(
        lateral_report,
        "curtain_door_clearance",
        objects=("curtain_panel_window_living_L", "door_entry"),
        owner="workbench.js",
    )
    assert door_hits and door_hits[0]["severity"] == "S2"


def test_clear_curtain_what_if_also_clips_lateral_run(fixtures):
    report = audit.audit_preview(fixtures[128], curtain_rule="clear", title="what-if")
    for vtype in ("curtain_wall", "curtain_opening", "curtain_door_clearance", "curtain_furniture"):
        assert not _find(report, vtype), report["violations"]
    assert report["summary"]["preview_owned_s1_s2"] == 0
    assert report["summary"]["violations_total"] == 0


# ---------------------------------------------------------------------------
# Preview.py geometry contracts behind the zero-clipping result
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("area", [90, 128, 160])
def test_generated_ceiling_zones_fit_inside_room_clear_faces_and_are_disjoint(fixtures, area):
    payload = fixtures[area]
    ctx = audit.AuditContext(payload)
    rooms = {room["name"]: room for room in payload["construction"]["rooms"]}
    polygons = []
    for zone in payload["render"]["ceiling_zones"]:
        cx, cy = audit._xy(zone["center"])
        polygon = audit._wb_local_rect(
            cx,
            cy,
            float(zone.get("rotation_deg") or 0),
            0.0,
            0.0,
            float(zone["width_mm"]),
            float(zone["depth_mm"]),
        )
        polygons.append((zone["id"], polygon))
        room_name = ctx.room_at(cx, cy)
        left, right, bottom, top = ctx.room_clear_faces(rooms[room_name])
        clear = shapely_box(left, bottom, right, top)
        assert polygon.difference(clear).area <= 1.0, (
            area,
            zone["id"],
            polygon.bounds,
            (left, bottom, right, top),
        )
        assert zone["elevation_mm"] == payload["render"]["wall_height_mm"]
        assert zone["elevation_mm"] - zone["drop_mm"] >= 2100
    for index, (first_id, first) in enumerate(polygons):
        for second_id, second in polygons[index + 1 :]:
            assert first.intersection(second).area <= 1.0, (area, first_id, second_id)


@pytest.mark.parametrize("area", [90, 128, 160])
def test_generated_upholstered_and_joinery_pieces_face_into_the_room(fixtures, area):
    payload = fixtures[area]
    ctx = audit.AuditContext(payload)
    checked = 0
    for asset in payload["render"]["assets"]:
        category = asset["category"]
        catalog_id = str(asset.get("catalog_id") or "")
        if not (
            category in {"sofa", "bed", "toilet", "tv"}
            or (category == "ac" and asset["height_mm"] <= 500)
            or catalog_id.startswith("kitchen_base")
            or catalog_id.startswith("bath_vanity")
        ):
            continue
        px, py = audit._xy(asset["position"])
        if category == "toilet":
            # WC: the tank (+Z) sits 17 mm from the wall face and points away from the room centre;
            # the bowl faces the room (in the narrow 3-bath bays it faces the opposite partition — see docs residual risk).
            tank = next(part for part in audit._asset_parts(asset) if part.kind == "wc_tank")
            tank_gap = min(tank.polygon.distance(polygon) for _, polygon in ctx.wall_polys)
            assert 5.0 <= tank_gap <= 25.0, f"{area}㎡ {asset['id']} 水箱离墙 {tank_gap:.1f} mm"
            bx, by = audit._wb_to_world(px, py, float(asset.get("rotation_deg") or 0), 0.0, 1000.0)
            ux, uy = (bx - px) / 1000.0, (by - py) / 1000.0
            bowl_front = audit.Point(
                px - ux * 0.45 * float(asset["depth_mm"]), py - uy * 0.45 * float(asset["depth_mm"])
            )
            front_gap = min(polygon.distance(bowl_front) for _, polygon in ctx.wall_polys)
            # Tank (+Z, back) hugs its wall; the bowl front (−Z) points into the room and is farther from walls.
            assert tank_gap < front_gap, (
                f"{area}㎡ {asset['id']} 马桶朝向反置（tank {tank_gap:.0f} vs bowl front {front_gap:.0f}）"
            )
            checked += 1
            continue
        # Workbench: front = local −Z, back = local +Z, root yaw = +rotation_deg.
        bx, by = audit._wb_to_world(px, py, float(asset.get("rotation_deg") or 0), 0.0, 1000.0)
        ux, uy = (bx - px) / 1000.0, (by - py) / 1000.0
        half_depth = float(asset["depth_mm"]) / 2.0
        back_point = audit.Point(px + ux * half_depth, py + uy * half_depth)
        front_point = audit.Point(px - ux * half_depth, py - uy * half_depth)
        back_gap = min(polygon.distance(back_point) for _, polygon in ctx.wall_polys)
        front_gap = min(polygon.distance(front_point) for _, polygon in ctx.wall_polys)
        # Kitchen/vanity/WC/sofa/bed/TV/AC all back onto a wall: the +Z face is nearer to a wall than the −Z face.
        assert back_gap < front_gap, (
            f"{area}㎡ {asset['id']} ({category}) 背面朝向室内而非墙面（back {back_gap:.0f} vs front {front_gap:.0f}）"
        )
        checked += 1
    assert checked >= 8


@pytest.mark.parametrize("area", [90, 128, 160])
def test_generated_wall_mounted_and_wc_units_are_seated_without_gaps_or_embedding(fixtures, area):
    payload = fixtures[area]
    ctx = audit.AuditContext(payload)
    wall_polys = [polygon for _, polygon in ctx.wall_polys]
    for asset in payload["render"]["assets"]:
        parts = audit._asset_parts(asset) + audit._wall_mounted_parts(asset)
        if asset["category"] == "toilet":
            tank = next(part for part in parts if part.kind == "wc_tank")
            gap = min(tank.polygon.distance(polygon) for polygon in wall_polys)
            touching = any(audit._overlap(tank.polygon, polygon)[0] > 1.0 for polygon in wall_polys)
            assert not touching, f"{area}㎡ {asset['id']} 水箱嵌入墙体"
            assert 5.0 <= gap <= 25.0, f"{area}㎡ {asset['id']} 水箱离墙 {gap:.1f} mm"
        if asset["category"] == "ac" and asset["height_mm"] <= 500:
            backplate = next(
                part
                for part in parts
                if part.kind == "wall_mounted" and part.id.endswith(":backplate")
            )
            gap = min(backplate.polygon.distance(polygon) for polygon in wall_polys)
            depth = max(audit._overlap(backplate.polygon, polygon)[1] for polygon in wall_polys)
            assert gap <= 1.0 and depth <= 1.0, (
                f"{area}㎡ 空调背板未贴墙: gap={gap:.2f} embed={depth:.2f}"
            )
        if asset["category"] == "kitchen_base" or str(asset.get("catalog_id") or "").startswith(
            "bath_vanity"
        ):
            worktop = next(part for part in parts if part.kind == "worktop")
            for wall_id, polygon in ctx.wall_polys:
                assert audit._overlap(worktop.polygon, polygon)[0] <= 1.0, (
                    f"{area}㎡ {asset['id']} 台面进入 {wall_id}"
                )


# ---------------------------------------------------------------------------
# CLI + Markdown
# ---------------------------------------------------------------------------
def test_cli_audits_saved_preview_and_writes_json_and_markdown(tmp_path, fixtures):
    preview_path = tmp_path / "preview-128.json"
    preview_path.write_text(json.dumps(fixtures[128], ensure_ascii=False), encoding="utf-8")
    json_path = tmp_path / "audit.json"
    md_path = tmp_path / "audit.md"
    exit_code = audit.main(
        [
            "--preview",
            str(preview_path),
            "--title",
            "128㎡ CLI",
            "--json",
            str(json_path),
            "--md",
            str(md_path),
            "--quiet",
        ]
    )
    assert exit_code == 0  # zero violations, including renderer-owned curtain parts
    report = json.loads(json_path.read_text(encoding="utf-8"))
    assert report["summary"]["preview_owned_s1_s2"] == 0
    markdown = md_path.read_text(encoding="utf-8")
    assert "# 穿模审计 · 128㎡ CLI" in markdown
    assert "## 逐房间结果" in markdown
    assert "### 厨房" in markdown and "本房间 **0 项违规**" in markdown
    assert "clipping-whitelist-v0.4.0.json" in markdown
    assert "| 违规总数 | 0 |" in markdown
    assert "| 外部渲染器待修复 S1/S2 | 0 |" in markdown
    strict = audit.main(["--preview", str(preview_path), "--quiet", "--strict-external"])
    assert strict == 0
