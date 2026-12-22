from residential_design.models import ObjectIntent, Point2D, ProjectContext, ProjectSpec, RenderAsset
from residential_design.preview import (
    _apply_object_intents,
    _camera_views,
    _render_floor_zones,
    build_preview,
)


def test_remove_intent_removes_matching_furniture():
    baseline = build_preview(
        ProjectSpec(source_text="90平方米住宅", project_context=ProjectContext(area_min_m2=90))
    )
    before = [asset for asset in baseline.render.assets if asset.category == "table"]
    assert before

    spec = ProjectSpec(
        source_text="删除客厅茶几",
        project_context=ProjectContext(area_min_m2=90),
        object_intents=[
            ObjectIntent(
                category="table",
                room_name="客厅",
                parameters={"action": "remove"},
            )
        ],
    )
    preview = build_preview(spec)
    after = [asset for asset in preview.render.assets if asset.category == "table"]
    assert len(after) == len(before) - 1


def test_ambiguous_move_does_not_pick_an_arbitrary_sofa():
    baseline = build_preview(
        ProjectSpec(source_text="90平方米住宅", project_context=ProjectContext(area_min_m2=90))
    )
    sofa = next(asset for asset in baseline.render.assets if asset.category == "sofa")
    second = sofa.model_copy(
        update={"id": "sofa_second", "position": Point2D(x_mm=sofa.position.x_mm + 500, y_mm=sofa.position.y_mm)}
    )
    spec = ProjectSpec(
        source_text="把客厅沙发向右移动300毫米",
        project_context=ProjectContext(area_min_m2=90),
        object_intents=[
            ObjectIntent(
                category="sofa",
                room_name="客厅",
                parameters={"action": "move", "dx_mm": 300},
            )
        ],
    )
    result = _apply_object_intents(
        [sofa, second],
        spec,
        baseline.construction.rooms,
        baseline.construction.openings,
        baseline.width_mm,
        baseline.height_mm,
    )
    moved = next(asset for asset in result if asset.id == sofa.id)
    assert moved.position.x_mm == sofa.position.x_mm


def test_generated_scene_has_entry_door_floor_slab_and_applies_sofa_move():
    baseline = build_preview(ProjectSpec(source_text="90平方米住宅", project_context=ProjectContext(area_min_m2=90)))
    sofa_before = next(asset for asset in baseline.render.assets if asset.category == "sofa")
    spec = ProjectSpec(
        source_text="增加入户大门，把客厅沙发向右移动500毫米",
        project_context=ProjectContext(area_min_m2=90),
        object_intents=[
            ObjectIntent(category="entry_door", parameters={"action": "add", "width_mm": 1100, "height_mm": 2200}),
            ObjectIntent(category="sofa", room_name="客厅", parameters={"action": "move", "dx_mm": 500, "rotation_deg": 90}),
        ],
    )

    preview = build_preview(spec)
    entry = next(opening for opening in preview.construction.openings if opening.is_entry)
    sofa_after = next(asset for asset in preview.render.assets if asset.category == "sofa")

    assert entry.host_wall_id
    assert (entry.width_mm, entry.height_mm) == (1100, 2200)
    assert preview.render.floor_slabs[0].finish_material_id == "mat_oak"
    assert sofa_after.position.x_mm == sofa_before.position.x_mm + 500
    assert sofa_after.rotation_deg == 90


def test_case_catalog_asset_uses_requested_dimensions_and_coordinates():
    spec = ProjectSpec(
        source_text="按案例软装尺寸增加餐桌",
        project_context=ProjectContext(area_min_m2=90),
        object_intents=[
            ObjectIntent(
                category="dining_table",
                parameters={
                    "action": "add",
                    "catalog_id": "dining_table_case_8",
                    "x_mm": 6_200,
                    "y_mm": 3_800,
                    "width_mm": 2_500,
                    "depth_mm": 1_000,
                    "height_mm": 750,
                },
            )
        ],
    )

    asset = next(
        item for item in build_preview(spec).render.assets
        if item.catalog_id == "dining_table_case_8"
    )

    assert (asset.position.x_mm, asset.position.y_mm) == (6_200, 3_800)
    assert (asset.width_mm, asset.depth_mm, asset.height_mm) == (2_500, 1_000, 750)
    assert asset.provenance == "user_selected"


def test_model_style_chinese_intents_are_normalized_and_deduplicated():
    spec = ProjectSpec(
        source_text="按坐标增加两件案例沙发",
        project_context=ProjectContext(area_min_m2=90),
        object_intents=[
            ObjectIntent(
                category="沙发",
                room_name="客厅",
                parameters={
                    "x_mm": 4_000,
                    "y_mm": 3_000,
                    "length_mm": 2_800,
                    "width_mm": 1_120,
                    "height_mm": 580,
                },
            ),
            ObjectIntent(
                category="sofa",
                room_name="客厅",
                parameters={
                    "action": "add",
                    "x_mm": 4_000,
                    "y_mm": 3_000,
                    "width_mm": 2_800,
                    "depth_mm": 1_120,
                    "catalog_id": "sofa_case_modular_2800",
                },
            ),
        ],
    )

    matching = [
        asset for asset in build_preview(spec).render.assets
        if asset.category == "sofa" and asset.position.x_mm == 4_000
        and asset.position.y_mm == 3_000
    ]

    assert len(matching) == 1
    assert matching[0].catalog_id == "sofa_case_modular_2800"
    assert (matching[0].width_mm, matching[0].depth_mm) == (2_800, 1_120)


def test_case_camera_targets_selected_sofa_front_and_master_bed():
    assets = [
        RenderAsset(
            id="placeholder",
            catalog_id="sofa_3seat_modern",
            label="占位沙发",
            category="sofa",
            position=Point2D(x_mm=4_000, y_mm=4_000),
            width_mm=2_400,
            depth_mm=920,
            height_mm=780,
            material_id="mat_linen_green",
        ),
        RenderAsset(
            id="case_sofa",
            catalog_id="sofa_case_modular_2800",
            label="案例沙发",
            category="sofa",
            position=Point2D(x_mm=16_000, y_mm=9_000),
            width_mm=2_800,
            depth_mm=1_120,
            height_mm=580,
            rotation_deg=90,
            material_id="mat_linen_warm",
            provenance="user_selected",
        ),
        RenderAsset(
            id="case_bed",
            catalog_id="bed_case_master_2300",
            label="案例主卧床",
            category="bed",
            position=Point2D(x_mm=7_000, y_mm=5_500),
            width_mm=2_300,
            depth_mm=2_200,
            height_mm=1_150,
            material_id="mat_linen_warm",
            room_name="主卧",
            provenance="user_selected",
        ),
    ]

    views = _camera_views(22_000, 20_000, assets, [])

    assert (views[0].target.x_mm, views[0].target.z_mm) == (16_000, 9_000)
    assert views[0].position.x_mm < views[0].target.x_mm
    assert (views[1].target.x_mm, views[1].target.z_mm) == (7_000, 5_500)


def test_case_floor_zones_are_explicit_and_keep_reference_provenance():
    spec = ProjectSpec(
        source_text="案例家具与地面",
        project_context=ProjectContext(area_min_m2=90),
        object_intents=[
            ObjectIntent(
                category="sofa",
                room_name="客厅",
                parameters={"action": "add", "x_mm": 8_000, "y_mm": 6_000},
            ),
            ObjectIntent(
                category="bed",
                room_name="主卧",
                parameters={"action": "add", "x_mm": 3_000, "y_mm": 3_000},
            ),
        ],
    )
    preview = build_preview(spec)
    zones = _render_floor_zones(preview.render.assets, preview.width_mm, preview.height_mm)

    assert {zone.material_id for zone in zones} >= {"mat_stone_light", "mat_herringbone"}
    assert all(zone.provenance == "case_reference" for zone in zones)


def test_chinese_move_with_target_coordinates_updates_exact_case_asset_once():
    sofa = RenderAsset(
        id="case_sofa",
        catalog_id="sofa_case_modular_2800",
        label="2800组合沙发（案例代用）",
        category="sofa",
        position=Point2D(x_mm=19_800, y_mm=9_500),
        width_mm=2_800,
        depth_mm=1_120,
        height_mm=580,
        rotation_deg=90,
        material_id="mat_linen_warm",
        room_name="客厅",
        provenance="user_selected",
        confidence=1.0,
    )
    spec = ProjectSpec(
        source_text="移动案例沙发",
        project_context=ProjectContext(area_min_m2=280),
        object_intents=[
            ObjectIntent(
                category="组合沙发",
                room_name="客厅",
                parameters={
                    "action": "移动",
                    "width_mm": 2_800,
                    "from_x_mm": 19_800,
                    "from_y_mm": 9_500,
                    "to_x_mm": 19_600,
                    "to_y_mm": 9_500,
                    "rotation_deg": 90,
                },
                source_text="把客厅的2800组合沙发移动到指定坐标",
            ),
            ObjectIntent(
                category="sofa",
                room_name="客厅",
                parameters={"x_mm": 19_800, "y_mm": 9_500},
                source_text="沙发",
            ),
        ],
    )

    moved = _apply_object_intents([sofa], spec, [], [], 25_000, 20_000)

    assert len(moved) == 1
    assert (moved[0].position.x_mm, moved[0].position.y_mm) == (19_600, 9_500)
    assert moved[0].rotation_deg == 90
