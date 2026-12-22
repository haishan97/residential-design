"""Regression tests for deterministic wall topology normalisation.

Covers generated-layout wall topology (dedupe / merge / junction split /
exterior-interior classification / thickness / render trims), opening hosts
against trimmed render extents, and preservation of CAD-import source facts.
"""
from __future__ import annotations

from types import SimpleNamespace

from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

from residential_design.models import (
    CadPreviewEntity,
    Point2D,
    PreviewOpening,
    PreviewRoom,
    ProjectContext,
    ProjectSpec,
)
from residential_design.preview import (
    _normalize_generated_walls,
    _point_to_segment_distance,
    _validate_opening_conflicts,
    _wall_overlap_report,
    _wall_render_polygon,
    build_preview,
)


def _spec(area_m2: int = 128, bathrooms: int = 2) -> ProjectSpec:
    return ProjectSpec(
        source_text=f"{area_m2}平方米新房，{bathrooms}卫",
        project_context=ProjectContext(
            area_min_m2=area_m2,
            area_max_m2=area_m2,
            bathroom_count=bathrooms,
            building_condition="new",
        ),
    )


def _rect(identifier: str, x: int, y: int, width: int, height: int) -> PreviewRoom:
    return PreviewRoom(
        id=identifier,
        name=identifier,
        type="other",
        boundary=[
            Point2D(x_mm=x, y_mm=y),
            Point2D(x_mm=x + width, y_mm=y),
            Point2D(x_mm=x + width, y_mm=y + height),
            Point2D(x_mm=x, y_mm=y + height),
        ],
    )


def _wall_solids(walls) -> list[Polygon]:
    solids = []
    for wall in walls:
        if not wall.renderable:
            continue
        polygon = _wall_render_polygon(
            wall.start,
            wall.end,
            wall.width_mm,
            wall.trim_start_mm,
            wall.trim_end_mm,
        )
        assert polygon is not None
        solids.append(polygon)
    return solids


def test_generated_wall_audit_reports_zero_conflicts_after_normalisation():
    preview = build_preview(_spec())
    walls = preview.construction.walls
    audit = preview.construction.wall_audit
    summary = preview.render.wall_topology

    assert len(walls) == 22
    assert [wall.id for wall in walls] == [f"wall_{index}" for index in range(1, 23)]
    assert audit is not None and summary is not None
    assert audit["source"] == "generated"
    assert audit["normalization_applied"] is True
    assert audit["walls_before"] == 28  # raw room-boundary edges
    assert audit["deduplicated_edges"] == 25
    assert audit["merged_runs"] == 10
    assert audit["walls_after"] == len(walls) == audit["renderable_walls"]
    assert audit["duplicate_walls"] == 0
    assert audit["zero_length_walls"] == 0
    assert audit["collinear_overlap_pairs"] == 0
    assert audit["overlap_conflicts"] == 0
    assert audit["overlap_conflicts_after"] == 0
    assert audit["overlap_area_mm2"] == 0.0
    assert audit["ok"] is True
    # The raw centreline extrusion really did overlap at junctions; the trims fix it.
    assert audit["untrimmed_overlap_pairs"] > 0
    assert audit["untrimmed_overlap_area_mm2"] > 0

    for wall in walls:
        assert wall.renderable is True
        assert wall.thickness_mm == wall.width_mm
        assert wall.run_id is not None
        assert (wall.start.x_mm, wall.start.y_mm) != (wall.end.x_mm, wall.end.y_mm)
        assert wall.width_mm in {120, 240}

    # The compact render summary mirrors the audit and survives JSON serialisation.
    dumped = preview.model_dump(mode="json")
    render_summary = dumped["render"]["wall_topology"]
    assert render_summary["walls_after"] == 22
    assert render_summary["overlap_conflicts"] == 0
    assert render_summary["ok"] is True
    assert render_summary["continuous_centerlines"]


def test_generated_walls_are_classified_exterior_and_interior_by_room_union():
    preview = build_preview(_spec())
    walls = preview.construction.walls
    audit = preview.construction.wall_audit
    expected_exterior = {
        "wall_1", "wall_6", "wall_7", "wall_8", "wall_16",
        "wall_19", "wall_20", "wall_21", "wall_22",
    }
    union = unary_union(
        [Polygon([(p.x_mm, p.y_mm) for p in room.boundary]) for room in preview.construction.rooms]
    )
    for wall in walls:
        exterior = wall.id in expected_exterior
        assert wall.is_exterior is exterior
        assert wall.kind == ("exterior" if exterior else "partition")
        assert wall.width_mm == (240 if exterior else 120)
        assert wall.thickness_mm == wall.width_mm
        midpoint = Point(
            (wall.start.x_mm + wall.end.x_mm) / 2.0,
            (wall.start.y_mm + wall.end.y_mm) / 2.0,
        )
        on_outer_contour = union.boundary.distance(midpoint) <= 1.0
        assert exterior is on_outer_contour, wall.id

    assert audit["exterior_walls"] == 9
    assert audit["interior_walls"] == 13
    assert audit["exterior_thickness_mm"] == 240
    assert audit["interior_thickness_mm"] == 120


def test_collinear_same_class_segments_merge_into_continuous_runs():
    preview = build_preview(_spec())
    audit = preview.construction.wall_audit
    runs = {run["run_id"]: run for run in audit["continuous_runs"]}

    assert len(runs) == audit["merged_runs"] == 10
    north = next(
        run
        for run in runs.values()
        if run["start"] == {"x_mm": 0, "y_mm": 0} and run["end"] == {"x_mm": 10000, "y_mm": 0}
    )
    assert north["wall_ids"] == ["wall_1", "wall_7"]
    assert north["kind"] == "exterior" and north["thickness_mm"] == 240

    east = next(
        run
        for run in runs.values()
        if run["start"] == {"x_mm": 10000, "y_mm": 0} and run["end"] == {"x_mm": 10000, "y_mm": 12000}
    )
    assert east["wall_ids"] == ["wall_8", "wall_16", "wall_21"]

    interior_vertical = next(
        run
        for run in runs.values()
        if run["start"] == {"x_mm": 6000, "y_mm": 0} and run["end"] == {"x_mm": 6000, "y_mm": 6600}
    )
    assert interior_vertical["wall_ids"] == ["wall_2", "wall_3"]
    assert interior_vertical["kind"] == "partition" and interior_vertical["thickness_mm"] == 120

    # Every final wall belongs to exactly one continuous run.
    members = [wall_id for run in runs.values() for wall_id in run["wall_ids"]]
    assert sorted(members) == sorted(wall.id for wall in preview.construction.walls)


def test_junction_trims_make_extruded_wall_solids_pairwise_disjoint():
    preview = build_preview(_spec())
    walls = preview.construction.walls
    audit = preview.construction.wall_audit
    by_id = {wall.id: wall for wall in walls}

    trimmed_conflicts, trimmed_area = _wall_overlap_report(walls, use_trim=True)
    assert trimmed_conflicts == []
    assert trimmed_area == 0.0
    untrimmed_conflicts, untrimmed_area = _wall_overlap_report(walls, use_trim=False)
    assert len(untrimmed_conflicts) == audit["untrimmed_overlap_pairs"] > 0
    assert untrimmed_area > 0

    # Outside L corners: one exterior wall runs past the node, the other butts.
    assert by_id["wall_1"].trim_start_mm == -120
    assert by_id["wall_6"].trim_start_mm == 120
    assert by_id["wall_7"].trim_end_mm == -120
    assert by_id["wall_8"].trim_start_mm == 120
    assert by_id["wall_19"].trim_start_mm == -120
    assert by_id["wall_22"].trim_end_mm == -120
    # Interior T: partition abuts the exterior wall's inner face.
    assert by_id["wall_2"].trim_start_mm == 120
    assert by_id["wall_18"].trim_start_mm == 60
    assert by_id["wall_18"].trim_end_mm == 120
    assert audit["junction_types"] == {"L": 4, "T": 12, "cross": 0, "straight": 0, "multi": 0, "dangling": 0}


def test_single_room_l_corners_close_without_overlap_or_voids():
    room = _rect("only", 0, 0, 4000, 3000)
    walls, audit, _ = _normalize_generated_walls([room])

    assert len(walls) == 4
    assert audit["junction_types"]["L"] == 4
    assert audit["junction_types"]["dangling"] == 0
    assert audit["exterior_walls"] == 4 and audit["interior_walls"] == 0
    assert audit["overlap_conflicts"] == 0
    assert audit["untrimmed_overlap_pairs"] == 4

    solids = _wall_solids(walls)
    for index, first in enumerate(solids):
        for second in solids[index + 1 :]:
            assert first.intersection(second).area <= 1.0
    union = unary_union(solids)
    # Outer 4240 x 3240 minus clear interior 3760 x 2760 = 3,360,000 mm².
    assert union.area == 3_360_000 or abs(union.area - 3_360_000) <= 2
    assert union.contains(Point(-100, -100))  # outside corner filled
    assert union.contains(Point(4100, 3100))
    assert not union.contains(Point(2000, 1500))  # room interior stays clear


def test_l_shaped_t_junction_and_four_room_cross_are_trimmed():
    l_shape = [_rect("a", 0, 0, 6000, 3000), _rect("b", 0, 3000, 2000, 3000)]
    walls, audit, _ = _normalize_generated_walls(l_shape)
    assert audit["junction_types"]["T"] >= 1
    assert audit["junction_types"]["dangling"] == 0
    assert audit["overlap_conflicts"] == 0
    assert _wall_overlap_report(walls, use_trim=True)[0] == []

    four_rooms = [
        _rect("nw", 0, 0, 3000, 3000),
        _rect("ne", 3000, 0, 3000, 3000),
        _rect("sw", 0, 3000, 3000, 3000),
        _rect("se", 3000, 3000, 3000, 3000),
    ]
    walls, audit, _ = _normalize_generated_walls(four_rooms)
    assert audit["junction_types"]["cross"] == 1
    assert audit["junction_types"]["dangling"] == 0
    assert audit["exterior_walls"] == 8 and audit["interior_walls"] == 4
    assert audit["duplicate_walls"] == 0
    assert audit["collinear_overlap_pairs"] == 0
    assert audit["overlap_conflicts"] == 0
    assert _wall_overlap_report(walls, use_trim=True)[0] == []


def test_generated_openings_keep_valid_hosts_and_stay_inside_trimmed_extents():
    for area, baths in ((90, 1), (128, 2), (160, 3)):
        preview = build_preview(_spec(area, baths))
        walls = {wall.id: wall for wall in preview.construction.walls}
        openings = preview.construction.openings
        audit = preview.construction.wall_audit
        assert audit["openings"]["total"] == len(openings) == audit["openings"]["with_valid_host"]
        assert audit["openings"]["missing_host"] == []
        assert audit["openings"]["outside_render_extent"] == []
        assert audit["openings"]["conflicts"] == []
        projected: list[tuple[str, str, float, int]] = []
        for opening in openings:
            assert opening.host_wall_id in walls
            assert opening.validation_status == "pass"
            assert opening.eligible_for_blender is True
            host = walls[opening.host_wall_id]
            dx = host.end.x_mm - host.start.x_mm
            dy = host.end.y_mm - host.start.y_mm
            length = (dx * dx + dy * dy) ** 0.5
            ux, uy = dx / length, dy / length
            centre = (opening.position.x_mm - host.start.x_mm) * ux + (
                opening.position.y_mm - host.start.y_mm
            ) * uy
            half = opening.width_mm / 2
            assert centre - half >= host.trim_start_mm - 1
            assert centre + half <= length - host.trim_end_mm + 1
            assert _point_to_segment_distance(opening.position, host) <= 1
            projected.append((opening.id, host.id, centre, opening.width_mm))
        for index, (first_id, host_id, first_centre, first_width) in enumerate(projected):
            for second_id, other_host, second_centre, second_width in projected[index + 1 :]:
                if host_id != other_host:
                    continue
                assert abs(first_centre - second_centre) >= (first_width + second_width) / 2 + 100, (
                    first_id,
                    second_id,
                )


def test_generated_living_window_avoids_entry_door_and_conflict_check_is_enforced():
    preview = build_preview(_spec(128, 2))
    openings = {opening.id: opening for opening in preview.construction.openings}
    door = openings["door_entry"]
    window = openings["window_living"]
    assert door.host_wall_id == window.host_wall_id == "wall_1"
    assert window.position.x_mm == 4600
    assert door.position.x_mm == 3000
    gap = abs(window.position.x_mm - door.position.x_mm) - (door.width_mm + window.width_mm) / 2
    assert gap == 150 >= 100

    overlapping = [
        PreviewOpening(id="a", kind="door", position=Point2D(x_mm=1000, y_mm=0), width_mm=900, host_wall_id="w"),
        PreviewOpening(id="b", kind="window", position=Point2D(x_mm=1500, y_mm=0), width_mm=1200, host_wall_id="w"),
    ]
    _validate_opening_conflicts(overlapping)
    assert all(opening.validation_status == "fail" for opening in overlapping)
    assert all(opening.eligible_for_blender is False for opening in overlapping)
    assert all(opening.validation_issues for opening in overlapping)


def test_cad_import_walls_keep_source_facts_untouched():
    entities = [
        CadPreviewEntity(
            id="cad_l1",
            source_layer="P-WALL",
            category="wall",
            points=[Point2D(x_mm=500, y_mm=500), Point2D(x_mm=3500, y_mm=500)],
        ),
        CadPreviewEntity(
            id="cad_l2",
            source_layer="P-WALL",
            category="wall",
            points=[Point2D(x_mm=500, y_mm=500), Point2D(x_mm=500, y_mm=3000)],
        ),
    ]
    ingestion = SimpleNamespace(
        status="confirmed",
        confirmed_candidate_id="view_1",
        file_id="file_plan",
        candidates=[SimpleNamespace(id="view_1", width_mm=4000, height_mm=3500)],
    )
    scene = SimpleNamespace(candidates=[SimpleNamespace(candidate_id="view_1", entities=entities)])

    preview = build_preview(_spec(90, 1), ingestion, scene)
    walls = preview.construction.walls
    audit = preview.construction.wall_audit
    summary = preview.render.wall_topology

    assert preview.construction.source == "cad_import"
    assert [wall.id for wall in walls] == ["cad_wall_1", "cad_wall_2"]
    assert walls[0].start == Point2D(x_mm=500, y_mm=500)
    assert walls[0].end == Point2D(x_mm=3500, y_mm=500)
    assert walls[1].end == Point2D(x_mm=500, y_mm=3000)
    for wall in walls:
        assert wall.kind == "wall"
        assert wall.width_mm == 120
        assert wall.trim_start_mm == 0 and wall.trim_end_mm == 0
        assert wall.is_exterior is False
        assert wall.thickness_mm is None
        assert wall.run_id is None

    assert audit["source"] == "cad_import"
    assert audit["normalization_applied"] is False
    assert audit["cad_facts_preserved"] is True
    assert audit["walls_before"] == audit["walls_after"] == len(walls)
    assert audit["continuous_runs"] == []
    # Untrimmed CAD corner overlap is reported honestly, not silently rewritten.
    assert audit["untrimmed_overlap_pairs"] == 1
    assert summary["source"] == "cad_import"
    assert summary["continuous_centerlines"] == []
    assert all(camera.fov_deg is not None for camera in preview.render.camera_views)
