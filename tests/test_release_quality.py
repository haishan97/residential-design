"""Release quality gate for Residential Design (offline, no network).

These tests are the pytest-level counterpart of ``scripts/qa_smoke.py``:
the geometry / catalog / camera / furniture audits are imported from the
smoke script so HTTP checks and offline checks apply exactly the same rules.

Scope
-----
* generated previews for 90㎡ / 128㎡ / 160㎡ representative projects:
  wall topology, exterior/interior classification, rooms, openings,
  furniture-vs-wall and furniture-vs-door clearance, cameras, palette;
* asset catalog palette and material pipeline sync (catalog ↔ Blender ↔ WebGL);
* static web assets, DOM-id contract and module imports;
* required documentation (development manual, product docs);
* importable External agent package: artifact signature, embedded prompt/version.

The gate is strictly read-only: it never edits product code, data or build
outputs. Failures here are release blockers owned by the relevant domain lead.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

from residential_design.catalog import load_asset_catalog
from residential_design.models import ProjectContext, ProjectSpec
from residential_design.preview import build_preview

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "src" / "residential_design" / "web"
DATA = ROOT / "src" / "residential_design" / "data"


def _load_qa_smoke():
    module_name = "qa_smoke_release"
    spec = importlib.util.spec_from_file_location(module_name, ROOT / "scripts" / "qa_smoke.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


qa = _load_qa_smoke()


# ---------------------------------------------------------------------------
# Fixtures: representative generated projects (deterministic, no network)
# ---------------------------------------------------------------------------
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


@pytest.fixture(scope="module")
def catalog() -> dict:
    return load_asset_catalog()


@pytest.fixture(scope="module")
def payloads() -> dict[str, dict]:
    cases = {90: 1, 128: 2, 160: 3}
    return {
        f"{area}m2": build_preview(_spec(area, bathrooms)).model_dump(mode="json")
        for area, bathrooms in cases.items()
    }


def _checks(payload: dict, catalog: dict) -> dict[str, object]:
    metrics: dict[str, object] = {}
    return {check.name: check for check in qa.audit_preview(payload, catalog, metrics)}


def _assert_pass(checks: dict[str, object], names: list[str], context: str = "") -> None:
    failures = []
    for name in names:
        check = checks.get(name)
        if check is None:
            failures.append(f"{name}: 检查项缺失")
        elif check.status != "PASS":
            failures.append(f"{name}: {check.status} — {check.detail}")
    assert not failures, (f"[{context}] " if context else "") + "\n".join(failures)


# ---------------------------------------------------------------------------
# 1. Wall topology
# ---------------------------------------------------------------------------
WALL_CHECKS = [
    "walls.present",
    "walls.count_reasonable",
    "walls.no_zero_length",
    "walls.no_duplicates",
    "walls.no_collinear_overlap",
    "walls.no_interior_crossing",
    "walls.connected",
    "walls.no_dangling_endpoints",
    "walls.widths_reasonable",
    "walls.renderable_majority",
    "topology.audit_fields",
]


def test_preview_walls_have_no_zero_length_duplicates_or_overlaps(payloads, catalog):
    for label, payload in payloads.items():
        checks = _checks(payload, catalog)
        _assert_pass(checks, WALL_CHECKS, label)
        analysis = qa.analyze_walls(payload["construction"]["walls"])
        assert analysis["count"] > 0
        assert analysis["min_length_mm"] >= 100, f"{label}: 存在过短墙段 {analysis['min_length_mm']}mm"


def test_preview_walls_are_classified_exterior_and_interior_consistently(payloads, catalog):
    for label, payload in payloads.items():
        construction = payload["construction"]
        walls = construction["walls"]
        roles = qa.geometric_wall_roles(construction["rooms"], walls)
        counts = {role: list(roles.values()).count(role) for role in set(roles.values())}
        assert counts.get("exterior", 0) >= qa.EXTERIOR_MIN_COUNT, f"{label}: 几何外墙过少 {counts}"
        assert counts.get("interior", 0) >= qa.INTERIOR_MIN_COUNT, f"{label}: 几何内墙过少 {counts}"
        assert counts.get("stray", 0) == 0, f"{label}: 存在游离墙 {counts}"

        checks = _checks(payload, catalog)
        _assert_pass(checks, ["walls.classification_present", "walls.classification_matches_geometry", "walls.exterior_interior_counts"], label)

        widths_by_role: dict[str, set[float]] = {"exterior": set(), "interior": set()}
        for wall in walls:
            wall_id = wall["id"]
            role = roles[wall_id]
            widths_by_role[role].add(float(wall["width_mm"]))
            if "is_exterior" in wall:
                assert bool(wall["is_exterior"]) == (role == "exterior"), f"{label}: {wall_id} is_exterior 与几何不一致"
            if wall.get("thickness_mm") is not None:
                assert wall["thickness_mm"] == wall["width_mm"], f"{label}: {wall_id} thickness_mm 与 width_mm 不一致"
        # Exterior envelope walls must be at least as thick as interior partitions.
        assert max(widths_by_role["exterior"]) >= max(widths_by_role["interior"]), (
            f"{label}: 外墙厚度 {widths_by_role['exterior']} 不应薄于内墙 {widths_by_role['interior']}"
        )
        assert min(widths_by_role["exterior"]) >= 100, f"{label}: 外墙厚度过薄 {widths_by_role['exterior']}"


# ---------------------------------------------------------------------------
# 2. Rooms / openings
# ---------------------------------------------------------------------------
ROOM_CHECKS = [
    "rooms.count_reasonable",
    "rooms.boundary_valid",
    "rooms.no_overlap",
    "rooms.required_types",
    "rooms.coverage_reasonable",
    "rooms.render_matches_construction",
]
OPENING_CHECKS = [
    "openings.count_reasonable",
    "openings.dimensions_valid",
    "openings.host_wall_valid",
    "openings.on_host_wall",
    "openings.no_host_conflict",
    "openings.validation_status",
]


def test_preview_rooms_are_valid_non_overlapping_and_complete(payloads, catalog):
    for label, payload in payloads.items():
        checks = _checks(payload, catalog)
        _assert_pass(checks, ROOM_CHECKS, label)
        rooms = payload["construction"]["rooms"]
        types = {room["type"] for room in rooms}
        assert {"living_room", "kitchen", "bedroom"} <= types
        assert "bathroom" in types, f"{label}: 请求了卫生间但预览缺少 bathroom 房间"


def test_preview_openings_are_hosted_and_clear_of_each_other(payloads, catalog):
    for label, payload in payloads.items():
        checks = _checks(payload, catalog)
        _assert_pass(checks, OPENING_CHECKS, label)
        openings = payload["construction"]["openings"]
        kinds = {opening["kind"] for opening in openings}
        assert {"door", "window"} <= kinds, f"{label}: 门窗类型不完整 {kinds}"
        assert any(opening.get("is_entry") for opening in openings), f"{label}: 缺少入户门"


# ---------------------------------------------------------------------------
# 3. Furniture clearance (walls and door approach zones)
# ---------------------------------------------------------------------------
def test_floor_furniture_does_not_penetrate_wall_solids(payloads, catalog):
    for label, payload in payloads.items():
        checks = _checks(payload, catalog)
        _assert_pass(checks, ["furniture.no_wall_penetration"], label)
        clearance = qa.analyze_furniture_clearance(payload)
        assert clearance["floor_assets_checked"] >= 6, f"{label}: 受检落地家具过少"
        assert not clearance["wall_conflicts"], f"{label}: {clearance['wall_conflicts']}"


def test_floor_furniture_keeps_door_approach_zones_clear(payloads, catalog):
    for label, payload in payloads.items():
        checks = _checks(payload, catalog)
        _assert_pass(checks, ["furniture.no_door_blocking"], label)
        minor = checks["furniture.door_clearance_minor"]
        assert minor.status in {"PASS", "WARN"}, f"{label}: {minor.status} — {minor.detail}"
        clearance = qa.analyze_furniture_clearance(payload)
        assert not clearance["door_conflicts"], f"{label}: {clearance['door_conflicts']}"


# ---------------------------------------------------------------------------
# 4. Asset catalog palette and preview assets
# ---------------------------------------------------------------------------
CATALOG_CHECKS = [
    "catalog.ids_unique",
    "catalog.material_fields_valid",
    "catalog.palette_professional",
    "catalog.asset_refs_valid",
]
ASSET_CHECKS = [
    "assets.render_materials_registered",
    "assets.count_reasonable",
    "assets.ids_unique",
    "assets.catalog_refs_valid",
    "assets.materials_professional",
    "assets.dimensions_reasonable",
    "assets.within_footprint",
    "assets.rooms_furnished",
]


def test_asset_catalog_palette_is_professional_not_cartoonish(catalog):
    checks = {check.name: check for check in qa.audit_catalog(catalog)}
    _assert_pass(checks, CATALOG_CHECKS, "catalog")
    assert len(catalog["materials"]) >= 18, "材质目录不应缩水"
    assert len(catalog["assets"]) >= 24, "家具目录不应缩水"
    max_saturation = max(qa.hex_hsv(material["base_color"])[1] for material in catalog["materials"])
    assert max_saturation <= qa.MAX_SATURATION, f"目录出现高饱和卡通色: max S={max_saturation:.3f}"
    # Every finish option offered in the catalog must itself be a registered material.
    material_ids = {material["id"] for material in catalog["materials"]}
    for asset in catalog["assets"]:
        for option in [asset["material_id"], *(asset.get("finish_options") or [])]:
            assert option in material_ids, f"{asset['id']} 引用了未注册材质 {option}"


def test_preview_assets_reference_valid_catalog_ids_and_materials(payloads, catalog):
    for label, payload in payloads.items():
        checks = _checks(payload, catalog)
        _assert_pass(checks, ASSET_CHECKS, label)
        used = {asset["material_id"] for asset in payload["render"]["assets"]}
        catalog_ids = {material["id"] for material in catalog["materials"]}
        assert used <= catalog_ids, f"{label}: 预览使用了目录外材质 {sorted(used - catalog_ids)}"
        # No rendered material may be a saturated cartoon tone.
        colors = {material["id"]: material["base_color"] for material in catalog["materials"]}
        for material_id in used:
            ok, reason = qa.palette_verdict(colors[material_id])
            assert ok, f"{label}: 渲染材质 {material_id} {reason}"


# ---------------------------------------------------------------------------
# 5. Cameras
# ---------------------------------------------------------------------------
CAMERA_CHECKS = [
    "cameras.count_reasonable",
    "cameras.lens_and_target_valid",
    "cameras.human_inside_rooms",
    "cameras.human_eye_height",
    "cameras.human_clear_of_walls",
    "cameras.human_sightline_clear",
    "cameras.anchors_match_labels",
]
SCENE_CHECKS = ["scene.wall_height_valid", "scene.floor_slab_present", "scene.mep_present"]


def test_preview_cameras_are_inside_rooms_clear_of_walls_and_match_labels(payloads, catalog):
    for label, payload in payloads.items():
        checks = _checks(payload, catalog)
        _assert_pass(checks, CAMERA_CHECKS + SCENE_CHECKS, label)
        cameras = payload["render"]["camera_views"]
        overviews = [camera for camera in cameras if "overview" in camera["id"]]
        assert len(overviews) == 1 and overviews[0]["label"] == "全屋鸟瞰"
        dining_views = [camera for camera in cameras if "餐" in camera["label"]]
        for camera in dining_views:
            target = camera["target"]
            nearest = min(
                payload["render"]["assets"],
                key=lambda asset: (asset["position"]["x_mm"] - target["x_mm"]) ** 2
                + (asset["position"]["y_mm"] - target["z_mm"]) ** 2,
            )
            assert nearest["category"] == "table" and "dining" in nearest["catalog_id"], (
                f"{label}: {camera['id']}「{camera['label']}」锚定到 {nearest['id']}（{nearest['catalog_id']}）"
            )


# ---------------------------------------------------------------------------
# 6. Material pipeline sync: catalog ↔ Blender presets ↔ WebGL palette
# ---------------------------------------------------------------------------
def _blender_material_presets() -> dict:
    source = (ROOT / "src" / "residential_design" / "blender_worker.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "MATERIAL_PRESETS" for target in node.targets):
            value = ast.literal_eval(node.value)
            assert isinstance(value, dict)
            return value
    raise AssertionError("blender_worker.py 中未找到纯字面量 MATERIAL_PRESETS")


def _workbench_material_colors() -> dict[str, int]:
    source = (WEB / "workbench.js").read_text(encoding="utf-8")
    match = re.search(r"const MATERIAL_COLORS\s*=\s*\{(.*?)\};", source, re.S)
    assert match is not None, "workbench.js 中未找到 MATERIAL_COLORS"
    body = re.sub(r"//[^\n]*", "", match.group(1))
    return {name: int(value, 16) for name, value in re.findall(r"(mat_[a-z0-9_]+)\s*:\s*(0x[0-9a-fA-F]{6})", body)}


def test_blender_material_presets_cover_catalog_with_professional_colors(catalog):
    presets = _blender_material_presets()
    catalog_ids = {material["id"] for material in catalog["materials"]}
    missing = sorted(catalog_ids - set(presets))
    assert not missing, f"blender_worker.MATERIAL_PRESETS 缺少目录材质（将回落默认灰）: {missing}"
    for material_id in sorted(catalog_ids):
        value = presets[material_id]
        assert isinstance(value, (tuple, list)) and len(value) >= 4, f"{material_id}: 预设结构非法 {value!r}"
        rgb, roughness, metallic, texture = value[0], value[1], value[2], value[3]
        assert len(rgb) >= 3, f"{material_id}: 缺少 RGB"
        hex_color = qa.linear_rgb_to_hex(rgb)
        ok, reason = qa.palette_verdict(hex_color)
        assert ok, f"Blender 预设 {material_id} → {hex_color} {reason}"
        assert 0.0 <= float(roughness) <= 1.0, f"{material_id}: roughness={roughness}"
        assert 0.0 <= float(metallic) <= 1.0, f"{material_id}: metallic={metallic}"
        assert isinstance(texture, str) and texture, f"{material_id}: 缺少纹理语义"


def test_workbench_material_colors_cover_catalog_with_professional_colors(catalog):
    colors = _workbench_material_colors()
    catalog_ids = {material["id"] for material in catalog["materials"]}
    missing = sorted(catalog_ids - set(colors))
    assert not missing, f"workbench.js MATERIAL_COLORS 缺少目录材质（将回落 #8b918d）: {missing}"
    for material_id in sorted(catalog_ids):
        hex_color = f"#{colors[material_id]:06x}"
        ok, reason = qa.palette_verdict(hex_color)
        assert ok, f"WebGL 材质 {material_id} → {hex_color} {reason}"


# ---------------------------------------------------------------------------
# 7. Static web assets, DOM contract, module graph
# ---------------------------------------------------------------------------
REQUIRED_WEB_FILES = [
    "index.html",
    "styles.css",
    "app.js",
    "workbench.js",
    "plugins.html",
    "manifest.webmanifest",
    "sw.js",
    "vendor/three.module.js",
    "vendor/three.core.min.js",
    "vendor/OrbitControls.js",
    "vendor/lucide.min.js",
    "icons/icon.svg",
    "icons/icon-192.png",
    "icons/icon-512.png",
    "icons/icon-maskable-512.png",
    "icons/apple-touch-icon.png",
]


def _resolve_web_reference(reference: str) -> Path | None:
    path = reference.split("#")[0].split("?")[0]
    if path.startswith("/assets/"):
        return WEB / path[len("/assets/") :]
    if path.startswith("/"):
        return WEB / path.lstrip("/")
    return None


def test_web_static_assets_exist_and_are_non_empty():
    missing = [name for name in REQUIRED_WEB_FILES if not (WEB / name).is_file() or (WEB / name).stat().st_size == 0]
    assert not missing, f"关键静态资源缺失或为空: {missing}"
    # app.js / workbench.js must not be truncated stubs.
    assert (WEB / "app.js").stat().st_size > 40_000
    assert (WEB / "workbench.js").stat().st_size > 40_000
    assert (WEB / "styles.css").stat().st_size > 20_000


def test_index_and_plugins_pages_keep_dom_contract_and_references():
    index_html = (WEB / "index.html").read_text(encoding="utf-8")
    plugins_html = (WEB / "plugins.html").read_text(encoding="utf-8")
    missing_index = qa.missing_dom_ids(index_html, qa.REQUIRED_INDEX_IDS)
    missing_plugins = qa.missing_dom_ids(plugins_html, qa.REQUIRED_PLUGIN_IDS)
    assert not missing_index, f"index.html 缺少关键 DOM id: {missing_index}"
    assert not missing_plugins, f"plugins.html 缺少关键 DOM id: {missing_plugins}"

    broken: list[str] = []
    for page_name, html in (("index.html", index_html), ("plugins.html", plugins_html)):
        for reference in qa.extract_referenced_assets(html):
            if reference in {"/", "/plugins"}:  # server routes, not static files
                continue
            resolved = _resolve_web_reference(reference)
            if resolved is None:
                continue
            if not resolved.is_file() or resolved.stat().st_size == 0:
                broken.append(f"{page_name} → {reference}")
    assert not broken, f"页面引用的本地资源不存在: {broken}"

    # Import map used by app.js / workbench.js must resolve to a real file.
    import_map = re.search(r'<script type="importmap">(.*?)</script>', index_html, re.S)
    assert import_map is not None, "index.html 缺少 importmap（three 模块无法解析）"
    mapping = json.loads(import_map.group(1))
    assert "three" in mapping.get("imports", {}), "importmap 缺少 three"
    for specifier, target in mapping["imports"].items():
        resolved = _resolve_web_reference(target)
        assert resolved is not None and resolved.is_file(), f"importmap {specifier} → {target} 不存在"


def test_stylesheet_imports_and_js_module_imports_resolve():
    styles = (WEB / "styles.css").read_text(encoding="utf-8")
    broken: list[str] = []
    for reference in qa.extract_css_references(styles, "/assets/styles.css"):
        resolved = _resolve_web_reference(reference)
        if resolved is not None and (not resolved.is_file() or resolved.stat().st_size == 0):
            broken.append(f"styles.css → {reference}")
    for js_name in ("app.js", "workbench.js"):
        source = (WEB / js_name).read_text(encoding="utf-8")
        for target in re.findall(r'from\s+["\'](/assets/[^"\']+)["\']', source):
            resolved = _resolve_web_reference(target)
            if resolved is None or not resolved.is_file():
                broken.append(f"{js_name} → {target}")
    assert not broken, f"模块/样式引用断裂: {broken}"


# ---------------------------------------------------------------------------
# 8. Documentation
# ---------------------------------------------------------------------------
REQUIRED_DOCS = {
    "docs/development-manual.md": 20_000,
    "docs/testing.md": 2_000,
    "docs/product/project-charter.md": 5_000,
    "docs/product/raci.md": 3_000,
    "docs/product/one-day-execution-plan.md": 5_000,
    "docs/product/risk-register.md": 5_000,
    "docs/product/quality-gates.md": 5_000,
}


def test_development_manual_and_product_docs_exist_and_are_substantive():
    problems: list[str] = []
    for relative, minimum_chars in REQUIRED_DOCS.items():
        path = ROOT / relative
        if not path.is_file():
            problems.append(f"{relative}: 缺失")
            continue
        content = path.read_text(encoding="utf-8")
        if len(content) < minimum_chars:
            problems.append(f"{relative}: 仅 {len(content)} 字符（要求 ≥{minimum_chars}）")
    assert not problems, "文档不完整:\n" + "\n".join(problems)

    product_dir = ROOT / "docs" / "product"
    product_files = sorted(product_dir.glob("*.md"))
    assert len(product_files) >= 6, f"docs/product 仅有 {len(product_files)} 个文件"
    combined = "\n".join(path.read_text(encoding="utf-8") for path in product_files)
    for keyword in ("验收标准", "质量门禁", "RACI", "风险"):
        assert keyword in combined, f"docs/product 缺少「{keyword}」相关内容"
