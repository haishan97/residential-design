"""Regression tests for generated human-eye and overview camera views."""
from __future__ import annotations

import math

from shapely.geometry import Point, Polygon

from residential_design.models import Point2D, ProjectContext, ProjectSpec
from residential_design.preview import (
    HUMAN_CAMERA_HEIGHT_MM,
    HUMAN_CAMERA_LENS_MM,
    _horizontal_fov_deg,
    _point_to_segment_distance,
    _segments_intersect,
    build_preview,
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


def _human_cameras(preview):
    return [view for view in preview.render.camera_views if view.id.startswith("camera_human")]


def test_human_cameras_stay_inside_their_rooms_at_sensible_distances():
    for area, baths in ((90, 1), (128, 2), (160, 3)):
        preview = build_preview(_spec(area, baths))
        rooms = preview.construction.rooms
        walls = preview.construction.walls
        assets = {asset.id: asset for asset in preview.render.assets}
        views = _human_cameras(preview)

        assert [view.id for view in views] == ["camera_human_1", "camera_human_2", "camera_human_3"]
        assert [view.label for view in views] == ["客厅人眼视角", "卧室人眼视角", "餐区人眼视角"]

        anchors = {
            "camera_human_1": next(asset for asset in assets.values() if asset.category == "sofa"),
            "camera_human_2": next(
                asset for asset in assets.values() if asset.category == "bed" and asset.room_name == "主卧"
            ),
            "camera_human_3": next(
                asset for asset in assets.values() if "dining" in asset.catalog_id
            ),
        }
        for view in views:
            anchor = anchors[view.id]
            # Target sits on the semantic anchor at a comfortable seated eye target height.
            assert (view.target.x_mm, view.target.z_mm) == (anchor.position.x_mm, anchor.position.y_mm)
            assert 1000 <= view.target.y_mm <= 1250
            assert view.position.y_mm == HUMAN_CAMERA_HEIGHT_MM == 1550
            assert view.lens_mm == HUMAN_CAMERA_LENS_MM == 24
            assert view.fov_deg is not None
            assert math.isclose(view.fov_deg, _horizontal_fov_deg(view.lens_mm), abs_tol=0.01)
            assert math.isclose(view.fov_deg, 73.74, abs_tol=0.05)

            camera_plan = Point(view.position.x_mm, view.position.z_mm)
            containing = [
                room.name
                for room in rooms
                if Polygon([(p.x_mm, p.y_mm) for p in room.boundary]).contains(camera_plan)
            ]
            assert containing, f"{area}㎡ {view.id} 不在任何房间内"
            assert anchor.room_name in containing, f"{area}㎡ {view.id} 机位与目标家具不在同一房间"

            distance = math.hypot(
                view.position.x_mm - view.target.x_mm,
                view.position.z_mm - view.target.z_mm,
            )
            assert 2400 <= distance <= 5200, f"{area}㎡ {view.id} 距离 {distance:.0f}mm 不合理"

            # Comfortable wall clearance measured to the wall face, not just the centreline.
            camera_point = Point2D(x_mm=view.position.x_mm, y_mm=view.position.z_mm)
            target_point = Point2D(x_mm=view.target.x_mm, y_mm=view.target.z_mm)
            face_clearance = min(
                _point_to_segment_distance(camera_point, wall)
                - wall.width_mm / 2.0
                for wall in walls
                if wall.renderable
            )
            assert face_clearance >= 500 - 1e-6, f"{area}㎡ {view.id} 距墙面仅 {face_clearance:.0f}mm"

            # The camera-to-target sightline never passes through a wall.
            for wall in walls:
                assert not _segments_intersect(
                    camera_point,
                    target_point,
                    wall.start,
                    wall.end,
                ), f"{area}㎡ {view.id} 视线穿过 {wall.id}"


def test_dining_camera_anchors_dining_table_not_coffee_table():
    preview = build_preview(_spec(128, 2))
    views = {view.id: view for view in preview.render.camera_views}
    dining = views["camera_human_3"]
    nearest = min(
        preview.render.assets,
        key=lambda asset: (asset.position.x_mm - dining.target.x_mm) ** 2
        + (asset.position.y_mm - dining.target.z_mm) ** 2,
    )
    assert nearest.category == "table"
    assert "dining" in nearest.catalog_id
    assert nearest.catalog_id != "coffee_table_stone"


def test_overview_camera_frames_whole_plan_from_above():
    for area, baths in ((90, 1), (128, 2), (160, 3)):
        preview = build_preview(_spec(area, baths))
        overview = next(view for view in preview.render.camera_views if view.id == "camera_overview")
        assert overview.label == "全屋鸟瞰"
        assert overview.lens_mm == 34
        assert overview.fov_deg is not None
        assert math.isclose(overview.fov_deg, _horizontal_fov_deg(34), abs_tol=0.01)
        assert overview.position.x_mm == preview.width_mm // 2
        assert overview.target.x_mm == preview.width_mm // 2
        assert overview.target.z_mm == preview.height_mm // 2
        assert overview.position.y_mm >= max(preview.width_mm, preview.height_mm)
        assert overview.position.z_mm < 0 < overview.target.z_mm
        distance = math.hypot(
            overview.position.y_mm - overview.target.y_mm,
            overview.position.z_mm - overview.target.z_mm,
        )
        assert distance >= 10_000


def test_camera_views_are_deterministic():
    spec = _spec(128, 2)
    first = build_preview(spec)
    second = build_preview(spec)
    assert [view.model_dump() for view in first.render.camera_views] == [
        view.model_dump() for view in second.render.camera_views
    ]
