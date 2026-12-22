"""Deterministic layout invariants for the initial reference design."""
import itertools

from residential_design.models import ProjectContext, ProjectSpec
from residential_design.preview import (
    RenderAsset,
    build_preview,
    find_asset_conflict,
    first_free_placement,
    is_floor_asset,
)


def _spec() -> ProjectSpec:
    return ProjectSpec(
        source_text="90平方米新房",
        project_context=ProjectContext(
            area_min_m2=90,
            area_max_m2=90,
            floor_height_mm=2800,
            structure_type="frame",
            building_condition="new",
            kitchen_type="closed",
            bathroom_count=1,
        ),
    )


def test_initial_layout_has_no_overlapping_assets():
    preview = build_preview(_spec())
    assets = preview.render.assets
    assert len(assets) > 6, "initial design should be populated"
    for first, second in itertools.combinations(assets, 2):
        assert find_asset_conflict([first, second], first) is None or (
            find_asset_conflict([first, second], first).id != second.id
        ), f"{first.category} overlaps {second.category}"


def test_sofa_faces_the_tv_wall():
    """The seating row and the media wall must look at each other."""
    preview = build_preview(_spec())
    assets = preview.render.assets
    sofa = next(a for a in assets if a.category == "sofa")
    tv = next((a for a in assets if a.category == "tv"), None)
    assert tv is not None, "living room should include a wall TV"
    # The seat front is toward -local-y at rot 0 (back at +y in both
    # renderers), so the view axis is (sin r, -cos r) in plan coordinates.
    # Facing the TV means a positive dot with the sofa->tv vector.
    import math

    angle = math.radians(sofa.rotation_deg)
    view_x, view_y = math.sin(angle), -math.cos(angle)
    dot = (tv.position.x_mm - sofa.position.x_mm) * view_x + (
        tv.position.y_mm - sofa.position.y_mm
    ) * view_y
    assert dot > 0, f"sofa faces away from the TV (dot={dot})"


def test_initial_design_includes_plumbing_fixtures_and_cabinets():
    """Kitchen counter, vanity, toilet and wall socket plates all exist."""
    preview = build_preview(_spec())
    categories = {asset.category for asset in preview.render.assets}
    catalog_ids = {asset.catalog_id for asset in preview.render.assets}
    assert "cabinet" in categories
    assert "toilet" in categories
    assert any(cid.startswith("kitchen_base") for cid in catalog_ids)
    assert any(cid.startswith("bath_vanity") for cid in catalog_ids)
    assert any(cid == "wc_one_piece" for cid in catalog_ids)
    # Sockets/water terminals are emitted for the MEP reference design.
    kinds = {point.point_kind for point in preview.mep.points}
    assert "socket" in kinds
    assert "water_terminal" in kinds


def test_first_free_placement_respects_clearance():
    preview = build_preview(_spec())
    assets = preview.render.assets
    living = next(room for room in preview.render.rooms if room.type == "living_room")
    xs = [p.x_mm for p in living.boundary]
    ys = [p.y_mm for p in living.boundary]
    spot = first_free_placement(
        assets,
        width_mm=500,
        depth_mm=500,
        room_bounds=(min(xs), min(ys), max(xs), max(ys)),
        margin_mm=300,
    )
    assert spot is not None
    probe = RenderAsset(
        id="__probe__",
        catalog_id="__probe__",
        label="__probe__",
        category="chair",
        position=spot,
        width_mm=500,
        depth_mm=500,
        height_mm=450,
        material_id="probe",
    )
    assert find_asset_conflict(assets, probe) is None


def test_wall_mounted_assets_are_not_floor_assets():
    preview = build_preview(_spec())
    tv = next(a for a in preview.render.assets if a.category == "tv")
    ac = next(a for a in preview.render.assets if a.category == "ac")
    assert not is_floor_asset(tv)
    assert not is_floor_asset(ac)
    sofa = next(a for a in preview.render.assets if a.category == "sofa")
    assert is_floor_asset(sofa)


def test_open_kitchen_gas_alarm_and_fridge_circuit_rules():
    """MEP rules: an open kitchen requires a gas alarm; a refrigerator should have a dedicated circuit."""
    from residential_design.models import ObjectIntent
    from residential_design.rules import validate_spec

    open_spec = ProjectSpec(
        source_text="110平方米开放式厨房新房，需要冰箱",
        project_context=ProjectContext(
            area_min_m2=110, area_max_m2=110, floor_height_mm=2800,
            structure_type="frame", building_condition="new",
            kitchen_type="open", bathroom_count=1,
        ),
        object_intents=[ObjectIntent(category="refrigerator")],
    )
    rule_ids = [f.rule_id for f in validate_spec(open_spec).findings]
    assert "MEP.GAS.OPEN_KITCHEN.ALARM" in rule_ids
    assert "MEP.FRIDGE.DEDICATED_CIRCUIT" in rule_ids

    closed_spec = ProjectSpec(
        source_text="90平方米封闭厨房",
        project_context=ProjectContext(
            area_min_m2=90, area_max_m2=90, floor_height_mm=2800,
            structure_type="frame", kitchen_type="closed", bathroom_count=1,
        ),
    )
    closed_ids = [f.rule_id for f in validate_spec(closed_spec).findings]
    assert "MEP.GAS.OPEN_KITCHEN.ALARM" not in closed_ids
    assert "MEP.FRIDGE.DEDICATED_CIRCUIT" not in closed_ids


def test_wet_fixtures_have_connection_pipes_and_valve_points():
    """Toilets, basins and sinks all have matching supply/drain branch pipes and angle-valve points (fixture IDs are traceable)."""
    preview = build_preview(_spec())
    routes = {route.id: route for route in preview.mep.routes}
    points = {point.id: point for point in preview.mep.points}
    fixture_assets = [
        asset
        for asset in preview.render.assets
        if asset.category == "toilet"
        or str(asset.catalog_id).startswith(("bath_vanity", "kitchen_base"))
    ]
    assert fixture_assets, "expected wet fixtures in the reference design"
    for asset in fixture_assets:
        prefix = f"route_{asset.id}_"
        connected = [rid for rid in routes if rid.startswith(prefix)]
        assert connected, f"no connection pipes for {asset.label} ({asset.id})"
        systems = {routes[rid].system for rid in connected}
        assert "drainage" in systems, f"{asset.label} missing drain pipe"
        if asset.category == "toilet" or str(asset.catalog_id).startswith("bath_vanity"):
            assert "cold_water" in systems, f"{asset.label} missing cold supply"
        valve_points = [
            pid for pid in points if pid.startswith(f"mep_{asset.id}_")
        ]
        assert valve_points, f"no valve points for {asset.label}"


def test_focus_ready_mep_systems_cover_data_network():
    """The low-voltage system (network cable) has points and routing, supporting focus-mode inspection in the UI."""
    preview = build_preview(_spec())
    weak_points = [p for p in preview.mep.points if p.system == "weak_current"]
    weak_routes = [r for r in preview.mep.routes if r.system == "weak_current"]
    assert weak_points and weak_routes
