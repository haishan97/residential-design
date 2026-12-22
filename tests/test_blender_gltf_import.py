from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "src" / "residential_design" / "blender_worker.py"
WORKBENCH = ROOT / "src" / "residential_design" / "web" / "workbench.js"
MODELS = ROOT / "src" / "residential_design" / "web" / "assets" / "models"


def _bindings() -> dict:
    tree = ast.parse(WORKER.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "MODEL_GLTF_BINDINGS" for target in node.targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError("MODEL_GLTF_BINDINGS not found")


def test_blender_gltf_bindings_match_bundled_models_and_workbench_rotation():
    bindings = _bindings()
    assert set(bindings) == {"lounge_chair", "dining_chair_case", "coffee_table_stone", "tv_cabinet_1800"}
    workbench = WORKBENCH.read_text(encoding="utf-8")
    for catalog_id, (model_id, mode, dims, yaw) in bindings.items():
        assert (MODELS / model_id / f"{model_id}_1k.gltf").is_file(), model_id
        assert mode in {"stretch", "width"}
        assert len(dims) == 3 and all(value > 0 for value in dims)
        # Same scan and yaw as the WebGL workbench binding for this catalog id.
        block = workbench[workbench.index(f"{catalog_id}: {{") :]
        block = block[: block.index("\n  },")]
        assert f'model_id: "{model_id}"' in block, catalog_id
        assert f"rotation_offset_deg: {int(yaw)}" in block, catalog_id


def test_blender_asset_uses_gltf_first_with_procedural_fallback():
    source = WORKER.read_text(encoding="utf-8")
    add_asset = source[source.index("def add_asset(asset, collection):") : source.index("def mm_or(")]
    gltf_call = add_asset.index("try_add_gltf_asset(asset, collection)")
    procedural = add_asset.index('category = asset["category"]')
    assert gltf_call < procedural
    assert "if gltf_root is not None:\n            return gltf_root" in add_asset
    importer = source[source.index("def _place_gltf(") : source.index("def add_asset(")]
    assert "bpy.ops.import_scene.gltf(filepath=str(gltf))" in importer
    # Rotate (upright + binding yaw) BEFORE measuring the bounding box, then fit.
    assert importer.index("align @ upright @ obj.matrix_world") < importer.index("_gltf_world_bounds(imported)")
    assert importer.index("_gltf_world_bounds(imported)") < importer.index("local = translate @ scale")
    assert "except Exception as exc:" in importer and "return None" in importer
    assert 'DESIGN_MODEL_DIR' in source


def test_blender_gltf_import_packs_images_and_keeps_root_contract():
    source = WORKER.read_text(encoding="utf-8")
    importer = source[source.index("def _place_gltf(") : source.index("def add_asset(")]
    assert 'root = bpy.data.objects.new(label, None)' in importer
    assert 'root.location = tuple(location)' in importer
    assert 'root.rotation_euler[1] = rotation_y' in importer
    assert 'obj["asset_source"] = "gltf"' in importer
    assert 'obj["model_id"] = model_id' in importer
    assert "image.pack()" in importer
    assert not re.search(r"https?://", importer)


def test_sofa_vignette_prefers_the_same_cc0_scans_as_the_workbench():
    source = WORKER.read_text(encoding="utf-8")
    block = source[source.index("VIGNETTE_GLTF_BINDINGS = {") : source.index("def try_add_gltf_vignette(")]
    assert '"side_table": ("side_table_01", "native", None)' in block
    assert '"potted_plant": ("potted_plant_04", "height", (0.34, 0.34, 0.34))' in block
    workbench = WORKBENCH.read_text(encoding="utf-8")
    assert 'model_id: "side_table_01"' in workbench and "scale: 1.0" in workbench
    assert 'model_id: "potted_plant_04"' in workbench and "height_mm: 340" in workbench
    vignette = source[source.index("def try_add_gltf_vignette(") : source.index("def add_asset(")]
    assert 'mode == "native"' in source and 'elif mode == "height"' in source
    assert "if plant_root is None:\n        _remove_tree(table_root)\n        return None" in vignette
    body = source[source.index("def add_side_table_vignette(") : source.index("def add_decorations(")]
    assert body.index("try_add_gltf_vignette(") < body.index('oak = catalog_material("mat_oak")')
    assert "if gltf_parts is not None:\n        return gltf_parts" in body
    # The procedural haworthia remains as the fallback branch.
    assert "Side table haworthia" in body


def test_pendant_fixture_uses_the_workbench_cc0_lamp_with_fallback():
    source = WORKER.read_text(encoding="utf-8")
    ceiling = source[source.index("def add_ceiling_system(") : source.index("def add_lighting(")]
    assert 'if fixture.get("kind") == "pendant":' in ceiling
    assert '"modern_ceiling_lamp_01", mode="height", dims=(0.4316, 0.4316, 0.82)' in ceiling
    assert "location=(x, y + 0.045 - 0.82, z)" in ceiling
    assert '_set_material_emission("modern_ceiling_globe", (1.0, 0.70, 0.42), 2.4 if enabled else 0.0)' in ceiling
    assert "fixtures.append(lamp)\n                continue" in ceiling
    # Fallback: the procedural lens/rim is still created when the import fails.
    assert "bpy.ops.mesh.primitive_cylinder_add(" in ceiling
    assert "def _set_material_emission(prefix, color, strength):" in source
    workbench = WORKBENCH.read_text(encoding="utf-8")
    assert 'model_id: "modern_ceiling_lamp_01"' in workbench
    assert "height_mm: 820" in workbench and 'anchor: "top"' in workbench
    assert "modern_ceiling_globe" in workbench


def test_blender_real_product_bindings_read_manifest_and_fail_closed():
    source = WORKER.read_text(encoding="utf-8")
    block = source[
        source.index("def real_product_bindings():") : source.index("def _real_product_binding(asset):")
    ]
    assert 'models.parent / "real_products"' in block
    assert 'models.parents[2] / "data" / "real_product_library.json"' in block
    for needle in (
        'gate.get("eligible") is True',
        'entry.get("status") != "approved"',
        'entry.get("review_status") != "approved"',
        'entry.get("authorization_status") == "revoked"',
        'entry.get("revocation") is not None',
        'prefix = "/assets/assets/real_products/"',
        "bind_catalog_ids",
        "bind_categories",
        "rotation_offset_deg",
    ):
        assert needle in block, needle
    # Any manifest/parse failure disables the optional path and keeps the render alive.
    assert "except Exception as exc:" in block and "bindings = {}" in block
    # The real-product binding takes precedence over the bundled CC0 binding,
    # and the worker passes the manifest web path into the glTF importer.
    add_asset = source[source.index("def add_asset(asset, collection):") : source.index("def mm_or(")]
    assert "_real_product_binding(asset) is not None" in add_asset
    try_add = source[
        source.index("def try_add_gltf_asset(asset, collection):") : source.index("def add_asset(asset, collection):")
    ]
    assert try_add.index("_real_product_binding(asset)") < try_add.index("MODEL_GLTF_BINDINGS.get(catalog_id)")
    assert 'gltf_path=real_binding["path"]' in try_add
    assert 'y_offset=real_binding["y_offset"]' in try_add
    place = source[source.index("def _place_gltf(") : source.index("def add_asset(")]
    assert "gltf_path=None, y_offset=0.0" in place
    assert "y_offset - low.y * sy" in place

def test_blender_runtime_procedural_bindings_fail_closed_and_match_workbench():
    source = WORKER.read_text(encoding="utf-8")
    block = source[
        source.index("def runtime_procedural_bindings():") : source.index("def _procedural_binding(asset):")
    ]
    for needle in (
        'spec.get("kind") != "llm-procedural"',
        "model_root not in model_path.parents",
        'spec.get("bind_catalog_ids")',
        '"mode": "contain"',
        'bindings.setdefault(catalog_id, base)',
        "except Exception as exc:",
        "bindings = {}",
    ):
        assert needle in block, needle
    for catalog_id in ("sofa_3seat_modern", "bed_queen_soft", "dining_table_6", "tv_cabinet_1800"):
        assert f'"{catalog_id}"' in source, catalog_id
    importer = source[source.index("def _place_gltf(") : source.index("def add_asset(")]
    assert 'elif mode == "contain":' in importer
    assert "min(target_w / size.x, target_h / size.y, target_d / size.z)" in importer
    try_add = source[
        source.index("def try_add_gltf_asset(asset, collection):") : source.index("def add_asset(asset, collection):")
    ]
    assert try_add.index("_real_product_binding(asset)") < try_add.index("_procedural_binding(asset)")
    assert try_add.index("_procedural_binding(asset)") < try_add.index("MODEL_GLTF_BINDINGS.get(catalog_id)")
    assert 'gltf_path=procedural_binding["path"]' in try_add
    add_asset = source[source.index("def add_asset(asset, collection):") : source.index("def mm_or(")]
    assert "_procedural_binding(asset) is not None" in add_asset
    assert "try_add_gltf_asset(asset, collection)" in add_asset
    main = source[source.index("def main(input_path, blend_path, image_path):") :]
    assert 'preview.get("runtime_assets")' in main
    blender = (ROOT / "src" / "residential_design" / "blender.py").read_text(encoding="utf-8")
    assert 'payload["runtime_assets"] = {' in blender
    assert '"procedural_model_root": str(model_root)' in blender
    assert 'settings.user_asset_path.expanduser().resolve().parent / "procedural_models"' in blender

