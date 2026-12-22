from types import SimpleNamespace

from residential_design.models import CadPreviewEntity, Point2D, ProjectContext, ProjectSpec
from residential_design.preview import build_preview


def entity(
    identifier: str,
    layer: str,
    category: str,
    x: int,
    y: int,
    *,
    block: str | None = None,
) -> CadPreviewEntity:
    return CadPreviewEntity(
        id=identifier,
        source_layer=layer,
        source_block=block,
        category=category,
        points=[Point2D(x_mm=x - 20, y_mm=y), Point2D(x_mm=x + 20, y_mm=y)],
    )


def test_confirmed_cad_builds_source_lights_and_rule_generated_mep_network():
    entities = []
    bathroom_centers = [(14_900, 8_750), (6_850, 10_900), (8_380, 17_570), (11_090, 20_950)]
    for bathroom_index, (x, y) in enumerate(bathroom_centers, start=1):
        for part in range(4):
            entities.append(
                entity(
                    f"bath_{bathroom_index}_{part}",
                    "A_TOILET_KITCH",
                    "fixture",
                    x + part * 8,
                    y + part * 6,
                )
            )
    for part in range(24):
        entities.append(
            entity(
                f"kitchen_{part}",
                "P-TOILET",
                "fixture",
                7_900 + (part % 4) * 30,
                3_250 + (part // 4) * 25,
            )
        )
    for light_index, (x, y) in enumerate(((5_000, 5_000), (12_000, 16_000)), start=1):
        for part in range(4):
            entities.append(
                entity(
                    f"light_{light_index}_{part}",
                    "C-LIGHT",
                    "other",
                    x + part,
                    y + part,
                    block="Downlight",
                )
            )
    entities.append(
        entity(
            "riser",
            "WP_Y",
            "other",
            15_460,
            7_520,
            block="$LIGUAN",
        )
    )
    for part in range(12):
        entities.append(
            entity(
                f"stair_{part}",
                "A_STAIR",
                "structure",
                10_200 + (part % 3) * 180,
                12_500 + (part // 3) * 260,
            )
        )
    ingestion = SimpleNamespace(
        status="confirmed",
        confirmed_candidate_id="view_1",
        file_id="file_plan",
        candidates=[SimpleNamespace(id="view_1", width_mm=19_000, height_mm=25_200)],
    )
    scene = SimpleNamespace(
        candidates=[SimpleNamespace(candidate_id="view_1", entities=entities)]
    )
    spec = ProjectSpec(
        source_text="cad mep",
        project_context=ProjectContext(
            area_min_m2=188,
            area_max_m2=188,
            bathroom_count=4,
            floor_height_mm=3_000,
        ),
    )

    preview = build_preview(spec, ingestion, scene)

    source_lights = [
        point for point in preview.mep.points if point.id.startswith("mep_source_light_")
    ]
    assert len(source_lights) == 2
    assert all(point.provenance == "source_drawing" for point in source_lights)
    assert len([point for point in preview.mep.points if point.id.startswith("mep_cad_cold_")]) == 5
    drainage = [route for route in preview.mep.routes if route.system == "drainage"]
    assert len([route for route in drainage if route.diameter_mm == 110]) == 4
    assert len([route for route in drainage if route.diameter_mm == 50]) == 1
    assert all(route.provenance == "rule_generated" for route in drainage)
    assert {route.route_kind for route in preview.mep.routes} >= {"trunk", "branch", "circuit"}
    assert any(route.id == "route_cad_cold_trunk" for route in preview.mep.routes)
    assert any(route.id == "route_cad_hot_trunk" for route in preview.mep.routes)
    assert all(route.knowledge_refs for route in drainage)
    assert any(point.point_kind == "heat_source" for point in preview.mep.points)
    riser = next(point for point in preview.mep.points if point.id == "mep_cad_riser")
    assert riser.provenance == "source_drawing"
    assert riser.position == Point2D(x_mm=15_460, y_mm=7_520)
    assert len(preview.render.staircases) == 1
    assert not preview.construction.walls
    assert len(preview.render.camera_views) == 5
    assert [view.label for view in preview.render.camera_views[:3]] == [
        "客厅人眼视角",
        "卧室人眼视角",
        "餐区人眼视角",
    ]
    assert any(view.id == "camera_stair" for view in preview.render.camera_views)
def test_opening_snaps_to_nearest_host_wall_and_uses_wall_angle():
    from residential_design.models import Point2D, PreviewLine
    from residential_design.preview import _snap_opening_to_wall

    horizontal = PreviewLine(
        id="wall_h",
        start=Point2D(x_mm=0, y_mm=0),
        end=Point2D(x_mm=2000, y_mm=0),
        kind="wall",
    )
    vertical = PreviewLine(
        id="wall_v",
        start=Point2D(x_mm=3000, y_mm=0),
        end=Point2D(x_mm=3000, y_mm=2000),
        kind="wall",
    )

    assert _snap_opening_to_wall(Point2D(x_mm=650, y_mm=220), [horizontal]) == (
        Point2D(x_mm=650, y_mm=0),
        0,
    )
    assert _snap_opening_to_wall(Point2D(x_mm=2780, y_mm=900), [vertical]) == (
        Point2D(x_mm=3000, y_mm=900),
        -90,
    )


def test_generated_scene_contains_ceiling_and_grouped_light_fixtures():
    from residential_design.models import ProjectContext, ProjectSpec
    from residential_design.preview import build_preview

    preview = build_preview(
        ProjectSpec(
            source_text="90平方米住宅，其他尽量合理",
            project_context=ProjectContext(area_min_m2=90, floor_height_mm=2800),
        )
    )

    assert preview.render.ceiling_zones
    assert preview.render.light_fixtures
    assert {fixture.group for fixture in preview.render.light_fixtures} <= {
        "ceiling",
        "accent",
    }
    assert all(
        fixture.elevation_mm < preview.render.wall_height_mm
        for fixture in preview.render.light_fixtures
    )
