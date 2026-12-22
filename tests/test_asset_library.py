from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "src" / "residential_design" / "web"
MANIFEST_PATH = ROOT / "src" / "residential_design" / "data" / "model_library.json"


def _manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def test_model_library_is_cc0_bounded_and_fully_present():
    manifest = _manifest()
    models = manifest["models"]
    assert manifest["model_count"] == len(models) == 7
    assert manifest["source"]["license"] == "CC0-1.0"
    assert manifest["total_bytes"] <= 20 * 1024 * 1024
    assert manifest["total_triangles"] <= 100_000

    counted_files = 0
    counted_bytes = 0
    counted_triangles = 0
    for model_id, model in models.items():
        assert model["license"] == "CC0-1.0", model_id
        assert model["source"] == "Poly Haven", model_id
        assert model["source_url"].startswith("https://polyhaven.com/a/"), model_id
        assert model["format"] == "gltf" and model["resolution"] == "1k"
        assert model["extensions_required"] == []
        counted_bytes += model["total_bytes"]
        counted_triangles += model["triangles"]
        model_dir = WEB / "assets" / "models" / model_id
        assert (WEB / model["entry"]).is_file(), model["entry"]
        for entry in model["files"]:
            file_path = model_dir / entry["path"]
            assert file_path.is_file(), file_path
            raw = file_path.read_bytes()
            assert len(raw) == entry["size_bytes"], file_path
            assert entry["verified"] is True, file_path
            assert hashlib.md5(raw).hexdigest() == entry["md5"], file_path
            assert hashlib.sha256(raw).hexdigest() == entry["sha256"], file_path
            counted_files += 1

    assert counted_files == manifest["total_files"] == 38
    assert counted_bytes == manifest["total_bytes"]
    assert counted_triangles == manifest["total_triangles"]


def test_gltf_loader_is_local_and_only_imports_three_and_relative_modules():
    loader = (WEB / "vendor" / "GLTFLoader.js").read_text(encoding="utf-8")
    utils = (WEB / "vendor" / "BufferGeometryUtils.js").read_text(encoding="utf-8")
    imports = re.findall(r"^\s*(?:import|export)\s+[^;]*?from\s+['\"]([^'\"]+)['\"]", loader, re.M)
    assert "three" in imports
    assert "./BufferGeometryUtils.js" in imports
    assert all(spec in {"three", "./BufferGeometryUtils.js"} for spec in imports), imports
    assert all(not spec.startswith(("http://", "https://")) for spec in imports), imports
    assert "from 'three'" in utils


def test_workbench_exposes_hybrid_gltf_pipeline_and_fallback_contract():
    source = (WEB / "workbench.js").read_text(encoding="utf-8")
    for token in (
        'from "/assets/vendor/GLTFLoader.js"',
        "const MODEL_LIBRARY = {",
        'const MODEL_STATUS_EVENT = "rd:assets-status";',
        "window.__rdWorkbench = this",
        "loadModelTemplate(modelId, sourceUrl)",
        "installModelRequest(request, templateInfo, generation)",
        'dataset.assetsSource = "procedural"',
        'deriveModelSource',
        "modelGeneration",
    ):
        assert token in source, token
    for mapping in (
        "mid_century_lounge_chair",
        "modern_arm_chair_01",
        "modern_coffee_table_01",
        "modern_wooden_cabinet",
        "modern_ceiling_lamp_01",
        "side_table_01",
        "potted_plant_04",
    ):
        assert mapping in source, mapping
    # Procedural fallbacks for the main sofa must remain in the bundle.
    assert "Sofa upholstered base" in source
    assert "Bed upholstered base" in source
    assert "buildSideTableFallback" in source and "buildPottedPlantFallback" in source
    # Shared procedural geometry must never be disposed when a GLTF replaces
    # a sibling instance.
    assert "geometry.userData.shared = true" in source
    assert "!child.geometry.userData?.shared" in source


def test_asset_licensing_and_third_party_notices_cover_polyhaven_and_three():
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    for model_id in _manifest()["models"]:
        assert model_id in notices, model_id
    assert "Poly Haven" in notices and "CC0" in notices
    assert "GLTFLoader" in notices and "BufferGeometryUtils" in notices
    readme = ROOT / "docs" / "assets" / "README.md"
    assert readme.is_file()
    text = readme.read_text(encoding="utf-8")
    assert "Poly Haven" in text and "CC0" in text and "hybrid" in text.lower()
