from __future__ import annotations

from collections import Counter

from residential_design.models import ProjectContext, ProjectSpec
from residential_design.preview import build_preview


def _wall_key(wall):
    return tuple(sorted(((wall.start.x_mm, wall.start.y_mm), (wall.end.x_mm, wall.end.y_mm))))


def test_layout_has_courtyard_and_split_bathrooms():
    spec = ProjectSpec(
        source_text="90 平方米，两卫",
        project_context=ProjectContext(
            area_max_m2=90,
            bathroom_count=2,
            floor_height_mm=2800,
        ),
    )

    preview = build_preview(spec)
    names = {room.name for room in preview.construction.rooms}
    bathrooms = [room for room in preview.construction.rooms if room.type == "bathroom"]

    assert {"天井", "公卫", "主卫"} <= names
    assert len(bathrooms) == 2
    assert all(room.name in {"公卫", "主卫"} for room in bathrooms)


def test_wall_graph_is_continuous_and_has_no_overlapping_duplicates():
    spec = ProjectSpec(
        source_text="90 平方米，两卫",
        project_context=ProjectContext(area_max_m2=90, bathroom_count=2),
    )

    preview = build_preview(spec)
    walls = preview.construction.walls
    keys = [_wall_key(wall) for wall in walls]

    assert len(keys) == len(set(keys)), "duplicate wall segments"

    endpoints = Counter()
    for wall in walls:
        endpoints[(wall.start.x_mm, wall.start.y_mm)] += 1
        endpoints[(wall.end.x_mm, wall.end.y_mm)] += 1

    assert all(degree >= 2 for degree in endpoints.values()), "dangling wall endpoint"

    # No two collinear walls may cover the same interval.
    for index, first in enumerate(walls):
        for second in walls[index + 1 :]:
            if first.start.y_mm == first.end.y_mm == second.start.y_mm == second.end.y_mm:
                a0, a1 = sorted((first.start.x_mm, first.end.x_mm))
                b0, b1 = sorted((second.start.x_mm, second.end.x_mm))
            elif first.start.x_mm == first.end.x_mm == second.start.x_mm == second.end.x_mm:
                a0, a1 = sorted((first.start.y_mm, first.end.y_mm))
                b0, b1 = sorted((second.start.y_mm, second.end.y_mm))
            else:
                continue
            assert max(a0, b0) >= min(a1, b1), (first.id, second.id)


def test_generated_openings_have_host_walls_and_pass_validation():
    spec = ProjectSpec(
        source_text="90 平方米，两卫",
        project_context=ProjectContext(area_max_m2=90, bathroom_count=2),
    )

    preview = build_preview(spec)
    assert {opening.id for opening in preview.construction.openings} >= {
        "door_entry",
        "door_courtyard",
        "door_bath_1",
        "door_bath_2",
        "window_living",
        "window_bed",
    }
    assert all(opening.host_wall_id for opening in preview.construction.openings)
    assert all(
        opening.validation_status == "pass" for opening in preview.construction.openings
    ), [opening.validation_issues for opening in preview.construction.openings]
