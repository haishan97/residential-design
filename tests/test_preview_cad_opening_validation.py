import math
from types import SimpleNamespace

from residential_design.models import (
    CadPreviewEntity,
    ObjectIntent,
    Point2D,
    ProjectContext,
    ProjectSpec,
)
from residential_design.preview import build_preview


def line(identifier: str, category: str, start: tuple[int, int], end: tuple[int, int]):
    return CadPreviewEntity(
        id=identifier,
        source_layer="P-WALL" if category == "wall" else "P-DOOR",
        category=category,
        points=[
            Point2D(x_mm=start[0], y_mm=start[1]),
            Point2D(x_mm=end[0], y_mm=end[1]),
        ],
    )


def cad_context(entities):
    ingestion = SimpleNamespace(
        status="confirmed",
        confirmed_candidate_id="view_1",
        file_id="file_plan",
        candidates=[SimpleNamespace(id="view_1", width_mm=3_000, height_mm=3_000)],
    )
    scene = SimpleNamespace(
        candidates=[SimpleNamespace(candidate_id="view_1", entities=entities)]
    )
    return ingestion, scene


def test_cad_opening_keeps_source_axis_and_is_validated_before_blender():
    entities = [
        line("wall_left", "wall", (1_000, 0), (1_000, 600)),
        line("wall_right", "wall", (1_000, 1_400), (1_000, 2_600)),
        line("door_leaf_1", "door", (1_000, 600), (1_000, 1_400)),
        line("door_leaf_2", "door", (1_030, 600), (1_030, 1_400)),
    ]
    ingestion, scene = cad_context(entities)

    preview = build_preview(
        ProjectSpec(source_text="CAD 门洞校核", project_context=ProjectContext()),
        ingestion,
        scene,
    )

    assert len(preview.construction.openings) == 1
    opening = preview.construction.openings[0]
    assert opening.position == Point2D(x_mm=1_015, y_mm=1_000)
    assert opening.source_position == opening.position
    assert opening.rotation_deg == -90
    assert opening.source_rotation_deg == -90
    assert opening.width_mm == 800
    assert opening.host_wall_id in {"cad_wall_1", "cad_wall_2"}
    assert opening.validation_status == "warning"
    assert opening.eligible_for_blender is True
    assert set(opening.source_entity_ids) == {"door_leaf_1", "door_leaf_2"}


def test_cad_opening_without_two_sided_host_is_blocked_from_blender():
    entities = [
        line("wall_left", "wall", (1_000, 0), (1_000, 600)),
        line("door_leaf", "door", (1_000, 600), (1_000, 1_400)),
    ]
    ingestion, scene = cad_context(entities)

    opening = build_preview(
        ProjectSpec(source_text="CAD 门洞校核", project_context=ProjectContext()),
        ingestion,
        scene,
    ).construction.openings[0]

    assert opening.position == opening.source_position
    assert opening.eligible_for_blender is False
    assert opening.validation_status == "fail"
    assert any("两侧" in issue for issue in opening.validation_issues)


def test_unlocated_entry_request_does_not_create_a_synthetic_cad_door():
    entities = [
        line("wall_left", "wall", (1_000, 0), (1_000, 600)),
        line("wall_right", "wall", (1_000, 1_400), (1_000, 2_600)),
        line("source_door", "door", (1_000, 600), (1_000, 1_400)),
    ]
    ingestion, scene = cad_context(entities)
    spec = ProjectSpec(
        source_text="增加 1100x2200 入户大门",
        project_context=ProjectContext(),
        object_intents=[
            ObjectIntent(
                category="entry_door",
                parameters={"action": "add", "width_mm": 1100, "height_mm": 2200},
            )
        ],
    )

    openings = build_preview(spec, ingestion, scene).construction.openings

    assert len(openings) == 1
    assert all(opening.id != "door_entry_chat" for opening in openings)
    assert all(not opening.is_entry for opening in openings)


def test_cad_window_uses_candidate_sill_height_and_keeps_source_position():
    entities = [
        line("wall_left", "wall", (0, 1_000), (600, 1_000)),
        line("wall_right", "wall", (1_800, 1_000), (3_000, 1_000)),
        CadPreviewEntity(
            id="source_window",
            source_layer="A_WINDOW",
            category="window",
            points=[Point2D(x_mm=600, y_mm=1_000), Point2D(x_mm=1_800, y_mm=1_000)],
        ),
    ]
    ingestion, scene = cad_context(entities)

    opening = build_preview(
        ProjectSpec(source_text="CAD 外窗校核", project_context=ProjectContext()),
        ingestion,
        scene,
    ).construction.openings[0]

    assert opening.kind == "window"
    assert opening.position == Point2D(x_mm=1_200, y_mm=1_000)
    assert opening.sill_height_mm == 900
    assert opening.eligible_for_blender is True
    assert opening.knowledge_refs == ["CN.RES.WINDOW.SILL.GUARD"]


def test_transverse_cad_window_marker_recovers_gap_without_moving_marker():
    entities = [
        line("wall_left", "wall", (0, 900), (800, 900)),
        line("wall_left_2", "wall", (0, 1_100), (800, 1_100)),
        line("wall_right", "wall", (2_000, 900), (3_000, 900)),
        line("wall_right_2", "wall", (2_000, 1_100), (3_000, 1_100)),
        CadPreviewEntity(
            id="source_window_marker",
            source_layer="D-WINDOW",
            category="window",
            points=[Point2D(x_mm=1_000, y_mm=900), Point2D(x_mm=1_000, y_mm=1_100)],
        ),
    ]
    ingestion, scene = cad_context(entities)

    opening = build_preview(
        ProjectSpec(source_text="CAD 窗横断标记校核", project_context=ProjectContext()),
        ingestion,
        scene,
    ).construction.openings[0]

    assert opening.position == Point2D(x_mm=1_400, y_mm=1_000)
    assert opening.source_position == opening.position
    assert opening.width_mm == 1_200
    assert opening.rotation_deg % 180 == 0
    assert opening.eligible_for_blender is True


def test_cad_door_swing_arc_recovers_source_axis_from_wall_topology():
    arc = [
        Point2D(
            x_mm=1_000 + round(800 * math.cos(math.radians(angle))),
            y_mm=1_000 + round(800 * math.sin(math.radians(angle))),
        )
        for angle in range(0, 91, 10)
    ]
    entities = [
        line("wall_left", "wall", (0, 1_000), (1_000, 1_000)),
        line("wall_right", "wall", (1_800, 1_000), (3_000, 1_000)),
        CadPreviewEntity(
            id="source_door_swing",
            source_layer="P-DOOR",
            category="door",
            points=arc,
        ),
    ]
    ingestion, scene = cad_context(entities)

    opening = build_preview(
        ProjectSpec(source_text="CAD 门扇开启弧校核", project_context=ProjectContext()),
        ingestion,
        scene,
    ).construction.openings[0]

    assert opening.position == Point2D(x_mm=1_400, y_mm=1_000)
    assert opening.width_mm == 800
    assert opening.rotation_deg % 180 == 0
    assert opening.eligible_for_blender is True
