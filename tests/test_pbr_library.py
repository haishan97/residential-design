"""Static integrity tests for the furniture PBR texture registry.

Same discipline as ``test_flooring_library.py``: no browser, Blender or
network.  The tests pin together the manifest (``data/pbr_library.json``), the
bundled CC0 maps on disk, the mirrors in ``blender_worker.py`` and
``web/workbench.js``, the two wiring hooks and the license registry.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "src" / "residential_design"
MANIFEST_PATH = PKG / "data" / "pbr_library.json"
PBR_DIR = PKG / "web" / "assets" / "pbr"
FLOORING_DIR = PKG / "web" / "assets" / "flooring"
WORKBENCH_PATH = PKG / "web" / "workbench.js"
WORKER_PATH = PKG / "blender_worker.py"
LICENSES_PATH = PKG / "data" / "asset_licenses.json"

MAP_FILES = {"diff": "diff.jpg", "nor_gl": "nor_gl.jpg", "rough": "rough.jpg", "metal": "metal.jpg"}
BUDGET_BYTES = 12 * 1024 * 1024
AMBIENTCG_ASSETS = {"pbr_fabric_linen": "Fabric019", "pbr_leather_grain": "Leather037", "pbr_plaster_paint": "PaintedPlaster017", "pbr_metal_brushed": "Metal009"}


@pytest.fixture(scope="module")
def manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def workbench_source() -> str:
    return WORKBENCH_PATH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def worker_source() -> str:
    return WORKER_PATH.read_text(encoding="utf-8")


def _item_folder(item: dict) -> Path:
    texture_dir = item.get("texture_dir")
    if texture_dir:
        return (PBR_DIR / texture_dir).resolve()
    return PBR_DIR / item["__id"]


def _worker_literal(name: str):
    tree = ast.parse(WORKER_PATH.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} literal not found in blender_worker.py")


def _js_block(source: str, marker: str) -> str:
    start = source.index(marker)
    end = source.index("\n};", start)
    return source[start:end]


def _js_pbr_library(source: str) -> dict[str, dict]:
    block = _js_block(source, "const PBR_LIBRARY = {")
    parsed: dict[str, dict] = {}
    for item_id, body in re.findall(r"(pbr_\w+):\s*\{([^}]*)\}", block):
        entry: dict = {"dir": re.search(r'dir:\s*"([^"]+)"', body).group(1)}
        for key in ("repeatM", "roughness", "normalStrength"):
            hit = re.search(rf"{key}:\s*([0-9.]+)", body)
            assert hit, f"{item_id}.{key} missing in workbench PBR_LIBRARY"
            entry[key] = float(hit.group(1))
        hit = re.search(r"metallic:\s*([01])", body)
        assert hit, f"{item_id}.metallic missing in workbench PBR_LIBRARY"
        entry["metallic"] = int(hit.group(1))
        parsed[item_id] = entry
    return parsed


def _js_material_map(source: str, marker: str) -> dict[str, dict]:
    block = _js_block(source, marker)
    parsed = {}
    for hit in re.finditer(r"(\w+):\s*\{\s*item:\s*\"([^\"]+)\"(?:,\s*tint:\s*\"([^\"]+)\")?\s*\}", block):
        entry = {"item": hit.group(2)}
        if hit.group(3):
            entry["tint"] = hit.group(3)
        parsed[hit.group(1)] = entry
    return parsed


# --------------------------------------------------------------------------- manifest <-> disk


def test_every_item_has_required_maps_on_disk(manifest: dict) -> None:
    for item_id, item in manifest["items"].items():
        folder = _item_folder({**item, "__id": item_id})
        required = ["diff", "nor_gl", "rough"] + (["metal"] if item["metallic"] else [])
        for kind in required:
            path = folder / MAP_FILES[kind]
            assert path.is_file(), f"{item_id}: {kind} missing at {path}"
            record = item["textures"][kind]
            data = path.read_bytes()
            assert record["sha256"] == __import__("hashlib").sha256(data).hexdigest(), f"{item_id}.{kind} sha256 drift"
            assert record["size_bytes"] == len(data), f"{item_id}.{kind} size drift"
            assert min(record["resolution"]) >= 512, f"{item_id}.{kind} unexpectedly small"


def test_optional_maps_are_not_required(manifest: dict) -> None:
    for item_id, item in manifest["items"].items():
        if item["metallic"]:
            continue
        folder = _item_folder({**item, "__id": item_id})
        assert not (folder / MAP_FILES["metal"]).exists() or item["textures"].get("metal")


def test_pbr_folder_stays_within_budget() -> None:
    total = sum(path.stat().st_size for path in PBR_DIR.rglob("*.jpg"))
    assert total <= BUDGET_BYTES, f"{total / 1e6:.1f} MB of bundled maps exceeds the {BUDGET_BYTES // 1024 // 1024} MB budget"


def test_license_registry_covers_the_new_sets(manifest: dict) -> None:
    licenses = json.loads(LICENSES_PATH.read_text(encoding="utf-8"))
    for item_id, asset_id in AMBIENTCG_ASSETS.items():
        entry = licenses["assets"].get(item_id)
        assert entry, f"{item_id} is not registered in asset_licenses.json"
        assert entry["license"] == "CC0-1.0" and entry["source"] == "ambientCG"
        assert entry["commercial_use"] and entry["redistributable"]
        assert asset_id in entry["attribution"]
        assert manifest["items"][item_id]["asset_id"] == asset_id


# --------------------------------------------------------------------------- mirrors


def test_worker_mirror_matches_manifest(manifest: dict) -> None:
    library = _worker_literal("PBR_LIBRARY")
    assert set(library) == set(manifest["items"])
    for item_id, item in manifest["items"].items():
        mirror = library[item_id]
        assert mirror["texture_dir"] == item["texture_dir"]
        assert mirror["repeat_m"] == pytest.approx(item["repeat_m"])
        assert mirror["normal_strength"] == pytest.approx(item["normal_strength"])
        assert mirror["metallic"] == item["metallic"]
    assert _worker_literal("PBR_MATERIAL_MAP") == manifest["material_map"]


def test_workbench_mirror_matches_manifest(manifest: dict) -> None:
    source = WORKBENCH_PATH.read_text(encoding="utf-8")
    library = _js_pbr_library(source)
    assert set(library) == set(manifest["items"])
    for item_id, item in manifest["items"].items():
        mirror = library[item_id]
        assert mirror["dir"] == (item["texture_dir"] or item_id)
        assert mirror["repeatM"] == pytest.approx(item["repeat_m"])
        assert mirror["roughness"] == pytest.approx(item["roughness"])
        assert mirror["normalStrength"] == pytest.approx(item["normal_strength"])
        assert mirror["metallic"] == item["metallic"]
    assert _js_material_map(source, "const PBR_MATERIAL_MAP = {") == manifest["material_map"]


def test_material_map_ids_exist_in_both_renderers(manifest: dict, worker_source: str, workbench_source: str) -> None:
    for material_id, mapping in manifest["material_map"].items():
        assert mapping["item"] in manifest["items"], f"{material_id} points at an unknown PBR item"
        if material_id.startswith("__"):
            assert material_id in workbench_source, f"{material_id} missing from workbench.js accents"
        else:
            assert material_id in worker_source, f"{material_id} missing from blender_worker MATERIAL_PRESETS"
            assert material_id in workbench_source, f"{material_id} missing from workbench.js MATERIAL_LIBRARY"


# --------------------------------------------------------------------------- wiring


def test_both_renderers_wire_the_library(worker_source: str, workbench_source: str) -> None:
    assert "apply_furniture_pbr(mat, identifier)" in worker_source, "catalog_material must upgrade with the PBR maps"
    assert "makeFurniturePbrMaterial(id, opts)" in workbench_source, "makeMaterial must try the PBR path first"
    assert "PBR_MATERIAL_MAP[id]" in workbench_source
