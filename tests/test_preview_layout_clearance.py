"""Regression tests: generated floor furniture clears wall solids and door swing zones."""
from __future__ import annotations

import math

from shapely.geometry import Polygon, box

from residential_design.models import Point2D, ProjectContext, ProjectSpec, RenderAsset
from residential_design.preview import (
    _door_approach_zones,
    _wall_render_polygon,
    build_preview,
    find_asset_conflict,
    first_free_placement,
    is_floor_asset,
)


def _spec(area_m2: int, bathrooms: int) -> ProjectSpec:
    return ProjectSpec(
        source_text=f"{area_m2}平方米新房，{bathrooms}卫",
        project_context=ProjectContext(
            area_min_m2=area_m2,
            area_max_m2=area_m2,
            bathroom_count=bathrooms,
            building_condition="new",
        ),
    )


def _footprint(asset: RenderAsset) -> Polygon:
    half_w = asset.width_mm / 2.0
    half_d = asset.depth_mm / 2.0
    angle = math.radians(asset.rotation_deg % 360)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    corners = [(half_w, half_d), (-half_w, half_d), (-half_w, -half_d), (half_w, -half_d)]
    return Polygon(
        [
            (
                asset.position.x_mm + local_x * cos_a - local_y * sin_a,
                asset.position.y_mm + local_x * sin_a + local_y * cos_a,
            )
            for local_x, local_y in corners
        ]
    )


def test_floor_furniture_never_penetrates_trimmed_wall_solids():
    for area, baths in ((90, 1), (128, 2), (160, 3)):
        preview = build_preview(_spec(area, baths))
        wall_solids = []
        for wall in preview.construction.walls:
            if not wall.renderable:
                continue
            polygon = _wall_render_polygon(
                wall.start, wall.end, wall.width_mm, wall.trim_start_mm, wall.trim_end_mm
            )
            assert polygon is not None
            wall_solids.append((wall.id, polygon))
        floor_assets = [asset for asset in preview.render.assets if is_floor_asset(asset)]
        assert len(floor_assets) >= 6
        for asset in floor_assets:
            footprint = _footprint(asset)
            for wall_id, solid in wall_solids:
                overlap = footprint.intersection(solid).area
                assert overlap <= 1.0, f"{area}㎡ {asset.id} 嵌入 {wall_id}: {overlap:.0f}mm²"


def test_floor_furniture_keeps_door_approach_zones_clear_on_both_sides():
    for area, baths in ((90, 1), (128, 2), (160, 3)):
        preview = build_preview(_spec(area, baths))
        zones = _door_approach_zones(preview.construction.openings, preview.construction.walls)
        assert zones
        floor_assets = [asset for asset in preview.render.assets if is_floor_asset(asset)]
        for door_id, side, bounds in zones:
            zone = box(*bounds)
            for asset in floor_assets:
                overlap = _footprint(asset).intersection(zone).area
                assert overlap <= 1.0, (
                    f"{area}㎡ {asset.id} 阻挡 {door_id} side={side}: {overlap:.0f}mm²"
                )


def test_tv_cabinet_and_bath_fixtures_keep_a_shadow_gap_from_wall_faces():
    preview = build_preview(_spec(128, 2))
    walls = {wall.id: wall for wall in preview.construction.walls}
    tv_cabinet = next(asset for asset in preview.render.assets if asset.category == "tv_cabinet")
    # South living wall is interior partition wall_4 at y=6600, half thickness 60.
    assert walls["wall_4"].width_mm == 120
    assert tv_cabinet.position.y_mm + tv_cabinet.depth_mm / 2 <= 6600 - 60 - 20
    for vanity in (asset for asset in preview.render.assets if asset.catalog_id.startswith("bath_vanity")):
        assert vanity.depth_mm == 520
        # Vanities now back onto the north wall of their bathroom bay.
        room = next(room for room in preview.construction.rooms if room.name == vanity.room_name)
        min_y = min(point.y_mm for point in room.boundary)
        assert vanity.position.y_mm - vanity.depth_mm / 2 >= min_y + 60 + 20 - 1


def test_three_bath_layout_uses_smaller_vanity_in_narrow_bays():
    preview = build_preview(_spec(160, 3))
    vanities = [asset for asset in preview.render.assets if asset.catalog_id.startswith("bath_vanity")]
    assert len(vanities) == 3
    assert any(asset.width_mm < 900 for asset in vanities)
    assert all(asset.width_mm >= 700 for asset in vanities)
    # Each vanity fits inside its own room's clear width between wall faces.
    for vanity in vanities:
        room = next(room for room in preview.construction.rooms if room.name == vanity.room_name)
        xs = [point.x_mm for point in room.boundary]
        assert vanity.position.x_mm - vanity.width_mm / 2 >= min(xs) + 60 + 20 - 1
        assert vanity.position.x_mm + vanity.width_mm / 2 <= max(xs) - 60 - 20 + 1


def test_compact_living_room_still_accepts_a_large_custom_sofa_and_right_nudge():
    preview = build_preview(_spec(90, 1))
    living = next(room for room in preview.render.rooms if room.type == "living_room")
    xs = [point.x_mm for point in living.boundary]
    ys = [point.y_mm for point in living.boundary]
    bounds = (min(xs), min(ys), max(xs), max(ys))
    spot = first_free_placement(
        preview.render.assets,
        width_mm=2200,
        depth_mm=950,
        room_bounds=bounds,
        margin_mm=300,
        slack_mm=0,
    )
    assert spot is not None
    probe = RenderAsset(
        id="custom_sofa",
        catalog_id="custom_sofa",
        label="自定义沙发",
        category="sofa",
        position=spot,
        width_mm=2200,
        depth_mm=950,
        height_mm=780,
        material_id="mat_linen_warm",
    )
    assert find_asset_conflict(preview.render.assets, probe) is None
    assert bounds[0] + 300 + 1100 <= spot.x_mm <= bounds[2] - 300 - 1100
    assert bounds[1] + 300 + 475 <= spot.y_mm <= bounds[3] - 300 - 475
    nudged = probe.model_copy(
        update={"position": Point2D(x_mm=spot.x_mm + 300, y_mm=spot.y_mm)}
    )
    assert find_asset_conflict(preview.render.assets, nudged) is None
