"""Interior style contract: mature warm-neutral catalog and renderer parity.

Locks the "Warm Quiet Luxury / 暖木静奢" design language so the soft
furnishing palette cannot regress into high-saturation cartoon colours, and
keeps the Blender worker and WebGL workbench in lockstep with the catalog.
"""
from __future__ import annotations

import ast
import colorsys
import re
from pathlib import Path

import httpx
import pytest

from residential_design.catalog import load_asset_catalog

ROOT = Path(__file__).resolve().parents[1]
WORKER_PATH = ROOT / "src" / "residential_design" / "blender_worker.py"
WORKBENCH_PATH = ROOT / "src" / "residential_design" / "web" / "workbench.js"
HEX_PATTERN = re.compile(r"^#[0-9A-Fa-f]{6}$")

EXPECTED_MATERIAL_IDS = {
    "mat_oak", "mat_walnut", "mat_linen_green", "mat_linen_warm", "mat_stone_light",
    "mat_cabinet_white", "mat_metal_black", "mat_glass", "mat_gray_oak", "mat_herringbone",
    "mat_leather_black", "mat_leather_brown", "mat_leather_cream", "mat_fabric_gray",
    "mat_fabric_terracotta", "mat_paint_warmwhite", "mat_paint_sage", "mat_paint_clay",
}
EXPECTED_ASSET_IDS = {
    "door_frame_standard", "door_entry_security", "sofa_3seat_modern", "sofa_case_modular_2800",
    "sofa_case_compact_1960", "bed_queen_soft", "bed_case_master_2300", "bed_case_guest_2120",
    "bed_case_guest_2000", "bed_case_guest_1800", "dining_table_6", "dining_table_case_8",
    "dining_chair_case", "coffee_table_stone", "wardrobe_2400", "kitchen_base_1800",
    "bath_vanity_900", "lounge_chair", "table_lamp_warm", "tv_wall_65", "tv_cabinet_1800",
    "ac_wall_mounted", "ac_floor_standing", "wc_one_piece",
}
# Soft furnishing ids the placement engine / tests depend on by name.
CRITICAL_PREVIEW_IDS = {
    "sofa_3seat_modern", "coffee_table_stone", "dining_table_6", "bed_queen_soft",
    "lounge_chair", "table_lamp_warm", "tv_wall_65", "tv_cabinet_1800", "ac_wall_mounted",
    "ac_floor_standing", "wardrobe_2400", "kitchen_base_1800", "bath_vanity_900",
    "wc_one_piece", "dining_chair_case", "sofa_case_modular_2800", "sofa_case_compact_1960",
}
CARTOON_HEXES = {"#60766b", "#6f8f7a", "#b4bfa8", "#b0664a", "#6e4326"}


def _rgb(hex_value: str) -> tuple[float, float, float]:
    raw = hex_value.lstrip("#")
    return tuple(int(raw[index:index + 2], 16) / 255 for index in (0, 2, 4))


def _hsv(hex_value: str) -> tuple[float, float, float]:
    return colorsys.rgb_to_hsv(*_rgb(hex_value))


def _linear(hex_value: str) -> tuple[float, float, float]:
    channels = []
    for channel in _rgb(hex_value):
        channels.append(channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4)
    return tuple(channels)


def _worker_literal(name: str):
    tree = ast.parse(WORKER_PATH.read_text(encoding="utf-8"))
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == name
        ):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} literal assignment not found in blender_worker.py")


def _workbench_material_colors() -> dict[str, str]:
    source = WORKBENCH_PATH.read_text(encoding="utf-8")
    match = re.search(r"const MATERIAL_COLORS = \{(.*?)\};", source, re.DOTALL)
    assert match, "MATERIAL_COLORS map missing from workbench.js"
    pairs = re.findall(r"([A-Za-z_][A-Za-z0-9_]*)\s*:\s*0x([0-9a-fA-F]{6})", match.group(1))
    return {name: f"#{value.lower()}" for name, value in pairs}


def _catalog_maps() -> tuple[dict[str, dict], dict[str, dict]]:
    catalog = load_asset_catalog()
    materials = {item["id"]: item for item in catalog["materials"]}
    assets = {item["id"]: item for item in catalog["assets"]}
    return materials, assets


def test_catalog_keeps_every_material_and_asset_id():
    materials, assets = _catalog_maps()
    assert set(materials) == EXPECTED_MATERIAL_IDS
    assert set(assets) == EXPECTED_ASSET_IDS
    assert set(assets) >= CRITICAL_PREVIEW_IDS
    for asset in assets.values():
        assert asset["material_id"] in materials
        assert asset["name"].strip()
        assert "案例代用" not in asset["name"], "placeholder case names must be replaced by professional copy"


def test_catalog_palette_is_warm_neutral_not_cartoon():
    catalog = load_asset_catalog()
    for material in catalog["materials"]:
        base = material["base_color"]
        assert HEX_PATTERN.match(base), f"{material['id']} has invalid base_color {base}"
        assert base.lower() not in CARTOON_HEXES, f"{material['id']} still uses the old cartoon colour {base}"
        _hue, saturation, value = _hsv(base)
        assert saturation <= 0.55, f"{material['id']} is too saturated for the warm-neutral palette ({saturation:.2f})"
        assert 0.06 <= value <= 0.97, f"{material['id']} value {value:.2f} outside the release window"
        assert HEX_PATTERN.match(material["secondary_color"])
        _second_hue, second_saturation, _second_value = _hsv(material["secondary_color"])
        assert second_saturation <= 0.58
    # The old "sage green" accent is now a smoky olive-grey, not a pastel green.
    linen_green = next(item for item in catalog["materials"] if item["id"] == "mat_linen_green")
    assert linen_green["base_color"] != "#6f8f7a"
    assert _hsv(linen_green["base_color"])[1] <= 0.2
    assert "绿" not in linen_green["name"] or "橄榄" in linen_green["name"]
    # Terracotta stays a muted clay, never a candy orange.
    terracotta = next(item for item in catalog["materials"] if item["id"] == "mat_fabric_terracotta")
    assert _hsv(terracotta["base_color"])[1] <= 0.5
    # Saturated MEP system colours must never leak into soft furnishing ids.
    for material in catalog["materials"]:
        assert material["category"] in {"wood", "fabric", "stone", "paint", "metal", "glass", "leather"}


def test_material_pbr_parameters_are_valid_and_complete():
    catalog = load_asset_catalog()
    for material in catalog["materials"]:
        for key in ("roughness", "metallic", "clearcoat", "sheen"):
            value = material[key]
            assert isinstance(value, (int, float)) and 0.0 <= value <= 1.0, f"{material['id']}.{key}={value}"
        assert material["roughness"] >= 0.04
        assert material["metallic"] >= 0.0
        assert material["texture"] in {"wood", "stone", "fabric", "leather", "metal", "glass", "wall", "paint"}
        assert material["finish"].strip()
        if material["category"] == "fabric":
            assert material["sheen"] >= 0.3, "woven fabrics need sheen to avoid a plastic read"
        if material["category"] == "leather":
            assert material["clearcoat"] >= 0.15, "leather needs a subtle clearcoat for its oiled sheen"
        if material["category"] == "metal":
            assert material["metallic"] >= 0.7
    glass = next(item for item in catalog["materials"] if item["id"] == "mat_glass")
    assert glass["transmission"] >= 0.8
    assert glass["roughness"] <= 0.1
    walnut = next(item for item in catalog["materials"] if item["id"] == "mat_walnut")
    assert _hsv(walnut["base_color"])[2] <= 0.4, "walnut should read as dark smoked timber"


def test_finish_options_exist_and_reference_real_materials():
    materials, assets = _catalog_maps()
    with_finishes = [asset for asset in assets.values() if "finish_options" in asset]
    assert len(with_finishes) >= 18
    for asset in with_finishes:
        options = asset["finish_options"]
        assert isinstance(options, list) and options, f"{asset['id']} has empty finish_options"
        assert len(options) == len(set(options)), f"{asset['id']} repeats a finish option"
        assert set(options) <= set(materials), f"{asset['id']} references unknown finishes"
    sofa = assets["sofa_3seat_modern"]
    assert sofa["material_id"] == "mat_linen_warm"
    assert {"mat_leather_black", "mat_leather_brown", "mat_leather_cream", "mat_linen_warm", "mat_linen_green"} <= set(sofa["finish_options"])
    assert assets["lounge_chair"]["material_id"] == "mat_leather_brown"
    assert assets["coffee_table_stone"]["material_id"] == "mat_stone_light"
    assert assets["dining_table_6"]["material_id"] == "mat_walnut"
    assert assets["bed_queen_soft"]["material_id"] == "mat_linen_warm"
    # Every asset the preview engine can place must resolve to a catalog material.
    for asset_id in ("sofa_3seat_modern", "bed_queen_soft", "dining_table_6", "lounge_chair", "table_lamp_warm"):
        assert assets[asset_id]["material_id"] in materials


def test_blender_worker_presets_cover_catalog_and_match_colors():
    materials, _assets = _catalog_maps()
    presets = _worker_literal("MATERIAL_PRESETS")
    finish = _worker_literal("MATERIAL_FINISH")
    secondary = _worker_literal("MATERIAL_SECONDARY")
    assert set(presets) == set(materials), "blender_worker.MATERIAL_PRESETS drifted from the catalog"
    assert set(finish) == set(materials)
    assert set(secondary) == set(materials)
    for material_id, material in materials.items():
        color, roughness, metallic, texture = presets[material_id]
        assert len(color) == 4 and abs(color[3] - 1.0) < 1e-6
        expected = _linear(material["base_color"])
        for actual_channel, expected_channel in zip(color[:3], expected, strict=True):
            assert abs(actual_channel - expected_channel) <= 0.0006, f"{material_id} preset colour mismatch"
        assert abs(roughness - material["roughness"]) <= 1e-6
        assert abs(metallic - material["metallic"]) <= 1e-6
        assert texture == material["texture"]
        clearcoat, coat_roughness, sheen, sheen_roughness = finish[material_id]
        assert abs(clearcoat - material["clearcoat"]) <= 1e-6
        assert abs(sheen - material["sheen"]) <= 1e-6
        assert 0.0 <= coat_roughness <= 1.0 and 0.0 <= sheen_roughness <= 1.0
        assert secondary[material_id].lower() == material["secondary_color"].lower()


def test_workbench_material_colors_cover_catalog_and_match_hex():
    materials, _assets = _catalog_maps()
    colors = _workbench_material_colors()
    assert set(colors) == set(materials), "workbench.js MATERIAL_COLORS must list all 18 catalog materials"
    for material_id, material in materials.items():
        assert colors[material_id] == material["base_color"].lower(), f"{material_id} WebGL colour drifted"
    source = WORKBENCH_PATH.read_text(encoding="utf-8")
    library_match = re.search(r"const MATERIAL_LIBRARY = \{(.*?)\n\};", source, re.DOTALL)
    assert library_match, "MATERIAL_LIBRARY missing from workbench.js"
    for material_id in materials:
        assert re.search(rf"\b{material_id}:\s*\{{", library_match.group(1)), f"{material_id} missing PBR entry"


def test_webgl_workbench_uses_studio_presentation_and_rounded_geometry():
    source = WORKBENCH_PATH.read_text(encoding="utf-8")
    # No blue-grey void backdrop, no pebble cushions.
    assert "0x64788c" not in source
    assert "scaledSphereMesh" not in source
    assert 'puff("抱枕' not in source
    # Presentation upgrades.
    assert "ACESFilmicToneMapping" in source
    assert "PMREMGenerator" in source
    assert "roundedBoxGeometry" in source
    assert "buildOliveTree" in source
    assert "pleatedPanelGeometry" in source
    # Wall contract from preview.py: trim + fov_deg are consumed.
    assert "trim_start_mm" in source and "trim_end_mm" in source and "thickness_mm" in source
    assert "fov_deg" in source and "is_exterior" in source
    # Interior views keep solid walls and only cut away blocking walls.
    assert "refreshPresentation" in source
    assert "opacity = ghost ? 0.16 : 1" in source
    assert "this.transparentWalls = true" in source


def test_blender_worker_geometry_upgrades_present():
    source = WORKER_PATH.read_text(encoding="utf-8")
    # Bevel-based rounded boxes (cube() with BEVEL modifier) remain in place.
    assert "def tapered_between" in source
    assert "def leaf_mesh" in source
    assert "def room_inside_normal" in source
    # Plant canopy is built from individual leaves, not stacked UV spheres.
    plant_section = source[source.index("def add_plant("):source.index("def add_decorations(")]
    assert "leaf_mesh(" in plant_section
    assert "sphere(" not in plant_section
    # Warm-neutral world & restrained exposure instead of the washed-out baseline.
    assert '"AgX - Medium High Contrast"' in source
    assert "scene.view_settings.exposure = -0.15" in source
    assert "Ceiling shell" in source
    # Cushions/sofa use rounded bevels and piping.
    sofa_section = source[source.index("def add_sofa("):source.index("def add_bed(")]
    assert "piping" in sofa_section
    assert "tapered_between(" in sofa_section


@pytest.mark.asyncio
async def test_catalog_endpoint_serves_redesigned_catalog():
    from residential_design.api import app

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=30) as client:
        response = await client.get("/v1/catalog/assets")
    assert response.status_code == 200
    body = response.json()
    materials = {item["id"]: item for item in body["materials"]}
    assets = {item["id"]: item for item in body["assets"]}
    assert set(materials) == EXPECTED_MATERIAL_IDS
    assert set(assets) == EXPECTED_ASSET_IDS
    assert assets["sofa_3seat_modern"]["material_id"] == "mat_linen_warm"
    assert materials["mat_linen_green"]["base_color"] == "#888879"
    assert body.get("design_language", {}).get("name", "").startswith("Warm Quiet Luxury")
