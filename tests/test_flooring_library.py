"""Static integrity tests for the CC0 flooring company sample library.

No browser, Blender or network is started here: the tests inspect the manifest,
the bundled 1k PBR maps on disk, and the workbench.js / blender_worker.py
integration points that consume them.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "src" / "residential_design"
MANIFEST_PATH = PKG / "data" / "flooring_library.json"
FLOORING_DIR = PKG / "web" / "assets" / "flooring"
WORKBENCH_PATH = PKG / "web" / "workbench.js"
WORKER_PATH = PKG / "blender_worker.py"
DOC_PATH = ROOT / "docs" / "assets" / "flooring-library.md"

MAP_KEYS = ["diff", "nor_gl", "rough", "arm"]
MAP_FILES = {"diff": "diff.jpg", "nor_gl": "nor_gl.jpg", "rough": "rough.jpg", "arm": "arm.jpg"}
ALLOWED_CATEGORIES = {"engineered_wood", "herringbone", "laminate", "porcelain", "stone", "microcement"}
BUDGET_BYTES = 20 * 1024 * 1024
MAX_SETS = 6
REQUIRED_IDS = {
    "floor_oak_natural_wide",
    "floor_herringbone_oak_smoked",
    "floor_walnut_dark",
    "floor_limestone_cream",
    "floor_terrazzo_warm",
    "floor_tile_microcement",
}
REQUIRED_FIELDS = [
    "id", "display_name", "category", "brand", "series", "sku", "color", "finish",
    "plank_size_mm", "pattern", "layout_direction", "roughness", "repeat", "textures",
    "resolution", "source", "license", "sha256", "size",
]


@pytest.fixture(scope="module")
def manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _jpeg_dimensions(data: bytes) -> tuple[int, int]:
    assert data[:2] == b"\xff\xd8", "not a JPEG (missing SOI)"
    index = 2
    while index < len(data):
        if data[index] != 0xFF:
            index += 1
            continue
        marker = data[index + 1]
        index += 2
        if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
            continue
        length = int.from_bytes(data[index:index + 2], "big")
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            height = int.from_bytes(data[index + 3:index + 5], "big")
            width = int.from_bytes(data[index + 5:index + 7], "big")
            return width, height
        index += length
    raise AssertionError("JPEG has no SOF marker")


def _js_block(source: str, marker: str) -> str:
    start = source.index(marker) + len(marker)
    depth = 1
    for position in range(start, len(source)):
        if source[position] == "{":
            depth += 1
        elif source[position] == "}":
            depth -= 1
            if depth == 0:
                return source[start:position]
    raise AssertionError(f"unbalanced JS block for {marker}")


def _js_library(source: str) -> dict[str, dict]:
    block = _js_block(source, "const FLOORING_LIBRARY = {")
    parsed = {}
    for match in re.finditer(r"(\w+):\s*\{(.*?)\n  \}", block, flags=re.S):
        item_id, body = match.group(1), match.group(2)
        entry = {}
        for key in ("tint",):
            hit = re.search(rf"{key}:\s*\"([^\"]+)\"", body)
            assert hit, f"{item_id}.{key} missing in workbench FLOORING_LIBRARY"
            entry[key] = hit.group(1)
        for key in ("roughness", "normalStrength", "clearcoat", "clearcoatRoughness", "envMapIntensity", "repeatM"):
            hit = re.search(rf"{key}:\s*([0-9.]+)", body)
            assert hit, f"{item_id}.{key} missing in workbench FLOORING_LIBRARY"
            entry[key] = float(hit.group(1))
        files = re.search(r"files:\s*\{([^}]*)\}", body)
        assert files, f"{item_id}.files missing in workbench FLOORING_LIBRARY"
        entry["files"] = dict(re.findall(r"(\w+):\s*\"([^\"]+)\"", files.group(1)))
        parsed[item_id] = entry
    return parsed


def _js_material_map(source: str) -> dict[str, dict]:
    block = _js_block(source, "const FLOORING_MATERIAL_MAP = {")
    parsed = {}
    for hit in re.finditer(r"(\w+):\s*\{\s*item:\s*\"([^\"]+)\"(?:,\s*tint:\s*\"([^\"]+)\")?\s*\}", block):
        entry = {"item": hit.group(2)}
        if hit.group(3):
            entry["tint"] = hit.group(3)
        parsed[hit.group(1)] = entry
    return parsed


def _worker_literal(name: str):
    tree = ast.parse(WORKER_PATH.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} literal not found in blender_worker.py")


def test_manifest_top_level_schema(manifest: dict) -> None:
    assert manifest["version"] == "0.4.0"
    assert manifest["license"] == "CC0-1.0"
    assert "Poly Haven" in manifest["source"]
    assert manifest["schema"] == "residential-design.flooring-library/1"
    items = manifest["items"]
    assert 4 <= len(items) <= MAX_SETS
    assert len(items) == manifest["item_count"]
    ids = [item["id"] for item in items]
    assert len(ids) == len(set(ids)), "duplicate flooring item ids"
    assert set(ids) >= REQUIRED_IDS
    assert set(manifest["direct_floor_ids"]) == set(ids)
    assert manifest["replacement_guide"] == "docs/assets/flooring-library.md"
    assert manifest["web_base"] == "/assets/assets/flooring"


def test_items_declare_complete_placeholder_metadata(manifest: dict) -> None:
    for item in manifest["items"]:
        missing = [field for field in REQUIRED_FIELDS if field not in item]
        assert not missing, f"{item['id']} missing fields {missing}"
        assert item["category"] in ALLOWED_CATEGORIES
        assert item["sample_only"] is True
        assert "示例" in item["brand"], "brand must be an explicit placeholder"
        assert item["sku"].startswith("SAMPLE-"), "SKU must not impersonate a real brand model"
        assert item["license"] == "CC0-1.0"
        assert item["display_name"] and item["color"] and item["finish"]
        assert item["pattern"] and item["layout_direction"]
        assert isinstance(item["plank_size_mm"], dict)
        assert {"length", "width", "thickness"} <= set(item["plank_size_mm"])
        assert 0.0 < item["roughness"] < 1.0
        assert 0.0 <= item["normal_strength"] <= 2.0
        assert 0.0 <= item["clearcoat"] <= 1.0
        assert item["repeat"]["tile_size_m"] > 0
        assert item["resolution"]["width"] == 1024 and item["resolution"]["height"] == 1024
        assert item["resolution"]["label"] == "1k"
        assert item["texture_source"].startswith("CC0-1.0 placeholder")
        assert item["brand_texture_status"] == "placeholder_pending_authorization"
        source = item["source"]
        assert source["provider"] == "Poly Haven"
        assert source["license"] == "CC0-1.0"
        assert source["license_url"] == "https://polyhaven.com/license"
        assert source["url"] == f"https://polyhaven.com/a/{source['asset_id']}"
        assert source["authors"], f"{item['id']} lacks Poly Haven author attribution"
        assert source["retrieved"] == "2026-12-22"
        assert item["texture_base"] == f"src/residential_design/web/assets/flooring/{item['id']}"


def test_every_texture_exists_matches_hash_size_and_is_1k(manifest: dict) -> None:
    for item in manifest["items"]:
        item_dir = FLOORING_DIR / item["id"]
        assert item_dir.is_dir(), f"missing texture folder for {item['id']}"
        on_disk = sorted(path.name for path in item_dir.iterdir() if path.is_file())
        assert on_disk == sorted(MAP_FILES.values()), f"unexpected files in {item_dir}: {on_disk}"
        digest_lines = []
        item_bytes = 0
        for key in MAP_KEYS:
            meta = item["textures"][key]
            path = ROOT / meta["path"]
            assert path.is_file(), f"missing map {meta['path']}"
            assert path.parent == item_dir
            assert path.name == MAP_FILES[key] == meta["file"]
            assert meta["web"] == f"/assets/assets/flooring/{item['id']}/{MAP_FILES[key]}"
            data = path.read_bytes()
            assert len(data) == meta["size"] == path.stat().st_size
            assert hashlib.sha256(data).hexdigest() == meta["sha256"]
            assert hashlib.md5(data).hexdigest() == meta["md5"]
            assert _jpeg_dimensions(data) == (1024, 1024)
            assert meta["width"] == 1024 and meta["height"] == 1024
            assert meta["channel"]
            item_bytes += len(data)
            digest_lines.append(f"{key}:{meta['sha256']}\n")
        assert item["size"] == item_bytes
        assert item["sha256"] == hashlib.sha256("".join(digest_lines).encode("ascii")).hexdigest()


def test_total_budget_and_no_orphan_folders(manifest: dict) -> None:
    total = sum(item["size"] for item in manifest["items"])
    assert total == manifest["total_size_bytes"]
    assert manifest["budget_bytes"] == BUDGET_BYTES
    assert total <= BUDGET_BYTES, f"flooring textures exceed 20MB budget: {total}"
    actual = sum(path.stat().st_size for path in FLOORING_DIR.rglob("*") if path.is_file())
    assert actual == total
    folders = sorted(path.name for path in FLOORING_DIR.iterdir() if path.is_dir())
    assert folders == sorted(item["id"] for item in manifest["items"])
    assert all(path.suffix.lower() == ".jpg" for path in FLOORING_DIR.rglob("*") if path.is_file())


def test_library_covers_wood_herringbone_and_three_wet_area_classes(manifest: dict) -> None:
    items = manifest["items"]
    categories = {item["category"] for item in items}
    assert {"engineered_wood", "herringbone"} <= categories
    assert any(item["pattern"] == "herringbone" for item in items)
    assert any(item["pattern"] == "straight_plank" for item in items)
    wet_area = {"porcelain", "stone", "microcement"}
    assert wet_area <= categories, f"kitchen/bath finishes missing: {wet_area - categories}"
    assert sum(1 for item in items if item["category"] in wet_area) >= 3
    # Real PBR maps, not procedural-only placeholders: every item has normal + roughness.
    assert all(item["textures"]["nor_gl"]["file"] == "nor_gl.jpg" for item in items)
    assert all(item["textures"]["rough"]["file"] == "rough.jpg" for item in items)


def test_brand_references_are_spec_only_placeholders(manifest: dict) -> None:
    refs = manifest["brand_references"]
    assert len(refs) == 7
    models = {ref["model"] for ref in refs}
    assert {
        "WEQ9955Y-CD", "WHQ8164L-CD", "EAL5074L-CD", "WFQ9668L-CD",
        "温馨 手作系列", "臻境3号", "阿维尼翁之曲 SFR06",
    } <= models
    by_id = {ref["ref_id"]: ref for ref in refs}
    for ref in refs:
        assert ref["brand"] in {"圣象", "大自然", "德尔"}
        assert ref["url"].startswith("https://")
        assert "CC0 placeholder" in ref["texture_source"]
        assert ref["texture_status"] == "品牌样本贴图待授权替换"
        assert ref["asset_status"] == "spec_reference_only"
        assert set(ref["size_mm"]) == {"length", "width", "thickness"}
    assert "未下载或使用任何品牌图片" in manifest["brand_reference_policy"]
    # Spot-check the official specs supplied by the lead.
    assert by_id["powerdekor-WEQ9955Y-CD"]["size_mm"] == {"length": 910, "width": 125, "thickness": 12}
    assert by_id["powerdekor-WEQ9955Y-CD"]["veneer_mm"] == 0.6
    assert by_id["powerdekor-WEQ9955Y-CD"]["species"] == "白蜡木"
    assert by_id["powerdekor-WHQ8164L-CD"]["size_mm"] == {"length": 499, "width": 288, "thickness": 15}
    assert by_id["powerdekor-EAL5074L-CD"]["size_mm"] == {"length": 1223, "width": 195, "thickness": 15}
    assert by_id["powerdekor-WFQ9668L-CD"]["size_mm"] == {"length": 1210, "width": 165, "thickness": 15}
    assert by_id["nature-3739"]["size_mm"] == {"length": 910, "width": 153, "thickness": 18}
    assert by_id["der-272"]["size_mm"] == {"length": 910, "width": 124, "thickness": 18}
    assert by_id["der-SFR06"]["size_mm"] == {"length": 900, "width": 116, "thickness": 18}
    for item in manifest["items"]:
        for link in item["brand_reference"]:
            assert link["ref_id"] in by_id
            assert link["match"] and link["note"]
            assert by_id[link["ref_id"]]["asset_status"] == "spec_reference_only"
        if item["id"] == "floor_oak_natural_wide":
            assert any(link["match"] == "closest_wide_plank_spec" for link in item["brand_reference"])


def test_workbench_loads_local_pbr_maps_with_procedural_fallback(manifest: dict) -> None:
    source = WORKBENCH_PATH.read_text(encoding="utf-8")
    for token in (
        "flooring_library.json", "FLOORING_TEXTURE_BASE = \"/assets/assets/flooring\"",
        "new THREE.TextureLoader()", "THREE.SRGBColorSpace", "THREE.NoColorSpace",
        "THREE.RepeatWrapping", "anisotropy", "rd:flooring-status",
        "makeFloorMaterial", "makeFlooringMaterial", "refreshFlooringMaterials",
        "proceduralFloorFallback", "plankTexture()", "material.roughnessMap", "material.normalMap",
    ):
        assert token in source, f"workbench.js lacks {token}"
    # Loaded maps drive map/normal/roughness, and failures keep the procedural fallback.
    assert "material.map = texture;" in source
    assert "material.bumpMap = null;" in source
    assert "entry.state = \"failed\";" in source
    # Floor surfaces (slab finish + finish zones) both resolve the library.
    slab = source[source.index("addFloorSlab(slab) {"):source.index("addFloorZone(zone) {")]
    zone = source[source.index("addFloorZone(zone) {"):source.index("addWall(wall) {")]
    assert "makeFloorMaterial(finishId" in slab
    assert "resolveFlooring(zone.material_id)" in zone and "makeFloorMaterial(zone.material_id" in zone
    assert "catalog_material" not in slab
    # JS mirror stays in sync with the manifest.
    js_items = _js_library(source)
    assert set(js_items) == {item["id"] for item in manifest["items"]}
    for item in manifest["items"]:
        entry = js_items[item["id"]]
        assert entry["tint"] == item["tint"], f"{item['id']} tint drift"
        for js_key, manifest_key in (
            ("roughness", "roughness"), ("normalStrength", "normal_strength"), ("clearcoat", "clearcoat"),
            ("clearcoatRoughness", "clearcoat_roughness"), ("envMapIntensity", "env_map_intensity"),
        ):
            assert entry[js_key] == pytest.approx(item[manifest_key], abs=1e-6), f"{item['id']}.{js_key} drift"
        assert entry["repeatM"] == pytest.approx(item["repeat"]["tile_size_m"])
        assert entry["files"]["map"] == "diff.jpg"
        assert entry["files"]["normalMap"] == "nor_gl.jpg"
        assert entry["files"]["roughnessMap"] == "rough.jpg"
        assert entry["files"]["arm"] == "arm.jpg"
    js_map = _js_material_map(source)
    assert set(js_map) == set(manifest["material_map"])
    for material_id, mapped in manifest["material_map"].items():
        assert js_map[material_id]["item"] == mapped["item"]
        assert js_map[material_id].get("tint") == mapped.get("tint")


def test_blender_worker_wires_pbr_images_into_principled(manifest: dict) -> None:
    source = WORKER_PATH.read_text(encoding="utf-8")
    for token in (
        "bpy.data.images.load", "ShaderNodeTexImage", "ShaderNodeNormalMap", "ShaderNodeMapping",
        "\"Principled BSDF\"", "\"Non-Color\"", "\"sRGB\"", "apply_flooring_textures",
        "floor_slab_finish_material", "floor_zone_material", "wood_floor_material",
        "DESIGN_FLOORING_DIR", "image.pack()",
    ):
        assert token in source, f"blender_worker.py lacks {token}"
    assert "floor_slab_finish_material(finish_id, tone_hex=finish_tone)" in source
    assert "floor_zone_material(zone[\"material_id\"])" in source
    # Missing diffuse -> nothing rewired, procedural material remains.
    apply_block = source[source.index("def apply_flooring_textures("):source.index("def _flooring_fallback_material(")]
    assert "if not diffuse_path.is_file():\n        return False" in apply_block
    assert "links.new(rough_tex.outputs[\"Color\"], bsdf.inputs[\"Roughness\"])" in apply_block
    assert "links.new(normal_map.outputs[\"Normal\"], bsdf.inputs[\"Normal\"])" in apply_block
    assert "links.new(mix.outputs[\"Color\"], bsdf.inputs[\"Base Color\"])" in apply_block
    # AST parity with the manifest (no bpy import needed).
    worker_items = _worker_literal("FLOORING_LIBRARY")
    assert set(worker_items) == {item["id"] for item in manifest["items"]}
    for item in manifest["items"]:
        entry = worker_items[item["id"]]
        assert entry["tint"] == item["tint"]
        assert entry["repeat_m"] == pytest.approx(item["repeat"]["tile_size_m"])
        assert entry["roughness"] == pytest.approx(item["roughness"])
        assert entry["normal_strength"] == pytest.approx(item["normal_strength"])
        assert entry["clearcoat"] == pytest.approx(item["clearcoat"])
        for key in MAP_KEYS:
            assert entry["files"][key] == MAP_FILES[key]
            assert (FLOORING_DIR / item["id"] / entry["files"][key]).is_file()
    worker_map = _worker_literal("FLOORING_MATERIAL_MAP")
    assert set(worker_map) == set(manifest["material_map"])
    for material_id, mapped in manifest["material_map"].items():
        assert worker_map[material_id] == mapped["item"]
    assert _worker_literal("FLOORING_MATERIAL_TINTS") == {"mat_gray_oak": "#c4d8ec"}
    # Dedicated zone materials must not hijack catalog materials shared with furniture.
    assert "catalog_material(zone[" not in source


def test_docs_explain_samples_licence_and_replacement() -> None:
    doc = DOC_PATH.read_text(encoding="utf-8")
    for token in (
        "CC0-1.0", "Poly Haven", "flooring_library.json", "floor_tile_microcement",
        "替换", "layout_direction", "diff.jpg", "nor_gl.jpg", "rough.jpg", "arm.jpg",
        "WEQ9955Y-CD", "WHQ8164L-CD", "EAL5074L-CD", "WFQ9668L-CD", "SFR06", "臻境3号", "温馨 手作系列",
        "待授权", "test_flooring_library.py",
    ):
        assert token in doc, f"flooring-library.md lacks {token}"
