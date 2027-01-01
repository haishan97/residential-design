"""Deterministic Blender 5.2 residential scene and multi-camera renderer."""
from __future__ import annotations

import json
import math
import os
import random
import sys
import traceback
from datetime import UTC, datetime
from pathlib import Path

import bpy
from mathutils import Matrix, Vector


SYSTEM_COLORS = {
    "cold_water": (0.04, 0.28, 0.75, 1),
    "hot_water": (0.82, 0.10, 0.07, 1),
    "drainage": (0.30, 0.34, 0.32, 1),
    "power": (0.92, 0.50, 0.03, 1),
    "weak_current": (0.38, 0.20, 0.72, 1),
    "gas": (0.04, 0.48, 0.28, 1),
}

# Warm Quiet Luxury palette. Keep this a plain literal of 4-tuples: the
# catalog parity tests parse it with ast.literal_eval (no bpy needed).
# Values are linear-light RGB matching asset_catalog.json base_color.
MATERIAL_PRESETS = {
    "mat_oak": ((0.2705, 0.1683, 0.0931, 1.0), 0.46, 0.0, "wood"),
    "mat_walnut": ((0.0782, 0.0437, 0.0262, 1.0), 0.42, 0.0, "wood"),
    "mat_linen_green": ((0.2462, 0.2462, 0.1912, 1.0), 0.88, 0.0, "fabric"),
    "mat_linen_warm": ((0.4564, 0.3813, 0.2747, 1.0), 0.9, 0.0, "fabric"),
    "mat_stone_light": ((0.5841, 0.521, 0.4179, 1.0), 0.4, 0.0, "stone"),
    "mat_cabinet_white": ((0.7758, 0.7305, 0.6445, 1.0), 0.36, 0.0, "paint"),
    "mat_metal_black": ((0.0242, 0.0222, 0.0203, 1.0), 0.34, 0.85, "metal"),
    "mat_glass": ((0.6867, 0.7305, 0.7011, 1.0), 0.06, 0.0, "glass"),
    "mat_gray_oak": ((0.2346, 0.1912, 0.1441, 1.0), 0.5, 0.0, "wood"),
    "mat_herringbone": ((0.3515, 0.2918, 0.2122, 1.0), 0.48, 0.0, "wood"),
    "mat_leather_black": ((0.0176, 0.0152, 0.0137, 1.0), 0.4, 0.0, "leather"),
    "mat_leather_brown": ((0.147, 0.0685, 0.0343, 1.0), 0.42, 0.0, "leather"),
    "mat_leather_cream": ((0.6445, 0.552, 0.4233, 1.0), 0.42, 0.0, "leather"),
    "mat_fabric_gray": ((0.2623, 0.2542, 0.2307, 1.0), 0.9, 0.0, "fabric"),
    "mat_fabric_terracotta": ((0.3515, 0.162, 0.1022, 1.0), 0.9, 0.0, "fabric"),
    "mat_paint_warmwhite": ((0.807, 0.7529, 0.6584, 1.0), 0.78, 0.0, "wall"),
    "mat_paint_sage": ((0.4179, 0.4342, 0.3515, 1.0), 0.8, 0.0, "wall"),
    "mat_paint_clay": ((0.5972, 0.4793, 0.402, 1.0), 0.8, 0.0, "wall"),
}

# Secondary surface response per catalog material: (clearcoat, coat roughness,
# sheen weight, sheen roughness). Kept separate so MATERIAL_PRESETS stays a
# 4-tuple map.
MATERIAL_FINISH = {
    "mat_oak": (0.10, 0.32, 0.0, 0.5),
    "mat_walnut": (0.14, 0.28, 0.0, 0.5),
    "mat_linen_green": (0.0, 0.5, 0.45, 0.62),
    "mat_linen_warm": (0.0, 0.5, 0.5, 0.6),
    "mat_stone_light": (0.06, 0.24, 0.0, 0.5),
    "mat_cabinet_white": (0.18, 0.18, 0.0, 0.5),
    "mat_metal_black": (0.0, 0.3, 0.0, 0.5),
    "mat_glass": (0.0, 0.1, 0.0, 0.5),
    "mat_gray_oak": (0.10, 0.34, 0.0, 0.5),
    "mat_herringbone": (0.10, 0.34, 0.0, 0.5),
    "mat_leather_black": (0.25, 0.3, 0.0, 0.5),
    "mat_leather_brown": (0.22, 0.32, 0.0, 0.5),
    "mat_leather_cream": (0.2, 0.3, 0.0, 0.5),
    "mat_fabric_gray": (0.0, 0.5, 0.4, 0.64),
    "mat_fabric_terracotta": (0.0, 0.5, 0.4, 0.64),
    "mat_paint_warmwhite": (0.0, 0.5, 0.0, 0.5),
    "mat_paint_sage": (0.0, 0.5, 0.0, 0.5),
    "mat_paint_clay": (0.0, 0.5, 0.0, 0.5),
}

# Secondary sRGB tone per catalog material (wood grain, stone vein, weave
# shadow). Mirrors secondary_color in asset_catalog.json.
MATERIAL_SECONDARY = {
    "mat_oak": "#6F5741",
    "mat_walnut": "#33251C",
    "mat_linen_green": "#727268",
    "mat_linen_warm": "#9C8F7B",
    "mat_stone_light": "#A99D89",
    "mat_cabinet_white": "#D2CBBD",
    "mat_metal_black": "#1C1B1A",
    "mat_glass": "#BFC9C5",
    "mat_gray_oak": "#6B6053",
    "mat_herringbone": "#857A69",
    "mat_leather_black": "#161514",
    "mat_leather_brown": "#4E3525",
    "mat_leather_cream": "#B8A88F",
    "mat_fabric_gray": "#74726D",
    "mat_fabric_terracotta": "#825A48",
    "mat_paint_warmwhite": "#D9D0C0",
    "mat_paint_sage": "#969A8B",
    "mat_paint_clay": "#B39E90",
}

# Material accent hexes used only inside the renderer (not catalog materials).
ACCENT_BRASS = "#A8845A"
ACCENT_CERAMIC = "#D8CDBB"
ACCENT_TRAVERTINE = "#C2B7A4"
ACCENT_LINEN_WHITE = "#E9E3D8"
ACCENT_SMOKE_OAK = "#6E5B49"

# Native Gaussian-splat import is documented by Blender for 5.3+. Never claim
# support on 5.2 (or any build) until the RNA/import probe in
# docs/rendering/realism-plan.md §6 has passed on the installed binary.
GSPLAT_NATIVE_SUPPORTED = False

TEXTURE_RECIPES = {
    # scale/detail/distortion feed a 3D noise in object space (metres).
    "wood": {"scale": 2.6, "detail": 9.0, "distortion": 1.25, "bump": 0.16, "distance": 0.012, "spread": (0.84, 1.16), "ramp": True},
    "stone": {"scale": 3.1, "detail": 8.0, "distortion": 0.55, "bump": 0.1, "distance": 0.006, "spread": (0.86, 1.18), "ramp": True},
    "fabric": {"scale": 240.0, "detail": 2.5, "distortion": 0.35, "bump": 0.3, "distance": 0.0035, "spread": (0.94, 1.06), "ramp": True},
    "leather": {"scale": 85.0, "detail": 5.0, "distortion": 0.22, "bump": 0.12, "distance": 0.0016, "spread": (0.82, 1.18), "ramp": True},
    "metal": {"scale": 75.0, "detail": 3.0, "distortion": 0.35, "bump": 0.06, "distance": 0.0008, "spread": (0.8, 1.35), "ramp": False},
    "wall": {"scale": 1.4, "detail": 3.0, "distortion": 0.08, "bump": 0.022, "distance": 0.0018, "spread": (0.95, 1.05), "ramp": True},
    "paint": {"scale": 120.0, "detail": 2.0, "distortion": 0.0, "bump": 0.014, "distance": 0.0006, "spread": (0.95, 1.05), "ramp": False},
}


def _input(node, *names):
    for name in names:
        socket = node.inputs.get(name)
        if socket is not None:
            return socket
    return None


def _principled_node(nodes):
    """The material's Principled BSDF, whatever the UI language calls it.

    Node *names* are localized ("原理化 BSDF" on a Chinese-language install)
    but the node type is not.  The worker itself resets to factory settings
    before building anything, yet materials are also built in live sessions
    (the DSH Blender bridge), so a name-only lookup would crash there.
    """
    node = nodes.get("Principled BSDF")
    if node is not None:
        return node
    for candidate in nodes:
        if candidate.type == "BSDF_PRINCIPLED":
            return candidate
    return None


def principled_material(
    name, color, roughness=0.55, metallic=0.0, texture=None, alpha=1.0,
    *, clearcoat=0.0, clearcoat_roughness=0.3, sheen=0.0, sheen_roughness=0.6,
    transmission=0.0, grain=None,
):
    """Principled BSDF with deterministic procedural surface detail.

    ``color`` is linear RGB. ``grain`` is an optional darker linear RGB used
    for wood grain / stone veins / weave shadows; without it the tone is
    derived from ``color``.
    """
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color[:3], alpha)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = _principled_node(nodes)
    bsdf.inputs["Base Color"].default_value = (*color[:3], 1)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    dark = tuple(grain[:3]) if grain is not None else tuple(max(0.0, c * 0.62) for c in color[:3])
    light = tuple(min(1.0, c * 1.16 + 0.012) for c in color[:3])
    recipe = TEXTURE_RECIPES.get(texture) if texture != "glass" else None
    if recipe:
        coord = nodes.new("ShaderNodeTexCoord")
        vector_out = coord.outputs["Object"]
        if texture == "wood":
            # Stretch the noise along local X so grain runs lengthwise.
            mapping = nodes.new("ShaderNodeMapping")
            mapping.inputs["Scale"].default_value = (0.16, 1.0, 1.0)
            links.new(vector_out, mapping.inputs["Vector"])
            vector_out = mapping.outputs["Vector"]
        elif texture in {"stone", "wall"}:
            mapping = nodes.new("ShaderNodeMapping")
            mapping.inputs["Scale"].default_value = (1.0, 2.6, 1.0) if texture == "stone" else (1.0, 1.0, 1.0)
            links.new(vector_out, mapping.inputs["Vector"])
            vector_out = mapping.outputs["Vector"]
        tex = nodes.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = recipe["scale"]
        tex.inputs["Detail"].default_value = recipe["detail"]
        tex.inputs["Distortion"].default_value = recipe["distortion"]
        tex.inputs["Roughness"].default_value = 0.68
        links.new(vector_out, tex.inputs["Vector"])
        if recipe["ramp"]:
            ramp = nodes.new("ShaderNodeValToRGB")
            ramp.color_ramp.elements[0].position = 0.3
            ramp.color_ramp.elements[1].position = 0.72
            if texture == "fabric":
                ramp.color_ramp.elements[0].color = (*tuple(min(1.0, c * 1.03) for c in dark), 1)
                ramp.color_ramp.elements[1].color = (*tuple(max(0.0, c * 0.93) for c in light), 1)
            elif texture in {"wall", "paint"}:
                # Mineral paint: keep the mottling barely perceptible; the old
                # wide ramp read as damp stains on large wall planes.
                ramp.color_ramp.elements[0].color = (*tuple(max(0.0, c * 0.93) for c in color[:3]), 1)
                ramp.color_ramp.elements[1].color = (*tuple(min(1.0, c * 1.045 + 0.004) for c in color[:3]), 1)
            else:
                ramp.color_ramp.elements[0].color = (*dark, 1)
                ramp.color_ramp.elements[1].color = (*light, 1)
            links.new(tex.outputs["Fac"], ramp.inputs["Fac"])
            links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = recipe["bump"]
        bump.inputs["Distance"].default_value = recipe["distance"]
        links.new(tex.outputs["Fac"], bump.inputs["Height"])
        links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
        # Roughness micro-variation keeps large surfaces from reading as CG-flat.
        rough_map = nodes.new("ShaderNodeMapRange")
        rough_map.inputs["From Min"].default_value = 0.25
        rough_map.inputs["From Max"].default_value = 0.75
        rough_map.inputs["To Min"].default_value = max(0.02, roughness * recipe["spread"][0])
        rough_map.inputs["To Max"].default_value = min(1.0, roughness * recipe["spread"][1])
        links.new(tex.outputs["Fac"], rough_map.inputs["Value"])
        links.new(rough_map.outputs["Result"], bsdf.inputs["Roughness"])
    coat = _input(bsdf, "Coat Weight")
    if coat is not None and clearcoat > 0:
        coat.default_value = clearcoat
        coat_rough = _input(bsdf, "Coat Roughness")
        if coat_rough is not None:
            coat_rough.default_value = clearcoat_roughness
    sheen_socket = _input(bsdf, "Sheen Weight")
    if sheen_socket is not None and sheen > 0:
        sheen_socket.default_value = sheen
        sheen_rough = _input(bsdf, "Sheen Roughness")
        if sheen_rough is not None:
            sheen_rough.default_value = sheen_roughness
        sheen_tint = _input(bsdf, "Sheen Tint")
        if sheen_tint is not None:
            sheen_tint.default_value = (*light, 1)
    if texture == "glass":
        weight = _input(bsdf, "Transmission Weight", "Transmission")
        if weight is not None:
            weight.default_value = transmission or 0.88
        bsdf.inputs["IOR"].default_value = 1.46
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = 0.25
    if alpha < 1:
        bsdf.inputs["Alpha"].default_value = alpha
        try:
            mat.surface_render_method = "DITHERED"
        except Exception:
            pass
    return mat


def emissive_material(name, color, strength):
    mat = principled_material(name, color, .24)
    bsdf = _principled_node(mat.node_tree.nodes)
    emission_color = bsdf.inputs.get("Emission Color") or bsdf.inputs.get("Emission")
    emission_strength = bsdf.inputs.get("Emission Strength")
    if emission_color:
        emission_color.default_value = (*color[:3], 1)
    if emission_strength:
        emission_strength.default_value = strength
    return mat


def srgb_hex_to_linear(identifier):
    """Convert a '#rrggbb' sRGB client color to Blender's linear working space.

    Passing sRGB values straight to the Principled BSDF washes dark leathers
    out to pastel caramel two stops brighter than the physical product.
    """
    hex_value = identifier[1:]
    channels = []
    for index in (0, 2, 4):
        channel = int(hex_value[index : index + 2], 16) / 255
        channels.append(
            channel / 12.92
            if channel <= 0.04045
            else ((channel + 0.055) / 1.055) ** 2.4
        )
    return (*channels, 1.0)


# CC0 flooring company sample library (Poly Haven 1k JPEG). Mirrors items[]
# and material_map in data/flooring_library.json; tests/test_flooring_library.py
# keeps both sides in sync. Textures live next to this module in
# web/assets/flooring/<item_id>/{diff,nor_gl,rough,arm}.jpg.
FLOORING_MATERIAL_MAP = {
    "mat_oak": "floor_oak_natural_wide",
    "mat_gray_oak": "floor_oak_natural_wide",
    "mat_herringbone": "floor_herringbone_oak_smoked",
    "mat_walnut": "floor_walnut_dark",
    "mat_stone_light": "floor_limestone_cream",
}
FLOORING_MATERIAL_TINTS = {"mat_gray_oak": "#c4d8ec"}
FLOORING_LIBRARY = {
    "floor_oak_natural_wide": {"tint": "#fff4e8", "repeat_m": 1.7, "roughness": 0.471, "normal_strength": 0.9, "clearcoat": 0.06, "files": {"diff": "diff.jpg", "nor_gl": "nor_gl.jpg", "rough": "rough.jpg", "arm": "arm.jpg"}},
    "floor_herringbone_oak_smoked": {"tint": "#dcd5cb", "repeat_m": 3.4, "roughness": 0.098, "normal_strength": 0.8, "clearcoat": 0.16, "files": {"diff": "diff.jpg", "nor_gl": "nor_gl.jpg", "rough": "rough.jpg", "arm": "arm.jpg"}},
    "floor_walnut_dark": {"tint": "#93abf4", "repeat_m": 2.0, "roughness": 0.47, "normal_strength": 1.0, "clearcoat": 0.08, "files": {"diff": "diff.jpg", "nor_gl": "nor_gl.jpg", "rough": "rough.jpg", "arm": "arm.jpg"}},
    "floor_limestone_cream": {"tint": "#fffaf0", "repeat_m": 1.5, "roughness": 0.506, "normal_strength": 0.9, "clearcoat": 0.04, "files": {"diff": "diff.jpg", "nor_gl": "nor_gl.jpg", "rough": "rough.jpg", "arm": "arm.jpg"}},
    "floor_terrazzo_warm": {"tint": "#fff4e8", "repeat_m": 2.0, "roughness": 0.283, "normal_strength": 0.7, "clearcoat": 0.08, "files": {"diff": "diff.jpg", "nor_gl": "nor_gl.jpg", "rough": "rough.jpg", "arm": "arm.jpg"}},
    "floor_tile_microcement": {"tint": "#fff6ec", "repeat_m": 2.0, "roughness": 0.767, "normal_strength": 0.8, "clearcoat": 0.04, "files": {"diff": "diff.jpg", "nor_gl": "nor_gl.jpg", "rough": "rough.jpg", "arm": "arm.jpg"}},
}


def flooring_directory():
    """Locate web/assets/flooring even when the worker was copied to temp.

    ``DESIGN_FLOORING_DIR`` overrides everything (packaged / relocated
    installs). Otherwise prefer the folder next to this module and fall back
    to walking up from the working directory and sys.path.
    """
    override = os.environ.get("DESIGN_FLOORING_DIR")
    if override:
        return Path(override)
    local = Path(__file__).resolve().parent / "web" / "assets" / "flooring"
    if local.is_dir():
        return local
    anchors = [Path.cwd(), *(Path(entry) for entry in sys.path if entry)]
    for anchor in anchors:
        try:
            resolved = anchor.resolve()
        except OSError:
            continue
        for root in (resolved, *resolved.parents):
            for candidate in (
                root / "src" / "residential_design" / "web" / "assets" / "flooring",
                root / "residential_design" / "web" / "assets" / "flooring",
            ):
                if candidate.is_dir():
                    return candidate
    return local


def flooring_item_for(identifier):
    """Return ``(item_id, item)`` for a catalog floor finish or library id."""
    if not isinstance(identifier, str):
        return None, None
    if identifier in FLOORING_LIBRARY:
        return identifier, FLOORING_LIBRARY[identifier]
    item_id = FLOORING_MATERIAL_MAP.get(identifier)
    if item_id in FLOORING_LIBRARY:
        return item_id, FLOORING_LIBRARY[item_id]
    return None, None


# Furniture PBR registry: mirrors items[] + material_map of
# data/pbr_library.json (parity-tested).  Aliased items reuse a flooring set's
# files via texture_dir; the procedural catalog material stays as the offline
# fallback and is only *upgraded* when the maps are on disk.
PBR_LIBRARY = {
    "pbr_oak_warm": {"texture_dir": "../flooring/floor_oak_natural_wide", "repeat_m": 0.75, "normal_strength": 0.45, "metallic": 0},
    "pbr_walnut_dark": {"texture_dir": "../flooring/floor_walnut_dark", "repeat_m": 0.8, "normal_strength": 0.45, "metallic": 0},
    "pbr_stone_light": {"texture_dir": "../flooring/floor_limestone_cream", "repeat_m": 0.9, "normal_strength": 0.5, "metallic": 0},
    "pbr_fabric_linen": {"texture_dir": None, "repeat_m": 0.35, "normal_strength": 0.55, "metallic": 0},
    "pbr_leather_grain": {"texture_dir": None, "repeat_m": 0.45, "normal_strength": 0.5, "metallic": 0},
    "pbr_plaster_paint": {"texture_dir": None, "repeat_m": 1.4, "normal_strength": 0.35, "metallic": 0},
    "pbr_metal_brushed": {"texture_dir": None, "repeat_m": 0.5, "normal_strength": 0.4, "metallic": 1},
}
PBR_MATERIAL_MAP = {
    "mat_oak": {"item": "pbr_oak_warm"},
    "mat_gray_oak": {"item": "pbr_oak_warm", "tint": "#cfd8de"},
    "mat_walnut": {"item": "pbr_walnut_dark"},
    "mat_stone_light": {"item": "pbr_stone_light"},
    "mat_linen_green": {"item": "pbr_fabric_linen", "tint": "#8a9a7e"},
    "mat_linen_warm": {"item": "pbr_fabric_linen", "tint": "#e2d3b6"},
    "mat_fabric_gray": {"item": "pbr_fabric_linen", "tint": "#a8a49b"},
    "mat_fabric_terracotta": {"item": "pbr_fabric_linen", "tint": "#c07a58"},
    "mat_leather_black": {"item": "pbr_leather_grain", "tint": "#2a2624"},
    "mat_leather_brown": {"item": "pbr_leather_grain", "tint": "#7a4a2b"},
    "mat_leather_cream": {"item": "pbr_leather_grain", "tint": "#e0d2ba"},
    "mat_cabinet_white": {"item": "pbr_plaster_paint", "tint": "#f4f1ea"},
    "mat_paint_warmwhite": {"item": "pbr_plaster_paint", "tint": "#f5efe2"},
    "mat_paint_sage": {"item": "pbr_plaster_paint", "tint": "#d2d7c5"},
    "mat_paint_clay": {"item": "pbr_plaster_paint", "tint": "#dcbcaa"},
    "mat_metal_black": {"item": "pbr_metal_brushed", "tint": "#3d3d40"},
    "__brass": {"item": "pbr_metal_brushed", "tint": "#b89668"},
    "__bronze": {"item": "pbr_metal_brushed", "tint": "#35322d"},
    "__darkBronze": {"item": "pbr_metal_brushed", "tint": "#2c2925"},
    "__wall": {"item": "pbr_plaster_paint", "tint": "#e6ddcd"},
    "__ceiling": {"item": "pbr_plaster_paint", "tint": "#f1ecdf"},
}


def pbr_directory():
    """Locate web/assets/pbr with the same fallback walk as flooring_directory()."""
    override = os.environ.get("DESIGN_PBR_DIR")
    if override:
        return Path(override)
    local = Path(__file__).resolve().parent / "web" / "assets" / "pbr"
    if local.is_dir():
        return local
    anchors = [Path.cwd(), *(Path(entry) for entry in sys.path if entry)]
    for anchor in anchors:
        try:
            resolved = anchor.resolve()
        except OSError:
            continue
        for root in (resolved, *resolved.parents):
            for candidate in (
                root / "src" / "residential_design" / "web" / "assets" / "pbr",
                root / "residential_design" / "web" / "assets" / "pbr",
            ):
                if candidate.is_dir():
                    return candidate
    return local


def apply_furniture_pbr(mat, material_id):
    """Upgrade a catalog material with the bundled CC0 maps (box-projected).

    Box projection reads the texture in object space, so parametric furniture
    needs no UVs and the grain keeps a constant physical scale (a 0.75 m tile
    on a 1.8 m top tiles 2.4×, on a 0.3 m drawer front 0.4×).  glTF-style
    metallic-roughness: the roughness map drives Roughness, the metal map (when
    the set ships one) drives Metallic.  Missing maps change nothing.
    """
    mapping = PBR_MATERIAL_MAP.get(material_id)
    if not mapping or mat is None or not getattr(mat, "use_nodes", False) or mat.node_tree is None:
        return False
    item = PBR_LIBRARY.get(mapping.get("item"))
    if item is None:
        return False
    folder = pbr_directory() / (item.get("texture_dir") or mapping["item"])
    diffuse_path = folder / "diff.jpg"
    if not diffuse_path.is_file():
        return False
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = _principled_node(nodes)
    if bsdf is None:
        return False
    diffuse = _load_flooring_image(diffuse_path, "sRGB")
    if diffuse is None:
        return False
    coord = nodes.new("ShaderNodeTexCoord")
    scale_node = nodes.new("ShaderNodeMapping")
    scale = 1.0 / float(item.get("repeat_m", 0.8))
    scale_node.inputs["Scale"].default_value = (scale, scale, scale)
    links.new(coord.outputs["Object"], scale_node.inputs["Vector"])
    vector = scale_node.outputs["Vector"]

    def box_image(image, label):
        texture = nodes.new("ShaderNodeTexImage")
        texture.image = image
        texture.label = label
        texture.extension = "REPEAT"
        texture.projection = "BOX"
        texture.projection_blend = 0.3
        links.new(vector, texture.inputs["Vector"])
        return texture

    base = box_image(diffuse, "Furniture Diffuse (CC0)")
    tint_hex = mapping.get("tint") or "#ffffff"
    if tint_hex.lower() != "#ffffff":
        mix = nodes.new("ShaderNodeMixRGB")
        mix.blend_type = "MULTIPLY"
        mix.inputs["Fac"].default_value = 1.0
        links.new(base.outputs["Color"], mix.inputs["Color1"])
        mix.inputs["Color2"].default_value = srgb_hex_to_linear(tint_hex)
        links.new(mix.outputs["Color"], bsdf.inputs["Base Color"])
    else:
        links.new(base.outputs["Color"], bsdf.inputs["Base Color"])
    normal_path = folder / "nor_gl.jpg"
    if normal_path.is_file():
        normal_image = _load_flooring_image(normal_path, "Non-Color")
        if normal_image is not None:
            normal_map = nodes.new("ShaderNodeNormalMap")
            normal_map.inputs["Strength"].default_value = float(item.get("normal_strength", 0.5))
            links.new(box_image(normal_image, "Furniture Normal GL (CC0)").outputs["Color"], normal_map.inputs["Color"])
            links.new(normal_map.outputs["Normal"], bsdf.inputs["Normal"])
    rough_path = folder / "rough.jpg"
    if rough_path.is_file():
        rough_image = _load_flooring_image(rough_path, "Non-Color")
        if rough_image is not None:
            links.new(box_image(rough_image, "Furniture Roughness (CC0)").outputs["Color"], bsdf.inputs["Roughness"])
    metal_path = folder / "metal.jpg"
    if metal_path.is_file() and int(item.get("metallic", 0)):
        metal_image = _load_flooring_image(metal_path, "Non-Color")
        if metal_image is not None:
            links.new(box_image(metal_image, "Furniture Metalness (CC0)").outputs["Color"], bsdf.inputs["Metallic"])
    return True


def _load_flooring_image(path, colorspace):
    try:
        image = bpy.data.images.load(str(path), check_existing=True)
    except Exception:
        return None
    try:
        image.colorspace_settings.name = colorspace
    except Exception:
        pass
    try:
        # Pack the 1k JPEG into the .blend so saved scenes stay self-contained.
        image.pack()
    except Exception:
        pass
    return image


def apply_flooring_textures(mat, item_id, *, tint_override=None):
    """Wire bundled CC0 diff / nor_gl / rough maps into a Principled BSDF.

    ``mat`` already carries its procedural fallback. If the diffuse map is
    missing nothing is rewired, so the procedural material stays intact.
    Returns True when the base-colour map was attached.
    """
    item = FLOORING_LIBRARY.get(item_id)
    if mat is None or item is None or not getattr(mat, "use_nodes", False) or mat.node_tree is None:
        return False
    folder = flooring_directory() / item_id
    diffuse_path = folder / item["files"]["diff"]
    if not diffuse_path.is_file():
        return False
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = _principled_node(nodes)
    if bsdf is None:
        return False
    diffuse = _load_flooring_image(diffuse_path, "sRGB")
    if diffuse is None:
        return False
    # Object-space metres -> one texture tile per repeat_m metres on the floor.
    coord = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    scale = 1.0 / float(item.get("repeat_m", 1.7))
    mapping.inputs["Scale"].default_value = (scale, scale, scale)
    links.new(coord.outputs["Object"], mapping.inputs["Vector"])
    vector = mapping.outputs["Vector"]
    base = nodes.new("ShaderNodeTexImage")
    base.image = diffuse
    base.label = "Flooring Diffuse (CC0)"
    base.extension = "REPEAT"
    links.new(vector, base.inputs["Vector"])
    tint_hex = tint_override or item.get("tint") or "#ffffff"
    if tint_hex.lower() != "#ffffff":
        mix = nodes.new("ShaderNodeMixRGB")
        mix.blend_type = "MULTIPLY"
        mix.inputs["Fac"].default_value = 1.0
        links.new(base.outputs["Color"], mix.inputs["Color1"])
        mix.inputs["Color2"].default_value = srgb_hex_to_linear(tint_hex)
        links.new(mix.outputs["Color"], bsdf.inputs["Base Color"])
    else:
        links.new(base.outputs["Color"], bsdf.inputs["Base Color"])
    normal_path = folder / item["files"]["nor_gl"]
    if normal_path.is_file():
        normal_image = _load_flooring_image(normal_path, "Non-Color")
        if normal_image is not None:
            normal_tex = nodes.new("ShaderNodeTexImage")
            normal_tex.image = normal_image
            normal_tex.label = "Flooring Normal GL (CC0)"
            normal_tex.extension = "REPEAT"
            links.new(vector, normal_tex.inputs["Vector"])
            normal_map = nodes.new("ShaderNodeNormalMap")
            normal_map.inputs["Strength"].default_value = float(item.get("normal_strength", 1.0))
            links.new(normal_tex.outputs["Color"], normal_map.inputs["Color"])
            links.new(normal_map.outputs["Normal"], bsdf.inputs["Normal"])
    rough_path = folder / item["files"]["rough"]
    if rough_path.is_file():
        rough_image = _load_flooring_image(rough_path, "Non-Color")
        if rough_image is not None:
            rough_tex = nodes.new("ShaderNodeTexImage")
            rough_tex.image = rough_image
            rough_tex.label = "Flooring Roughness (CC0)"
            rough_tex.extension = "REPEAT"
            links.new(vector, rough_tex.inputs["Vector"])
            links.new(rough_tex.outputs["Color"], bsdf.inputs["Roughness"])
    coat = _input(bsdf, "Coat Weight")
    if coat is not None:
        coat.default_value = float(item.get("clearcoat", 0.06))
    return True


def _flooring_fallback_material(name, identifier, item):
    """Procedural material shown underneath (and on failure of) the PBR maps."""
    if identifier in MATERIAL_PRESETS:
        color, roughness, metallic, preset_texture = MATERIAL_PRESETS[identifier]
        clearcoat, coat_rough, sheen, sheen_rough = MATERIAL_FINISH.get(identifier, (0.0, 0.3, 0.0, 0.6))
        secondary_hex = MATERIAL_SECONDARY.get(identifier)
        grain = srgb_hex_to_linear(secondary_hex)[:3] if secondary_hex else None
        return principled_material(
            name, color, roughness, metallic, preset_texture,
            clearcoat=clearcoat, clearcoat_roughness=coat_rough,
            sheen=sheen, sheen_roughness=sheen_rough, grain=grain,
        )
    tint = srgb_hex_to_linear(item.get("tint", "#ffffff"))
    return principled_material(
        name, tint, float(item.get("roughness", 0.5)), 0.0, None,
        clearcoat=float(item.get("clearcoat", 0.06)), clearcoat_roughness=0.3,
    )


def floor_zone_material(identifier):
    """Finish-zone material with a dedicated name (never shared with furniture)."""
    item_id, item = flooring_item_for(identifier)
    if item_id is None:
        return catalog_material(identifier)
    name = f"Floor zone {identifier}"
    existing = bpy.data.materials.get(name)
    if existing:
        return existing
    mat = _flooring_fallback_material(name, identifier, item)
    apply_flooring_textures(mat, item_id, tint_override=FLOORING_MATERIAL_TINTS.get(identifier))
    return mat


def floor_slab_finish_material(identifier, tone_hex=None):
    """Slab finish: procedural plank base upgraded with CC0 PBR maps when bundled."""
    name = f"Floor finish {identifier}"
    existing = bpy.data.materials.get(name)
    if existing:
        return existing
    mat = wood_floor_material(name, tone_hex=tone_hex)
    if tone_hex is None:
        item_id, _item = flooring_item_for(identifier)
        if item_id is not None:
            apply_flooring_textures(mat, item_id)
    return mat


def catalog_material(identifier, texture=None):
    existing = bpy.data.materials.get(identifier)
    if existing:
        return existing
    if identifier and identifier.startswith("#") and len(identifier) == 7:
        # Custom furniture carries client-picked colors as "#rrggbb".
        color = srgb_hex_to_linear(identifier)
        return principled_material(
            f"Custom {identifier}", color, 0.62, texture=texture,
            sheen=0.35 if texture == "fabric" else 0.0, clearcoat=0.04 if texture == "leather" else 0.0,
            grain=tuple(c * 0.72 for c in color[:3]),
        )
    preset = MATERIAL_PRESETS.get(identifier)
    if preset is None:
        return principled_material(identifier, (0.45, 0.45, 0.43, 1), 0.65, 0.0, None)
    color, roughness, metallic, preset_texture = preset
    clearcoat, coat_rough, sheen, sheen_rough = MATERIAL_FINISH.get(identifier, (0.0, 0.3, 0.0, 0.6))
    # Secondary tone: darker grain/vein for wood and stone, subtle weave
    # shadow for fabric and leather.
    secondary_hex = MATERIAL_SECONDARY.get(identifier)
    grain = srgb_hex_to_linear(secondary_hex)[:3] if secondary_hex else None
    mat = principled_material(
        identifier, color, roughness, metallic, preset_texture,
        clearcoat=clearcoat, clearcoat_roughness=coat_rough,
        sheen=sheen, sheen_roughness=sheen_rough, grain=grain,
        transmission=0.9 if preset_texture == "glass" else 0.0,
    )
    apply_furniture_pbr(mat, identifier)
    return mat


def wood_floor_material(identifier="Wood plank floor", tone_hex=None):
    """Procedural plank flooring: brick-laid planks, grain noise, seam bump.

    ``tone_hex`` (a "#rrggbb" client/style pick) recolors the plank palette
    while keeping the plank layout, grain and seams identical.
    """
    existing = bpy.data.materials.get(identifier)
    if existing:
        return existing
    mat = bpy.data.materials.new(identifier)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = _principled_node(nodes)
    bsdf.inputs["Roughness"].default_value = 0.42
    coord = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Rotation"].default_value = (0, 0, math.radians(90))
    links.new(coord.outputs["Object"], mapping.inputs["Vector"])
    planks = nodes.new("ShaderNodeTexBrick")
    planks.offset = 0.5
    planks.offset_frequency = 2
    planks.squash = 1.0
    tone = srgb_hex_to_linear(tone_hex)[:3] if tone_hex else (0.285, 0.213, 0.152)
    palette = {
        "Color1": (*tone, 1),
        "Color2": (*(c * 0.84 for c in tone), 1),
        "Mortar": (*(c * 0.42 for c in tone), 1),
    }
    for input_name, value in (
        ("Scale", 1.0),
        ("Mortar Size", 0.0035),
        ("Mortar Smooth", 0.1),
        ("Brick Width", 1.42),
        ("Row Height", 0.165),
        ("Color1", palette["Color1"]),
        ("Color2", palette["Color2"]),
        ("Mortar", palette["Mortar"]),
    ):
        try:
            planks.inputs[input_name].default_value = value
        except KeyError:
            pass
    links.new(mapping.outputs["Vector"], planks.inputs["Vector"])
    grain = nodes.new("ShaderNodeTexNoise")
    grain.inputs["Scale"].default_value = 9.0
    grain.inputs["Detail"].default_value = 8.0
    grain.inputs["Distortion"].default_value = 1.6
    grain_mapping = nodes.new("ShaderNodeMapping")
    grain_mapping.inputs["Scale"].default_value = (1.0, 24.0, 1.0)
    links.new(mapping.outputs["Vector"], grain_mapping.inputs["Vector"])
    links.new(grain_mapping.outputs["Vector"], grain.inputs["Vector"])
    grain_ramp = nodes.new("ShaderNodeValToRGB")
    grain_ramp.color_ramp.elements[0].color = (0.78, 0.75, 0.72, 1)
    grain_ramp.color_ramp.elements[1].color = (1.08, 1.05, 1.02, 1)
    links.new(grain.outputs["Fac"], grain_ramp.inputs["Fac"])
    grain_mix = nodes.new("ShaderNodeMixRGB")
    grain_mix.blend_type = "MULTIPLY"
    grain_mix.inputs["Fac"].default_value = 0.55
    links.new(planks.outputs["Color"], grain_mix.inputs["Color1"])
    links.new(grain_ramp.outputs["Color"], grain_mix.inputs["Color2"])
    links.new(grain_mix.outputs["Color"], bsdf.inputs["Base Color"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.16
    bump.inputs["Distance"].default_value = 0.006
    links.new(planks.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    # Varnished-wood response: gloss varies with the grain instead of a flat 0.38.
    rough_map = nodes.new("ShaderNodeMapRange")
    rough_map.inputs["From Min"].default_value = 0.25
    rough_map.inputs["From Max"].default_value = 0.75
    rough_map.inputs["To Min"].default_value = 0.34
    rough_map.inputs["To Max"].default_value = 0.52
    links.new(grain.outputs["Fac"], rough_map.inputs["Value"])
    links.new(rough_map.outputs["Result"], bsdf.inputs["Roughness"])
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.12
    return mat


def shade_smooth(obj):
    """Smooth shading with a bevel-friendly angle limit (Blender 4+/5)."""
    if obj is None or not getattr(obj, "data", None):
        return obj
    try:
        for polygon in obj.data.polygons:
            polygon.use_smooth = True
    except AttributeError:
        return obj
    try:
        modifier = obj.modifiers.new("Smooth by Angle", "NODES")
        node_group = bpy.data.node_groups.get("Smooth by Angle")
        if node_group:
            modifier.node_group = node_group
        else:
            obj.modifiers.remove(modifier)
    except Exception:
        pass
    return obj


def link_to_collection(obj, collection):
    collection.objects.link(obj)
    bpy.context.collection.objects.unlink(obj)


def cube(name, location, dimensions, mat, collection, bevel=0.0):
    bpy.ops.mesh.primitive_cube_add(location=location)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = dimensions
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel > 0:
        modifier = obj.modifiers.new("Soft edges", "BEVEL")
        modifier.width = bevel
        modifier.segments = 4
        modifier.limit_method = "ANGLE"
        modifier.angle_limit = math.radians(52)
    obj.data.materials.append(mat)
    link_to_collection(obj, collection)
    shade_smooth(obj)
    return obj


def sphere(name, location, radius, mat, collection, scale=(1.0, 1.0, 1.0)):
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=24, ring_count=16, radius=radius, location=location
    )
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    link_to_collection(obj, collection)
    shade_smooth(obj)
    return obj


def cylinder(name, location, radius, depth, mat, collection, rotation=(0, 0, 0), vertices=24):
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=vertices, radius=radius, depth=depth, location=location, rotation=rotation
    )
    obj = bpy.context.object
    obj.name = name
    obj.data.materials.append(mat)
    link_to_collection(obj, collection)
    shade_smooth(obj)
    return obj


def cylinder_between(name, start, end, radius, mat, collection):
    start_v, end_v = Vector(start), Vector(end)
    direction = end_v - start_v
    if direction.length < 0.001:
        return None
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=radius, depth=direction.length, location=(start_v + end_v) / 2)
    obj = bpy.context.object
    obj.name = name
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = direction.to_track_quat("Z", "Y")
    obj.data.materials.append(mat)
    link_to_collection(obj, collection)
    return obj


def parent_parts_at_origin(root, parts, x, z):
    root.location = (x, 0, z)
    for part in parts:
        part.parent = root
        part.location.x -= x
        part.location.z -= z


def rotate_plan(offset_x, offset_z, angle):
    """Rotate a plan-space (x, z) offset by angle around the Y axis."""
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    return (offset_x * cos_a + offset_z * sin_a, -offset_x * sin_a + offset_z * cos_a)


def accent_material(name, hex_value, roughness=0.5, metallic=0.0, texture=None, **kwargs):
    """Renderer-internal accent finish (brass, ceramic, linen) from sRGB hex."""
    existing = bpy.data.materials.get(name)
    if existing:
        return existing
    color = srgb_hex_to_linear(hex_value)
    grain = tuple(channel * 0.74 for channel in color[:3])
    return principled_material(name, color, roughness, metallic, texture, grain=grain, **kwargs)


def tapered_between(name, start, end, radius_start, radius_end, mat, collection, vertices=20):
    """Tapered round leg / branch from ``start`` (radius_start) to ``end``."""
    start_v, end_v = Vector(start), Vector(end)
    direction = end_v - start_v
    if direction.length < 0.001:
        return None
    bpy.ops.mesh.primitive_cone_add(
        vertices=vertices, radius1=radius_start, radius2=radius_end,
        depth=direction.length, location=(start_v + end_v) / 2,
    )
    obj = bpy.context.object
    obj.name = name
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = direction.to_track_quat("Z", "Y")
    obj.data.materials.append(mat)
    link_to_collection(obj, collection)
    shade_smooth(obj)
    return obj


def leaf_mesh(name, location, rotation, length, width, mat, collection):
    """Pointed lanceolate leaf folded along its midrib (+Y is the tip)."""
    half = length / 2
    lift = 0.014 * length
    vertices = [
        (0.0, -half, 0.0),
        (width * 0.5, -half * 0.22, lift),
        (0.0, half, 0.0),
        (-width * 0.5, -half * 0.22, lift),
        (0.0, -half * 0.18, -lift * 0.5),
    ]
    faces = [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = rotation
    obj.data.materials.append(mat)
    shade_smooth(obj)
    return obj


def add_sofa(asset, mat, collection):
    """Low-back tailored sofa: rounded platform, crown cushions with piping,
    leaning back cushions, splayed walnut legs with brass ferrules."""
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    angle = math.radians(asset.get("rotation_deg", 0))
    params = asset.get("custom_params") or {}
    cushion_count = max(1, min(4, int(params.get("cushion_count", 3) or 3)))
    arm_style = str(params.get("arm_style", "square") or "square")
    leg_style = str(params.get("leg_style", "wood") or "wood")
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    accent = catalog_material("mat_leather_brown")
    accent2 = catalog_material("mat_fabric_gray")
    throw_mat = catalog_material("mat_linen_green")
    leg_material = catalog_material("mat_metal_black") if leg_style == "metal" else catalog_material("mat_walnut")
    brass = accent_material("Satin brass", ACCENT_BRASS, 0.32, 0.85, "metal")
    leg_h = 0.13 if height >= 0.7 else 0.10
    base_h = min(0.16, height * 0.21)
    base_top = leg_h + base_h
    seat_h = min(0.16, height * 0.20)
    arm_w = max(0.12, min(0.16, width * 0.058))
    arm_top = min(height * 0.74, base_top + seat_h + 0.135)
    frame_thick = 0.17
    back_top = height * 0.88
    frame_bottom = leg_h + base_h * 0.45
    parts = [
        cube("Sofa upholstered base", (x, leg_h + base_h / 2, z), (width - 0.03, base_h, depth - 0.05), mat, collection, 0.045),
        cube("Sofa back frame", (x, (back_top + frame_bottom) / 2, z + depth / 2 - frame_thick / 2 - 0.015), (width - 0.03, back_top - frame_bottom, frame_thick), mat, collection, 0.055),
    ]
    if arm_style == "none":
        inner_w = width - 0.06
    else:
        inner_w = width - 2 * arm_w - 0.03
        if arm_style == "round":
            radius = arm_w * 0.52
            for sign, label in ((-1, "L"), (1, "R")):
                parts.append(cylinder(
                    f"Sofa round arm {label}", (x + sign * (width / 2 - radius), arm_top - radius, z - 0.01),
                    radius, depth - 0.06, mat, collection, rotation=(math.pi / 2, 0, 0), vertices=32,
                ))
        else:
            for sign, label in ((-1, "L"), (1, "R")):
                parts.append(cube(
                    f"Sofa arm {label}", (x + sign * (width / 2 - arm_w / 2 - 0.012), (leg_h + arm_top) / 2, z - 0.01),
                    (arm_w, arm_top - leg_h, depth - 0.04), mat, collection, 0.05,
                ))
    gap = 0.012
    cushion_w = (inner_w - gap * (cushion_count - 1)) / cushion_count
    seat_depth = depth - 0.335
    seat_z = z - depth / 2 + 0.045 + seat_depth / 2
    seat_y = base_top + seat_h / 2 - 0.004
    back_h = max(0.22, height - base_top - seat_h - 0.02)
    back_z = z + depth / 2 - frame_thick - 0.03 - 0.075
    back_y = height - back_h / 2 - 0.035
    piping = principled_material(f"{asset['id']}_piping", (*tuple(c * 0.78 for c in mat.diffuse_color[:3]), 1), 0.9, 0.0, "fabric")
    for index in range(cushion_count):
        center_x = x - inner_w / 2 + cushion_w / 2 + index * (cushion_w + gap)
        parts.append(cube(
            f"Sofa seat cushion {index+1}", (center_x, seat_y, seat_z),
            (cushion_w, seat_h, seat_depth), mat, collection, min(0.06, seat_h * 0.42),
        ))
        # Tailored welt cord across the front edge of every seat cushion.
        parts.append(cube(
            f"Sofa seat piping {index+1}", (center_x, seat_y + seat_h * 0.28, seat_z - seat_depth / 2 + 0.004),
            (cushion_w - 0.03, 0.018, 0.018), piping, collection, 0.009,
        ))
        back_cushion = cube(
            f"Sofa back cushion {index+1}", (center_x, back_y, back_z),
            (cushion_w - 0.004, back_h, 0.175), mat, collection, min(0.07, back_h * 0.3),
        )
        back_cushion.rotation_euler[0] = math.radians(7)
        parts.append(back_cushion)
    # Two accent pillows only: cognac leather and charcoal chenille.
    pillow_size = min(0.44, width * 0.18)
    for sign, pillow_mat, label, roll in ((-1, accent, "cognac leather", 0.12), (1, accent2, "charcoal chenille", -0.1)):
        pillow = cube(
            f"Sofa accent pillow {label}", (x + sign * (inner_w / 2 - pillow_size * 0.58), seat_y + seat_h / 2 + pillow_size * 0.36, seat_z + seat_depth * 0.24),
            (pillow_size, pillow_size, 0.15), pillow_mat, collection, 0.062,
        )
        pillow.rotation_euler[0] = math.radians(16)
        pillow.rotation_euler[1] = math.radians(sign * -9)
        pillow.rotation_euler[2] = roll
        parts.append(pillow)
    # Splayed tapered walnut legs with slim brass ferrules.
    for dx in (-1, 1):
        for dz in (-1, 1):
            top_x, top_z = x + dx * (width / 2 - 0.15), z + dz * (depth / 2 - 0.13)
            foot_x, foot_z = top_x + dx * 0.045, top_z + dz * 0.04
            parts.append(tapered_between(f"Sofa leg {dx}{dz}", (foot_x, 0.035, foot_z), (top_x, leg_h + 0.01, top_z), 0.017, 0.032, leg_material, collection))
            parts.append(cylinder(f"Sofa brass ferrule {dx}{dz}", (foot_x, 0.018, foot_z), 0.019, 0.036, brass, collection, vertices=20))
    # Folded wool throw over the right arm.
    arm_x = x + width / 2 - arm_w / 2 - 0.012
    parts.append(cube("Sofa throw top", (arm_x, arm_top + 0.016, z - 0.06), (arm_w + 0.05, 0.035, depth * 0.5), throw_mat, collection, 0.016))
    parts.append(cube("Sofa throw drape", (x + width / 2 + 0.012, arm_top - 0.17, z - 0.06), (0.036, 0.36, depth * 0.5), throw_mat, collection, 0.016))
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = angle
    return root


def add_bed(asset, mat, collection):
    """Upholstered bed: recessed walnut plinth, channel-tufted headboard,
    layered white linen bedding, euro shams and a folded wool throw."""
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    white = accent_material(f"{asset['id']}_bedding", ACCENT_LINEN_WHITE, 0.9, 0.0, "fabric", sheen=0.45, sheen_roughness=0.6)
    walnut = catalog_material("mat_walnut")
    throw_mat = catalog_material("mat_linen_green")
    lumbar_mat = catalog_material("mat_leather_brown")
    parts = [
        cube("Bed recessed plinth", (x, 0.055, z + 0.04), (width * 0.84, 0.11, depth * 0.80), walnut, collection, 0.015),
        cube("Bed upholstered base", (x, 0.215, z), (width, 0.23, depth * 0.965), mat, collection, 0.038),
        cube("Bed headboard backing", (x, (height + 0.12) / 2, z + depth / 2 - 0.055), (width * 1.03, height - 0.12, 0.10), mat, collection, 0.035),
    ]
    # Vertical channel tufting across the full headboard width.
    channels = max(5, min(9, round(width / 0.27)))
    channel_span = width * 1.01
    channel_w = channel_span / channels
    for index in range(channels):
        channel_x = x - channel_span / 2 + channel_w * (index + 0.5)
        parts.append(cube(
            f"Headboard channel {index+1}", (channel_x, (height + 0.16) / 2, z + depth / 2 - 0.085),
            (channel_w - 0.012, height - 0.17, 0.13), mat, collection, 0.052,
        ))
    mattress_top = 0.58
    parts.extend([
        cube("Bed mattress", (x, 0.46, z - depth * 0.03), (width * 0.94, 0.24, depth * 0.88), white, collection, 0.05),
        # Duvet starts below the pillows and drapes past the mattress edge.
        cube("Bed duvet", (x, 0.598, z - depth * 0.185), (width * 1.0, 0.105, depth * 0.60), mat, collection, 0.038),
        cube("Bed turned-back sheet", (x, 0.658, z + depth * 0.085), (width * 0.985, 0.05, depth * 0.15), white, collection, 0.024),
        cube("Bed wool throw", (x, 0.667, z - depth * 0.30), (width * 1.025, 0.038, depth * 0.24), throw_mat, collection, 0.016),
    ])
    # Side drape of the throw over the mattress edge.
    for sign in (-1, 1):
        parts.append(cube(
            f"Bed throw drape {sign}", (x + sign * (width * 0.512), 0.56, z - depth * 0.30),
            (0.026, 0.24, depth * 0.24), throw_mat, collection, 0.012,
        ))
    sham_h = max(0.30, min(0.46, height * 0.42))
    for index, sign in enumerate((-1, 1)):
        sham = cube(
            f"Bed euro sham {index+1}", (x + sign * width * 0.215, mattress_top + sham_h / 2 - 0.035, z + depth * 0.365),
            (width * 0.36, sham_h, 0.15), mat, collection, 0.058,
        )
        sham.rotation_euler[0] = math.radians(15)
        parts.append(sham)
        sleeper = cube(
            f"Bed sleeping pillow {index+1}", (x + sign * width * 0.205, mattress_top + 0.085, z + depth * 0.215),
            (width * 0.38, 0.16, depth * 0.19), white, collection, 0.07,
        )
        sleeper.rotation_euler[0] = math.radians(20)
        sleeper.rotation_euler[2] = math.radians(sign * 1.5)
        parts.append(sleeper)
    lumbar = cube(
        "Bed leather lumbar cushion", (x, mattress_top + 0.12, z + depth * 0.11),
        (width * 0.30, 0.25, 0.12), lumbar_mat, collection, 0.055,
    )
    lumbar.rotation_euler[0] = math.radians(18)
    parts.append(lumbar)
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_table(asset, mat, collection):
    """Dining tables (walnut/travertine trestle with cognac chairs) and the
    travertine coffee table with a walnut shelf and bronze frame."""
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    metal = catalog_material("mat_metal_black")
    walnut = catalog_material("mat_walnut")
    brass = accent_material("Satin brass", ACCENT_BRASS, 0.32, 0.85, "metal")
    ceramic = accent_material("Matte ceramic", ACCENT_CERAMIC, 0.34, 0.0, "stone")
    catalog_id = str(asset.get("catalog_id", ""))
    is_dining = "dining" in catalog_id and "coffee" not in catalog_id
    material_id = str(asset.get("material_id", ""))
    stone_top = material_id == "mat_stone_light"
    parts = []
    if is_dining:
        top_thickness = 0.045 if not stone_top else 0.05
        parts.append(cube("Table top", (x, height - top_thickness / 2, z), (width, top_thickness, depth), mat, collection, 0.02))
        parts.append(cube("Table under-rail", (x, height - top_thickness - 0.022, z), (width * 0.68, 0.04, depth * 0.66), walnut, collection, 0.012))
        leg_mat = walnut if stone_top else mat
        for sign in (-1, 1):
            parts.append(cube(
                f"Table trestle {sign}", (x + sign * width * 0.33, (height - top_thickness) / 2, z),
                (0.075, height - top_thickness, depth * 0.70), leg_mat, collection, 0.028,
            ))
        parts.append(cylinder_between("Table brass stretcher", (x - width * 0.31, 0.15, z), (x + width * 0.31, 0.15, z), 0.013, brass, collection))
        chair_mat = catalog_material("mat_leather_brown")
        chair_w = max(0.44, min(0.50, width * 0.20))
        for index in (-1, 0, 1):
            for side in (-1, 1):
                chair_x = x + index * width * 0.30
                chair_z = z + side * (depth / 2 + 0.30)
                parts.append(cube("Dining chair seat", (chair_x, 0.46, chair_z), (chair_w, 0.10, 0.44), chair_mat, collection, 0.045))
                back = cube("Dining chair back", (chair_x, 0.72, chair_z + side * 0.205), (chair_w * 0.95, 0.34, 0.075), chair_mat, collection, 0.036)
                back.rotation_euler[0] = side * math.radians(7)
                parts.append(back)
                for leg_dx in (-(chair_w / 2 - 0.045), chair_w / 2 - 0.045):
                    for leg_dz in (-0.17, 0.17):
                        foot = (chair_x + leg_dx * 1.08, 0.0, chair_z + leg_dz * 1.1)
                        head = (chair_x + leg_dx * 0.9, 0.43, chair_z + leg_dz * 0.92)
                        parts.append(tapered_between("Dining chair leg", foot, head, 0.014, 0.026, walnut, collection, vertices=16))
                    parts.append(cube(
                        "Dining chair back post", (chair_x + leg_dx, 0.65, chair_z + side * 0.225),
                        (0.032, 0.44, 0.032), walnut, collection, 0.012,
                    ))
    else:
        # Coffee table: honed travertine slab on a bronze frame + walnut shelf.
        top_t = 0.055
        parts.append(cube("Coffee table stone top", (x, height - top_t / 2, z), (width, top_t, depth), mat, collection, 0.024))
        parts.append(cube("Coffee table apron", (x, height - top_t - 0.018, z), (width * 0.90, 0.036, depth * 0.86), walnut if stone_top else mat, collection, 0.012))
        shelf_y = 0.125
        parts.append(cube("Coffee table shelf", (x, shelf_y, z), (width * 0.84, 0.032, depth * 0.72), walnut if stone_top else mat, collection, 0.014))
        for dx in (-1, 1):
            for dz in (-1, 1):
                leg_x = x + dx * (width / 2 - 0.065)
                leg_z = z + dz * (depth / 2 - 0.065)
                parts.append(tapered_between(
                    "Coffee table leg", (leg_x - dx * 0.012, 0.0, leg_z - dz * 0.012),
                    (leg_x, height - top_t - 0.01, leg_z), 0.013, 0.019, metal, collection, vertices=20,
                ))
        # Styling: ribbed ceramic bowl and two art books, restrained.
        bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=0.115, location=(x + width * 0.16, height + 0.045, z + depth * 0.03))
        bowl = bpy.context.object; bowl.name = "Coffee table ceramic bowl"
        bowl.scale = (1.0, 0.42, 1.0)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        bowl.data.materials.append(ceramic); link_to_collection(bowl, collection); shade_smooth(bowl); parts.append(bowl)
        parts.append(cube("Coffee table book top", (x - width * 0.21, height + 0.019, z - depth * 0.03), (0.28, 0.038, 0.21), catalog_material("mat_fabric_gray"), collection, 0.008))
        book = cube("Coffee table book bottom", (x - width * 0.22, height + 0.044, z - depth * 0.02), (0.24, 0.03, 0.18), accent_material("Smoked oak cover", ACCENT_SMOKE_OAK, 0.55, 0.0, "wood"), collection, 0.008)
        book.rotation_euler[2] = math.radians(9)
        parts.append(book)
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_cabinet(asset, mat, collection):
    """Handleless joinery: flush door fronts in the chosen finish, shadow
    reveals, slim brass bar pulls and a stone worktop for kitchen / vanity."""
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    catalog_id = str(asset.get("catalog_id") or "")
    is_kitchen = catalog_id.startswith("kitchen_base")
    is_vanity = catalog_id.startswith("bath_vanity")
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    brass = accent_material("Satin brass", ACCENT_BRASS, 0.32, 0.85, "metal")
    shadow = principled_material(f"{asset['id']}_reveal", (0.035, 0.03, 0.026, 1), 0.6)
    stone = catalog_material("mat_stone_light")
    counter_t = 0.04
    if is_vanity:
        body_bottom = 0.28
        body_top = height - counter_t
        parts = [cube("Vanity stone top", (x, height - counter_t / 2, z), (width, counter_t, depth * 1.02), stone, collection, 0.01)]
    elif is_kitchen:
        body_bottom = 0.09
        body_top = height - counter_t
        parts = [
            cube("Kitchen stone worktop", (x, height - counter_t / 2, z), (width, counter_t, depth * 1.02), stone, collection, 0.01),
            cube("Kitchen recessed toe kick", (x, 0.045, z + 0.03), (width * 0.96, 0.09, depth * 0.84), shadow, collection, 0.008),
        ]
    else:
        body_bottom = 0.06
        body_top = height
        parts = [cube("Cabinet recessed plinth", (x, 0.03, z + 0.02), (width * 0.97, 0.06, depth * 0.86), shadow, collection, 0.006)]
    body_h = body_top - body_bottom
    parts.append(cube("Cabinet carcass", (x, (body_top + body_bottom) / 2, z + 0.012), (width, body_h, depth - 0.024), mat, collection, 0.012))
    door_count = 4 if width > 1.6 else 2
    gap = 0.006
    door_width = (width - 0.024 - gap * (door_count - 1)) / door_count
    door_h = body_h - 0.02
    front_z = z - depth / 2 + 0.012
    for index in range(door_count):
        door_x = x - width / 2 + 0.012 + door_width / 2 + index * (door_width + gap)
        parts.append(cube(
            f"Cabinet door {index+1}", (door_x, body_bottom + body_h / 2, front_z),
            (door_width, door_h, 0.022), mat, collection, 0.007,
        ))
        if is_vanity or is_kitchen:
            # Slim vertical brass bar near the opening edge.
            handle_x = door_x + (-1 if index % 2 == 0 else 1) * (door_width / 2 - 0.05)
            handle_y = body_bottom + door_h * (0.72 if is_kitchen else 0.62)
            parts.append(cube(
                f"Cabinet brass pull {index+1}", (handle_x, handle_y, front_z - 0.028),
                (0.016, min(0.24, door_h * 0.26), 0.02), brass, collection, 0.007,
            ))
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_chair(asset, mat, collection):
    """Lounge chair (cognac leather, walnut frame) or dining chair."""
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    walnut = catalog_material("mat_walnut")
    brass = accent_material("Satin brass", ACCENT_BRASS, 0.32, 0.85, "metal")
    is_lounge = width > 0.62
    parts = []
    if is_lounge:
        seat_y, seat_h, seat_d = 0.52, 0.16, depth * 0.74
        seat_w = width * 0.84
        parts.append(cube("Lounge chair seat cushion", (x, seat_y, z - 0.035), (seat_w, seat_h, seat_d), mat, collection, 0.062))
        back_h = min(0.46, height - 0.41)
        back = cube("Lounge chair back cushion", (x, seat_y + back_h * 0.27, z + depth * 0.345), (width * 0.80, back_h, 0.155), mat, collection, 0.062)
        back.rotation_euler[0] = math.radians(13)
        parts.append(back)
        # Walnut side rails under the seat.
        for sign in (-1, 1):
            parts.append(cube(f"Lounge chair side rail {sign}", (x + sign * (seat_w / 2 + 0.022), 0.42, z - 0.03), (0.045, 0.06, seat_d * 0.94), walnut, collection, 0.014))
        parts.append(cube("Lounge chair front rail", (x, 0.42, z - 0.035 - seat_d / 2 + 0.01), (seat_w * 0.96, 0.055, 0.045), walnut, collection, 0.014))
        arm_x = width / 2 - 0.055
        arm_y = 0.635
        for sign in (-1, 1):
            # Front leg -> seat rail -> arm post.
            parts.append(tapered_between("Lounge chair front leg", (x + sign * (arm_x + 0.035), 0.0, z - depth / 2 + 0.075), (x + sign * arm_x, 0.42, z - depth / 2 + 0.10), 0.017, 0.03, walnut, collection))
            parts.append(cylinder(f"Lounge chair front leg ferrule {sign}", (x + sign * (arm_x + 0.035), 0.02, z - depth / 2 + 0.075), 0.019, 0.04, brass, collection, vertices=20))
            parts.append(tapered_between("Lounge chair arm post", (x + sign * arm_x, 0.42, z - depth / 2 + 0.10), (x + sign * arm_x, arm_y, z - depth / 2 + 0.115), 0.022, 0.018, walnut, collection))
            # Rear leg sweeps up into the arm support.
            parts.append(tapered_between("Lounge chair rear post", (x + sign * (arm_x + 0.02), 0.0, z + depth / 2 - 0.065), (x + sign * arm_x, arm_y + 0.01, z + depth / 2 - 0.10), 0.018, 0.028, walnut, collection))
            parts.append(cylinder(f"Lounge chair rear ferrule {sign}", (x + sign * (arm_x + 0.02), 0.02, z + depth / 2 - 0.065), 0.02, 0.04, brass, collection, vertices=20))
            armrest = cube(f"Lounge chair armrest {sign}", (x + sign * arm_x, arm_y + 0.012, z - 0.005), (0.062, 0.044, depth * 0.76), walnut, collection, 0.02)
            parts.append(armrest)
        lumbar_mat = catalog_material("mat_linen_warm")
        lumbar = cube("Lounge chair lumbar cushion", (x, seat_y + seat_h / 2 + 0.105, z + depth * 0.085), (seat_w * 0.62, 0.24, 0.115), lumbar_mat, collection, 0.052)
        lumbar.rotation_euler[0] = math.radians(15)
        parts.append(lumbar)
    else:
        seat_y = 0.455
        parts.append(cube("Dining chair seat cushion", (x, seat_y, z - 0.005), (width * 0.94, 0.105, depth * 0.94), mat, collection, 0.048))
        back_h = max(0.24, min(0.34, height - 0.56))
        back = cube("Dining chair back cushion", (x, seat_y + back_h * 0.78, z + depth * 0.415), (width * 0.90, back_h, 0.075), mat, collection, 0.036)
        back.rotation_euler[0] = math.radians(7)
        parts.append(back)
        for dx in (-1, 1):
            for dz in (-1, 1):
                foot = (x + dx * width * 0.41, 0.0, z + dz * depth * 0.39)
                if dz > 0:
                    head = (x + dx * width * 0.385, height - 0.06, z + depth * 0.455)
                else:
                    head = (x + dx * width * 0.36, seat_y - 0.02, z - depth * 0.33)
                parts.append(tapered_between("Dining chair leg", foot, head, 0.014, 0.024, walnut, collection, vertices=18))
                parts.append(cylinder("Dining chair leg ferrule", (foot[0], 0.016, foot[2]), 0.016, 0.032, brass, collection, vertices=18))
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_table_lamp(asset, mat, collection):
    """Sculptural table lamp: bronze disc base, brass stem, linen drum shade
    glowing at a warm 2700K instead of a blown-out orange cone."""
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, height = asset["width_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    base_mat = mat if str(asset.get("material_id", "")) != "mat_metal_black" else accent_material("Dark bronze", "#2B2927", 0.34, 0.85, "metal")
    brass = accent_material("Satin brass", ACCENT_BRASS, 0.3, 0.88, "metal")
    shade_mat = emissive_material(f"{asset['id']}_linen_shade", (1.0, .74, .5, 1), 1.35)
    parts = [
        cylinder("Lamp base plinth", (x, .016, z), width * .30, .032, base_mat, collection, vertices=40),
        tapered_between("Lamp body", (x, .03, z), (x, height * .17, z), width * .24, width * .14, base_mat, collection, vertices=40),
        cylinder("Lamp brass collar", (x, height * .185, z), width * .07, .026, brass, collection, vertices=28),
        cylinder("Lamp stem", (x, height * .41, z), .011, height * .46, brass, collection, vertices=24),
        cylinder("Lamp shade top ring", (x, height * .645, z), width * .30, .012, brass, collection, vertices=40),
    ]
    bpy.ops.mesh.primitive_cone_add(vertices=48, radius1=width * .46, radius2=width * .31, depth=height * .31, location=(x, height * .79, z))
    shade = bpy.context.object; shade.name = "Lamp linen shade"
    for polygon in shade.data.polygons:
        polygon.use_smooth = True
    shade.data.materials.append(shade_mat); link_to_collection(shade, collection); parts.append(shade)
    bulb = sphere("Lamp warm bulb", (x, height * .76, z), .034, emissive_material(f"{asset['id']}_bulb", (1.0, .8, .56, 1), 6.0), collection)
    parts.append(bulb)
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_tv(asset, mat, collection):
    """Wall-mounted TV: anti-glare screen, slim bronze bezel, wall bracket."""
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, height = asset["width_mm"] / 1000, asset["height_mm"] / 1000
    angle = math.radians(asset.get("rotation_deg", 0))
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    screen_mat = principled_material(f"{asset['id']}_screen", (0.012, 0.013, 0.016, 1), .16, .25)
    bezel = accent_material("TV bronze bezel", "#1E1D1C", 0.38, 0.7, "metal")
    center_y = 1.15
    parts = [
        cube("TV bezel", (x, center_y, z + .004), (width + .012, height + .012, .034), bezel, collection, .006),
        cube("TV screen", (x, center_y, z - .017), (width - .008, height - .008, .008), screen_mat, collection, .003),
        cube("TV wall bracket", (x, center_y, z + .04), (width * .32, height * .32, .045), bezel, collection, .008),
    ]
    led = cube("TV standby LED", (x + width * .40, center_y - height * .46, z - .022), (.012, .004, .004), emissive_material(f"{asset['id']}_led", (1.0, .52, .26, 1), 1.2), collection, 0.0)
    parts.append(led)
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = angle
    return root


def add_tv_cabinet(asset, mat, collection):
    """Floating walnut media console: veneered flap fronts with shadow
    reveals, bronze pulls and a concealed warm LED wash underneath."""
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    metal = catalog_material("mat_metal_black")
    brass = accent_material("Satin brass", ACCENT_BRASS, 0.32, 0.85, "metal")
    body_y = 0.32 + height / 2
    body_h = height - 0.03
    parts = [cube("TV cabinet body", (x, body_y, z), (width, body_h, depth), mat, collection, 0.022)]
    flap_count = 3
    gap = 0.008
    flap_w = (width - 0.04 - gap * (flap_count - 1)) / flap_count
    front_z = z - depth / 2 - 0.002
    for index in range(flap_count):
        flap_x = x - width / 2 + 0.02 + flap_w / 2 + index * (flap_w + gap)
        parts.append(cube(
            f"TV cabinet flap {index+1}", (flap_x, body_y, front_z),
            (flap_w, body_h - 0.036, 0.022), mat, collection, 0.008,
        ))
        parts.append(cube(
            f"TV cabinet brass lip {index+1}", (flap_x, body_y + body_h / 2 - 0.052, front_z - 0.014),
            (flap_w * 0.42, 0.012, 0.012), brass, collection, 0.005,
        ))
    led_mat = emissive_material(f"{asset['id']}_led_strip", (1.0, .72, .46, 1), 4.0)
    parts.append(cube("TV cabinet LED wash", (x, body_y - body_h / 2 - 0.008, z - depth * 0.30), (width * 0.9, 0.012, 0.02), led_mat, collection, 0.004))
    for dx in (-.32, .32):
        parts.append(cube("TV cabinet wall bracket", (x + width * dx, body_y + 0.05, z + depth * 0.32), (.06, body_h * 0.8, .05), metal, collection, 0.006))
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_ac(asset, mat, collection):
    """Split AC: rounded wall-hung indoor unit with louver and dark display."""
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    metal = catalog_material("mat_metal_black")
    louver = accent_material("AC graphite louver", "#4A4743", 0.42, 0.35, "metal")
    if height > 1.0:
        # Floor-standing cabinet unit: slim tower with a full-height air outlet.
        parts = [
            cube("AC tower body", (x, height / 2 + 0.02, z), (width, height - 0.04, depth), mat, collection, 0.075),
            cube("AC tower louver", (x, height * .56, z - depth * .47), (width * .62, height * .68, 0.026), louver, collection, 0.012),
            cube("AC tower display", (x, height * .92, z - depth * .505), (width * .32, .06, .012), emissive_material(f"{asset['id']}_display", (0.55, .72, .8, 1), 0.9), collection, 0.006),
        ]
    else:
        center_y = 2.05
        parts = [
            cube("AC wall backplate", (x, center_y, z + depth * .34), (width * .82, height * .78, .03), metal, collection, 0.01),
            cube("AC indoor body", (x, center_y, z - depth * .06), (width, height, depth * .82), mat, collection, 0.07),
            cube("AC curved front cover", (x, center_y + height * .06, z - depth * .30), (width * .975, height * .78, depth * .46), mat, collection, 0.075),
            cube("AC outlet louver", (x, center_y - height * .32, z - depth * .36), (width * .84, height * .085, .06), louver, collection, 0.016),
            cube("AC display", (x + width * .20, center_y + .015, z - depth * .535), (.10, .028, .012), emissive_material(f"{asset['id']}_display", (0.55, .72, .8, 1), 0.9), collection, 0.006),
        ]
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_counter_sink(asset, root, collection, *, width_m, depth_m, height_m):
    """Top-mounted sink basin + gooseneck faucet on a counter asset."""
    x = asset["position"]["x_mm"] / 1000
    z = asset["position"]["y_mm"] / 1000
    steel = accent_material(f"{asset['id']}_brushed_steel", "#B9B4A9", 0.3, 0.9, "metal")
    basin = cube(
        "Sink basin",
        (x, height_m - 0.05, z - depth_m * 0.10),
        (width_m * 0.42, 0.10, depth_m * 0.55),
        steel, collection, 0.02,
    )
    faucet_base = cylinder(
        "Faucet column",
        (x + width_m * 0.26, height_m + 0.12, z + depth_m * 0.30),
        0.018, 0.24, steel, collection,
    )
    spout = cylinder(
        "Faucet spout",
        (x + width_m * 0.26 - 0.09, height_m + 0.24, z + depth_m * 0.30),
        0.014, 0.20, steel, collection,
        rotation=(0, math.radians(90), 0),
    )
    parts = [p for p in (basin, faucet_base, spout) if p is not None]
    parent_parts_at_origin(root, parts, x, z)


def add_vanity_bowl(asset, root, collection, *, width_m, depth_m, height_m):
    """Above-counter basin + faucet for a bathroom vanity."""
    x = asset["position"]["x_mm"] / 1000
    z = asset["position"]["y_mm"] / 1000
    porcelain = accent_material(f"{asset['id']}_porcelain", "#ECE8DF", 0.14, 0.0, None)
    chrome = accent_material(f"{asset['id']}_brushed_brass", ACCENT_BRASS, 0.3, 0.9, "metal")
    bowl = cylinder(
        "Wash basin",
        (x, height_m + 0.05, z),
        width_m * 0.26, 0.10, porcelain, collection,
    )
    faucet = cylinder(
        "Vanity faucet",
        (x, height_m + 0.18, z - depth_m * 0.32),
        0.015, 0.16, chrome, collection,
    )
    parent_parts_at_origin(root, [bowl, faucet], x, z)


def add_toilet(asset, mat, collection):
    """One-piece water closet: rounded skirted pedestal, bowl, tank, soft-close lid."""
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    white = accent_material(f"{asset['id']}_porcelain", "#ECE8DF", 0.14, 0.0, None)
    metal = accent_material("Satin brass", ACCENT_BRASS, 0.32, 0.85, "metal")
    parts = [
        cube("WC skirted pedestal", (x, .20, z - depth * .06), (width * .72, .40, depth * .62), white, collection, 0.10),
        cube("WC bowl rim", (x, .44, z - depth * .10), (width * .82, .10, depth * .70), white, collection, 0.085),
        cube("WC soft-close lid", (x, .505, z - depth * .10), (width * .80, .026, depth * .66), white, collection, 0.012),
        cube("WC tank", (x, height * .70, z + depth * .40), (width * .96, height * .56, .20), white, collection, 0.045),
        cube("WC tank lid", (x, height * .985, z + depth * .40), (width * .99, .03, .23), white, collection, 0.014),
        cylinder("WC flush button", (x, height + .008, z + depth * .40), .028, .012, metal, collection, vertices=28),
    ]
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_appliance(asset, mat, collection):
    """Agent-modeled parametric appliance (model_asset): washer, fridge, generic.

    The agent authored this piece when the catalog could not serve the
    request; the geometry stays deliberately box-composed and readable.
    """
    kind = str((asset.get("custom_params") or {}).get("agent_model") or "generic_appliance")
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    white = mat
    dark = accent_material(f"{asset['id']}_trim", "#2A2A2C", 0.35, 0.1, None)
    steel = accent_material(f"{asset['id']}_steel", "#B9BDBF", 0.28, 0.9, "metal")
    if kind == "refrigerator":
        parts = [
            cube("Fridge body", (x, height / 2, z), (width, height, depth), white, collection, 0.02),
            cube("Fridge door split", (x, height * 0.615, z - depth * 0.51), (width * 0.98, 0.012, 0.02), dark, collection, 0.0),
            cube("Fridge handle upper", (x + width * 0.32, height * 0.78, z - depth * 0.53), (0.03, height * 0.22, 0.03), steel, collection, 0.0),
            cube("Fridge handle lower", (x + width * 0.32, height * 0.42, z - depth * 0.53), (0.03, height * 0.28, 0.03), steel, collection, 0.0),
            cube("Fridge toe kick", (x, 0.03, z), (width * 0.94, 0.06, depth * 0.9), dark, collection, 0.0),
        ]
    else:
        door = min(width, height) * 0.62
        parts = [
            cube("Washer body", (x, height / 2, z), (width, height, depth), white, collection, 0.02),
            cube("Washer door recess", (x, height * 0.42, z - depth * 0.52), (door, door, 0.02), dark, collection, 0.0),
            cube("Washer door glass", (x, height * 0.42, z - depth * 0.55), (door * 0.66, door * 0.66, 0.014), steel, collection, 0.0),
            cube("Washer panel", (x, height - 0.09, z - depth * 0.5), (width * 0.92, 0.09, 0.03), dark, collection, 0.0),
            cylinder("Washer knob", (x + width * 0.3, height - 0.09, z - depth * 0.55), 0.028, 0.03, steel, collection, vertices=20),
            cube("Washer feet", (x, 0.02, z), (width * 0.9, 0.04, depth * 0.9), dark, collection, 0.0),
        ]
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_socket_plates(preview, collection):
    """Small wall plates / panels for outlets, data points and switchboards so
    the initial reference design shows the electrical layout in 3D."""
    plate = accent_material("Socket plate", "#E2DCD0", 0.38, 0.0, None)
    # Recessed consumer unit painted to match the warm wall, with a dark trim.
    panel_mat = accent_material("Distribution panel", "#CFC7B9", 0.46, 0.0, "paint")
    walls = [
        wall for wall in preview["construction"]["walls"] if wall.get("renderable", True)
    ]
    created = []
    for point in preview["mep"].get("points", []):
        kind = point.get("point_kind") or ""
        if kind not in {"socket", "data_socket", "data_outlet", "switch", "distribution_panel", "manifold"}:
            continue
        px, pz = point["position"]["x_mm"] / 1000, point["position"]["y_mm"] / 1000
        elevation = point.get("elevation_mm", 300) / 1000
        if not walls:
            continue
        nearest = min(
            walls,
            key=lambda wall: point_segment_distance(
                (px, pz),
                (wall["start"]["x_mm"] / 1000, wall["start"]["y_mm"] / 1000),
                (wall["end"]["x_mm"] / 1000, wall["end"]["y_mm"] / 1000),
            ),
        )
        dx = nearest["end"]["x_mm"] - nearest["start"]["x_mm"]
        dz = nearest["end"]["y_mm"] - nearest["start"]["y_mm"]
        angle = -math.atan2(dz, dx)
        if kind == "distribution_panel":
            obj = cube(
                point.get("label", "Panel"), (px, elevation, pz),
                (.30, .42, .09), panel_mat, collection, .012,
            )
        else:
            obj = cube(
                point.get("label", "Socket"), (px, elevation, pz),
                (.086, .086, .014), plate, collection, .006,
            )
        obj.rotation_euler[1] = angle
        # Bind the plate to its host wall so camera cutaway hides both.
        created.append((
            obj,
            (nearest["start"]["x_mm"] / 1000, nearest["start"]["y_mm"] / 1000),
            (nearest["end"]["x_mm"] / 1000, nearest["end"]["y_mm"] / 1000),
        ))
    return created


# Client hex colors are fabric/leather surfaces on soft furniture; give the
# custom material the matching weave/grain instead of a flat plastic look.
CATEGORY_HEX_TEXTURES = {
    "sofa": "leather",
    "chair": "leather",
    "bed": "fabric",
    "rug": "fabric",
}


# ---------------------------------------------------------------------------
# v0.4.0 — CC0 glTF hero models in the native Blender render
# ---------------------------------------------------------------------------
# Same Poly Haven scans the WebGL workbench loads (see workbench.js
# MODEL_LIBRARY).  Each binding: model_id, fit mode, target size in metres
# as (width, depth, height) in the workbench's Y-up plan coordinates, and the
# extra yaw (deg) that aligns the scan's front with the workbench convention
# (front = -Z).  Any failure falls back to the procedural model.
MODEL_GLTF_BINDINGS = {
    "lounge_chair": ("mid_century_lounge_chair", "stretch", (0.76, 0.82, 0.85), 180.0),
    "dining_chair_case": ("modern_arm_chair_01", "stretch", (0.49, 0.49, 0.87), 180.0),
    "coffee_table_stone": ("modern_coffee_table_01", "stretch", (1.20, 0.65, 0.38), 90.0),
    "tv_cabinet_1800": ("modern_wooden_cabinet", "width", (1.80, 0.38, 0.42), 180.0),
}


def models_directory():
    """Locate web/assets/models even when the worker was copied to temp."""
    override = os.environ.get("DESIGN_MODEL_DIR")
    if override:
        return Path(override)
    local = Path(__file__).resolve().parent / "web" / "assets" / "models"
    if local.is_dir():
        return local
    anchors = [Path.cwd(), *(Path(entry) for entry in sys.path if entry)]
    for anchor in anchors:
        try:
            resolved = anchor.resolve()
        except OSError:
            continue
        for root in (resolved, *resolved.parents):
            for candidate in (
                root / "src" / "residential_design" / "web" / "assets" / "models",
                root / "residential_design" / "web" / "assets" / "models",
            ):
                if candidate.is_dir():
                    return candidate
    return local


_REAL_PRODUCT_BINDINGS = None


def real_product_bindings():
    """Approved real-product bindings from the shared manifest (fail closed).

    Mirrors web/real-products-gate.js: only approved + render_gate.eligible
    entries that are not revoked/expired and whose web_url stays inside the
    real_products directory become bindings.  Any read/parse problem simply
    disables this optional path so the CC0/procedural render still works.
    """
    global _REAL_PRODUCT_BINDINGS
    if _REAL_PRODUCT_BINDINGS is not None:
        return _REAL_PRODUCT_BINDINGS
    bindings = {}
    try:
        models = models_directory()
        assets_dir = models.parent / "real_products"
        manifest_path = models.parents[2] / "data" / "real_product_library.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        today = datetime.now(UTC).strftime("%Y-%m-%d")
        prefix = "/assets/assets/real_products/"
        for asset_id, entry in (manifest.get("assets") or {}).items():
            if not isinstance(entry, dict):
                continue
            gate = entry.get("render_gate")
            if not (isinstance(gate, dict) and gate.get("eligible") is True):
                continue
            if entry.get("status") != "approved" or entry.get("review_status") != "approved":
                continue
            if entry.get("authorization_status") == "revoked" or entry.get("revocation") is not None:
                continue
            scope = entry.get("license_scope") if isinstance(entry.get("license_scope"), dict) else {}
            expires = scope.get("expires_at")
            if isinstance(expires, str) and expires and expires < today:
                continue
            web_url = entry.get("web_url")
            if not isinstance(web_url, str) or not web_url.startswith(prefix) or ".." in web_url:
                continue
            rel = web_url[len(prefix):]
            if not rel or rel.startswith("/") or "\\" in rel:
                continue
            model_path = assets_dir / rel
            if not model_path.is_file():
                continue
            dims = entry.get("dimensions_mm") if isinstance(entry.get("dimensions_mm"), dict) else {}
            width = float(dims.get("width") or 0.0) / 1000.0
            depth = float(dims.get("depth") or 0.0) / 1000.0
            height = float(dims.get("height") or 0.0) / 1000.0
            if not (width > 0 and depth > 0 and height > 0):
                continue
            hint = entry.get("workbench_hint") if isinstance(entry.get("workbench_hint"), dict) else {}
            yaw = float(hint.get("rotation_offset_deg") or 0.0)
            pivot = entry.get("pivot_check") if isinstance(entry.get("pivot_check"), dict) else {}
            y_offset = 0.0
            if pivot.get("grounded") is False:
                bbox = entry.get("bbox") if isinstance(entry.get("bbox"), dict) else {}
                min_mm = bbox.get("min_mm") if isinstance(bbox.get("min_mm"), list) else []
                if len(min_mm) >= 2:
                    y_offset = float(min_mm[1] or 0.0) / 1000.0
            base = {
                "model_id": str(entry.get("asset_id") or asset_id),
                "path": model_path,
                "mode": "stretch",
                "dims": (width, depth, height),
                "yaw_offset": yaw,
                "y_offset": y_offset,
            }
            for catalog_id in entry.get("bind_catalog_ids") or []:
                if isinstance(catalog_id, str) and catalog_id:
                    bindings[catalog_id] = base
            for category in entry.get("bind_categories") or []:
                if isinstance(category, str) and category:
                    bindings[f"category:{category}"] = base
    except Exception as exc:  # optional real assets must never break a render
        print(f"[blender_worker] 真实商品清单不可用，回退 CC0/程序化：{exc}", flush=True)
        bindings = {}
    _REAL_PRODUCT_BINDINGS = bindings
    return bindings


def _real_product_binding(asset):
    bindings = real_product_bindings()
    catalog_id = str(asset.get("catalog_id") or "")
    if catalog_id and catalog_id in bindings:
        return bindings[catalog_id]
    category = str(asset.get("category") or "")
    if category and f"category:{category}" in bindings:
        return bindings[f"category:{category}"]
    return None


# Runtime procedural approximations (llm-procedural) share the same catalog
# bindings as the WebGL workbench. They are optional local user assets: when
# absent, unreadable or incomplete the Blender worker keeps its bundled CC0 /
# procedural geometry fallback.
_PROCEDURAL_CATALOG_BINDINGS = {
    "sofa": ("sofa_3seat_modern",),
    "bed": ("bed_queen_soft",),
    "table": ("dining_table_6",),
    "cabinet": ("tv_cabinet_1800",),
}
_RUNTIME_ASSET_CONFIG = {}
_PROCEDURAL_BINDINGS = None


def runtime_procedural_bindings():
    """Load local llm-procedural GLB approximations as Blender bindings."""
    global _PROCEDURAL_BINDINGS
    if _PROCEDURAL_BINDINGS is not None:
        return _PROCEDURAL_BINDINGS
    bindings = {}
    try:
        user_asset_path = Path(str(_RUNTIME_ASSET_CONFIG.get("user_asset_path") or ""))
        model_root = Path(str(_RUNTIME_ASSET_CONFIG.get("procedural_model_root") or ""))
        if not user_asset_path.is_file() or not model_root.is_dir():
            _PROCEDURAL_BINDINGS = bindings
            return bindings
        model_root = model_root.resolve()
        payload = json.loads(user_asset_path.read_text(encoding="utf-8"))
        entries = payload.get("assets") if isinstance(payload, dict) else payload
        for asset in entries if isinstance(entries, list) else []:
            if not isinstance(asset, dict):
                continue
            spec = asset.get("spec")
            if not isinstance(spec, dict) or spec.get("kind") != "llm-procedural":
                continue
            model_name = Path(str(spec.get("model_file") or "")).name
            if not model_name or model_name in {".", ".."}:
                continue
            model_path = (model_root / model_name).resolve()
            if model_root not in model_path.parents or not model_path.is_file():
                continue
            try:
                width = float(asset.get("width_mm") or 0.0) / 1000.0
                depth = float(asset.get("depth_mm") or 0.0) / 1000.0
                height = float(asset.get("height_mm") or 0.0) / 1000.0
            except (TypeError, ValueError):
                continue
            if not (width > 0 and depth > 0 and height > 0):
                continue
            category = str(asset.get("category") or "")
            raw_bindings = spec.get("bind_catalog_ids")
            if isinstance(raw_bindings, list):
                catalog_ids = [str(item) for item in raw_bindings if isinstance(item, str) and item]
            else:
                catalog_ids = list(_PROCEDURAL_CATALOG_BINDINGS.get(category, ()))
            base = {
                "model_id": f"procedural:{asset.get('id') or ''}",
                "path": model_path,
                "mode": "contain",
                "dims": (width, depth, height),
                "yaw_offset": 0.0,
                "y_offset": 0.0,
            }
            for catalog_id in catalog_ids:
                bindings.setdefault(catalog_id, base)
    except Exception as exc:  # optional runtime assets must never break a render
        print(f"[blender_worker] Runtime procedural assets unavailable, keeping bundled fallback: {exc}", flush=True)
        bindings = {}
    _PROCEDURAL_BINDINGS = bindings
    return bindings


def _procedural_binding(asset):
    bindings = runtime_procedural_bindings()
    catalog_id = str(asset.get("catalog_id") or "")
    if catalog_id and catalog_id in bindings:
        return bindings[catalog_id]
    return None


def _gltf_world_bounds(objects):
    low = Vector((1e9, 1e9, 1e9))
    high = Vector((-1e9, -1e9, -1e9))
    found = False
    for obj in objects:
        if obj.type != "MESH":
            continue
        for corner in obj.bound_box:
            world = obj.matrix_world @ Vector(corner)
            for axis in range(3):
                low[axis] = min(low[axis], world[axis])
                high[axis] = max(high[axis], world[axis])
            found = True
    return (low, high) if found else (None, None)


def _remove_tree(root):
    for child in list(root.children):
        _remove_tree(child)
    bpy.data.objects.remove(root, do_unlink=True)


def _place_gltf(
    model_id, *, mode, dims, yaw_offset, location, rotation_y, label, collection,
    gltf_path=None, y_offset=0.0,
):
    """Import one bundled CC0 scan, fit it, and place it at ``location``.

    mode: "stretch" (dims=(w, d, h)), "width" (uniform, dims[0]), "height"
    (uniform, dims[2]) or "native" (metres as authored, scale 1.0).  Returns the
    root empty, or None when the model is missing / unusable.
    """
    gltf = Path(gltf_path) if gltf_path is not None else models_directory() / model_id / f"{model_id}_1k.gltf"
    if not gltf.is_file():
        return None
    try:
        before = {obj.name for obj in bpy.data.objects}
        bpy.ops.import_scene.gltf(filepath=str(gltf))
        imported = [obj for obj in bpy.data.objects if obj.name not in before]
        meshes = [obj for obj in imported if obj.type == "MESH"]
        if not meshes:
            return None
        original = {obj.name: obj.matrix_world.copy() for obj in imported}
        for obj in imported:
            obj.parent = None
            obj.matrix_world = original[obj.name]
        # glTF is Y-up (Blender converts to Z-up on import): rotate -90° about X
        # so the scan stands upright in the workbench's Y-up plan coordinates.
        upright = Matrix.Rotation(math.radians(-90.0), 4, "X")
        # Match workbench.js: apply the per-binding yaw BEFORE measuring the
        # bounding box, so a 90° table scan gets its long side along +X.
        align = Matrix.Rotation(math.radians(yaw_offset), 4, "Y")
        for obj in imported:
            obj.matrix_world = align @ upright @ obj.matrix_world
        low, high = _gltf_world_bounds(imported)
        if low is None:
            return None
        size = high - low
        if min(size.x, size.y, size.z) <= 1e-6:
            return None
        if mode == "native":
            sx = sy = sz = 1.0
        elif mode == "height":
            sx = sy = sz = dims[2] / size.y
        elif mode == "width":
            sx = sy = sz = dims[0] / size.x
        elif mode == "contain":
            target_w, target_d, target_h = dims
            scale_uniform = min(target_w / size.x, target_h / size.y, target_d / size.z)
            sx = sy = sz = scale_uniform
        else:
            target_w, target_d, target_h = dims
            sx = target_w / size.x
            sy = target_h / size.y
            sz = target_d / size.z
        centre_x = (low.x + high.x) / 2.0
        centre_z = (low.z + high.z) / 2.0
        scale = Matrix.Diagonal((sx, sy, sz, 1.0))
        translate = Matrix.Translation((-centre_x * sx, y_offset - low.y * sy, -centre_z * sz))
        local = translate @ scale
        for obj in imported:
            obj.matrix_world = local @ obj.matrix_world
        root = bpy.data.objects.new(label, None)
        collection.objects.link(root)
        root.location = tuple(location)
        root.rotation_euler[1] = rotation_y
        bpy.context.view_layer.update()
        root_world = root.matrix_world.copy()
        for obj in imported:
            for owner in list(obj.users_collection):
                owner.objects.unlink(obj)
            collection.objects.link(obj)
            obj.parent = root
            obj.matrix_parent_inverse = Matrix.Identity(4)
            obj.matrix_world = root_world @ obj.matrix_world
        for obj in meshes:
            obj.name = f"{label} · {obj.name}"
            obj["asset_source"] = "gltf"
            obj["model_id"] = model_id
        for image in bpy.data.images:
            if image.source == "FILE" and not image.packed_file:
                try:
                    image.pack()
                except Exception:
                    pass
        return root
    except Exception as exc:  # any import problem falls back to procedural geometry
        print(f"[blender_worker] glTF {model_id} 导入失败，回退程序化几何：{exc}", flush=True)
        return None


def try_add_gltf_asset(asset, collection):
    """Import a bundled CC0 scan, fit it to the catalog dimensions and place it."""
    catalog_id = str(asset.get("catalog_id") or "")
    real_binding = _real_product_binding(asset)
    if real_binding:
        x = asset["position"]["x_mm"] / 1000.0
        z = asset["position"]["y_mm"] / 1000.0
        return _place_gltf(
            real_binding["model_id"], mode=real_binding["mode"], dims=real_binding["dims"],
            yaw_offset=real_binding["yaw_offset"], location=(x, 0.0, z),
            rotation_y=math.radians(asset.get("rotation_deg", 0)),
            label=asset["label"], collection=collection,
            gltf_path=real_binding["path"], y_offset=real_binding["y_offset"],
        )
    procedural_binding = _procedural_binding(asset)
    if procedural_binding:
        x = asset["position"]["x_mm"] / 1000.0
        z = asset["position"]["y_mm"] / 1000.0
        return _place_gltf(
            procedural_binding["model_id"], mode=procedural_binding["mode"], dims=procedural_binding["dims"],
            yaw_offset=procedural_binding["yaw_offset"], location=(x, 0.0, z),
            rotation_y=math.radians(asset.get("rotation_deg", 0)),
            label=asset["label"], collection=collection,
            gltf_path=procedural_binding["path"], y_offset=procedural_binding["y_offset"],
        )
    binding = MODEL_GLTF_BINDINGS.get(catalog_id)
    if not binding:
        return None
    model_id, mode, dims, yaw_offset = binding
    x = asset["position"]["x_mm"] / 1000.0
    z = asset["position"]["y_mm"] / 1000.0
    return _place_gltf(
        model_id, mode=mode, dims=dims, yaw_offset=yaw_offset,
        location=(x, 0.0, z), rotation_y=math.radians(asset.get("rotation_deg", 0)),
        label=asset["label"], collection=collection,
    )


# Soft-furnishing vignette beside each sofa: the same oak side table + haworthia
# scans the WebGL workbench uses (side_table_01 native 550×450×550.66 mm,
# potted_plant_04 scaled to 340 mm), with the procedural pair as fallback.
VIGNETTE_GLTF_BINDINGS = {
    "side_table": ("side_table_01", "native", None),
    "potted_plant": ("potted_plant_04", "height", (0.34, 0.34, 0.34)),
}


def try_add_gltf_vignette(index, collection, *, tx, tz, table_angle, px, pz, base, plant_angle):
    label = f"{index}-sofa"
    table_model, table_mode, table_dims = VIGNETTE_GLTF_BINDINGS["side_table"]
    plant_model, plant_mode, plant_dims = VIGNETTE_GLTF_BINDINGS["potted_plant"]
    table_root = _place_gltf(
        table_model, mode=table_mode, dims=table_dims, yaw_offset=0.0,
        location=(tx, 0.0, tz), rotation_y=table_angle,
        label=f"Side table {label}", collection=collection,
    )
    if table_root is None:
        return None
    plant_root = _place_gltf(
        plant_model, mode=plant_mode, dims=plant_dims, yaw_offset=0.0,
        location=(px, base, pz), rotation_y=plant_angle,
        label=f"Planter {label}", collection=collection,
    )
    if plant_root is None:
        _remove_tree(table_root)
        return None
    return [table_root, plant_root]


def add_asset(asset, collection):
    catalog_id = str(asset.get("catalog_id") or "")
    if catalog_id in MODEL_GLTF_BINDINGS or _real_product_binding(asset) is not None or _procedural_binding(asset) is not None:
        gltf_root = try_add_gltf_asset(asset, collection)
        if gltf_root is not None:
            return gltf_root
    category = asset["category"]
    identifier = asset["material_id"]
    hex_texture = CATEGORY_HEX_TEXTURES.get(category) if identifier.startswith("#") else None
    mat = catalog_material(identifier, texture=hex_texture)
    if category == "toilet": return add_toilet(asset, mat, collection)
    if category == "appliance": return add_appliance(asset, mat, collection)
    if category == "sofa": return add_sofa(asset, mat, collection)
    if category == "bed": return add_bed(asset, mat, collection)
    if category == "table": return add_table(asset, mat, collection)
    if category == "chair": return add_chair(asset, mat, collection)
    if category == "table_lamp": return add_table_lamp(asset, mat, collection)
    if category == "tv": return add_tv(asset, mat, collection)
    if category == "tv_cabinet": return add_tv_cabinet(asset, mat, collection)
    if category == "ac": return add_ac(asset, mat, collection)
    root = add_cabinet(asset, mat, collection)
    catalog_id = asset.get("catalog_id") or ""
    if catalog_id.startswith("kitchen_base"):
        add_counter_sink(
            asset, root, collection,
            width_m=asset["width_mm"] / 1000, depth_m=asset["depth_mm"] / 1000,
            height_m=asset["height_mm"] / 1000,
        )
    elif catalog_id.startswith("bath_vanity"):
        add_vanity_bowl(
            asset, root, collection,
            width_m=asset["width_mm"] / 1000, depth_m=asset["depth_mm"] / 1000,
            height_m=asset["height_mm"] / 1000,
        )
    return root


def mm_or(value, default):
    """Preview JSON may carry explicit nulls where dict.get defaults won't fire."""
    return default if value is None else value


SIDE_TABLE_TOP_M = 0.5507


def add_rug(asset, collection):
    """Layered wool area rug: darker border with a lighter woven field."""
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth = asset["width_mm"] / 1000, asset["depth_mm"] / 1000
    angle = math.radians(asset.get("rotation_deg", 0))
    is_dining = "dining" in asset.get("catalog_id", "")
    if is_dining:
        rug_w, rug_d = max(1.7, width * 1.35), max(1.7, depth * 2.3)
        offset = (0.0, 0.0)
        field_hex, border_hex = "#9C9486", "#7F786B"
    else:
        rug_w, rug_d = max(1.9, width * 1.28), max(1.4, depth * 1.9)
        offset = (0.0, -depth * 0.62)
        field_hex, border_hex = "#B3A795", "#8E8272"
    dx, dz = rotate_plan(*offset, angle)
    rug_w, rug_d = (rug_w, rug_d) if abs(math.sin(angle)) < .7 else (rug_d, rug_w)
    field = accent_material(f"Rug wool field {'dining' if is_dining else 'living'}", field_hex, 0.96, 0.0, "fabric", sheen=0.35, sheen_roughness=0.7)
    border = accent_material(f"Rug wool border {'dining' if is_dining else 'living'}", border_hex, 0.96, 0.0, "fabric", sheen=0.3, sheen_roughness=0.7)
    cube(f"Area rug border {asset['label']}", (x + dx, 0.011, z + dz), (rug_w, 0.022, rug_d), border, collection, 0.01)
    return cube(f"Area rug field {asset['label']}", (x + dx, 0.025, z + dz), (rug_w - 0.14, 0.012, rug_d - 0.14), field, collection, 0.006)


def add_plant(name, x, z, scale, collection):
    """Potted olive tree: stone planter, tapered branching trunk and a canopy
    of individual lanceolate leaves (no stacked spheres)."""
    rng = random.Random(f"{name}-{round(x * 100)}-{round(z * 100)}")
    pot_mat = accent_material("Planter honed stone", "#9C9384", 0.62, 0.0, "stone", clearcoat=0.04)
    soil_mat = accent_material("Planter soil", "#3A2F26", 0.96, 0.0, None)
    bark = accent_material("Olive bark", "#5B4A3B", 0.82, 0.0, "wood")
    leaf_mats = (
        accent_material("Olive leaf deep", "#586850", 0.6, 0.0, None, sheen=0.15),
        accent_material("Olive leaf sage", "#74846A", 0.58, 0.0, None, sheen=0.15),
        accent_material("Olive leaf silver", "#94A088", 0.56, 0.0, None, sheen=0.2),
    )
    pot_h = 0.44 * scale
    parts = [
        tapered_between(f"{name} planter", (x, 0.0, z), (x, pot_h, z), 0.125 * scale, 0.17 * scale, pot_mat, collection, vertices=36),
        cylinder(f"{name} planter rim", (x, pot_h, z), 0.176 * scale, 0.028 * scale, pot_mat, collection, vertices=36),
        cylinder(f"{name} soil", (x, pot_h + 0.004, z), 0.156 * scale, 0.016 * scale, soil_mat, collection, vertices=32),
    ]
    # Gently S-curved trunk built from tapered segments.
    trunk_nodes = [
        Vector((x, pot_h, z)),
        Vector((x + 0.028 * scale, pot_h + 0.26 * scale, z - 0.015 * scale)),
        Vector((x - 0.022 * scale, pot_h + 0.52 * scale, z + 0.025 * scale)),
        Vector((x + 0.018 * scale, pot_h + 0.78 * scale, z - 0.01 * scale)),
    ]
    radii = (0.030, 0.025, 0.019, 0.012)
    for index in range(len(trunk_nodes) - 1):
        parts.append(tapered_between(
            f"{name} trunk {index+1}", trunk_nodes[index], trunk_nodes[index + 1],
            radii[index] * scale, radii[index + 1] * scale, bark, collection, vertices=16,
        ))
    canopy_origin = trunk_nodes[-1]
    # Branch scaffold: each branch fans out and upward from the upper trunk.
    branch_specs = [
        (-0.34, 0.30, 0.06, 0.36, 0.34),
        (0.30, 0.38, -0.08, 0.38, 0.36),
        (-0.10, 0.52, -0.24, 0.40, 0.30),
        (0.16, 0.56, 0.22, 0.42, 0.30),
        (-0.30, 0.62, -0.05, 0.34, 0.24),
        (0.34, 0.68, 0.08, 0.36, 0.22),
        (0.02, 0.74, -0.02, 0.32, 0.20),
        (-0.18, 0.44, 0.22, 0.34, 0.26),
    ]
    for branch_index, (dx, dy, dz, reach, lift) in enumerate(branch_specs):
        start = Vector((
            canopy_origin.x + rng.uniform(-0.03, 0.03) * scale,
            canopy_origin.y - rng.uniform(0.02, 0.34) * scale,
            canopy_origin.z + rng.uniform(-0.03, 0.03) * scale,
        ))
        middle = Vector((
            start.x + dx * reach * 0.55 * scale,
            start.y + (dy * 0.62 + 0.10) * lift * 1.25 * scale,
            start.z + dz * reach * 0.55 * scale,
        ))
        end = Vector((
            start.x + dx * reach * scale,
            start.y + dy * lift * 1.55 * scale,
            start.z + dz * reach * scale,
        ))
        parts.append(tapered_between(f"{name} branch {branch_index+1}a", start, middle, 0.013 * scale, 0.008 * scale, bark, collection, vertices=10))
        parts.append(tapered_between(f"{name} branch {branch_index+1}b", middle, end, 0.008 * scale, 0.003 * scale, bark, collection, vertices=10))
        # Leaves cluster toward the outer two thirds of every branch.
        for leaf_index in range(15):
            t = rng.uniform(0.30, 1.04)
            if t <= 0.55:
                anchor = start.lerp(middle, t / 0.55)
            else:
                anchor = middle.lerp(end, (t - 0.55) / 0.45)
            jitter = Vector((rng.uniform(-0.05, 0.05), rng.uniform(-0.04, 0.05), rng.uniform(-0.05, 0.05))) * scale
            location = anchor + jitter
            yaw = math.atan2(dx, dz) + rng.uniform(-1.5, 1.5)
            pitch = rng.uniform(-0.35, 0.85)
            roll = rng.uniform(-0.75, 0.75)
            length = rng.uniform(0.10, 0.155) * scale
            width = rng.uniform(0.032, 0.048) * scale
            parts.append(leaf_mesh(
                f"{name} leaf {branch_index+1}-{leaf_index+1}", location,
                (pitch, roll, yaw), length, width, leaf_mats[(branch_index + leaf_index) % 3], collection,
            ))
    return parts


def add_side_table_vignette(asset, index, collection):
    """Oak side table + haworthia pot beside a sofa.

    Mirrors workbench.js addSideTableVignette (same offset, footprint, top
    height and rosette layout) so the Blender render no longer drops a
    floor-standing olive tree that grazed the sofa arm and nearby walls.
    """
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth = asset["width_mm"] / 1000, asset["depth_mm"] / 1000
    angle = math.radians(asset.get("rotation_deg", 0))
    label = f"{index}-{asset.get('id', 'sofa')}"
    dx, dz = rotate_plan(width / 2 + 0.42, depth / 2 - 0.02, angle)
    tx, tz = x + dx, z + dz
    table_angle = angle - math.radians(8)
    pdx, pdz = rotate_plan(0.035, -0.03, angle)
    px, pz = tx + pdx, tz + pdz
    base = SIDE_TABLE_TOP_M
    # Prefer the bundled CC0 scans (same as the WebGL workbench); fall back to
    # the procedural oak table + haworthia below when either import fails.
    gltf_parts = try_add_gltf_vignette(
        index, collection, tx=tx, tz=tz, table_angle=table_angle,
        px=px, pz=pz, base=base, plant_angle=angle,
    )
    if gltf_parts is not None:
        return gltf_parts
    oak = catalog_material("mat_oak")
    parts = []
    top = cube(f"Side table top {label}", (tx, SIDE_TABLE_TOP_M - 0.017, tz), (0.55, 0.45, 0.034), oak, collection, 0.012)
    top.rotation_euler[1] = table_angle
    parts.append(top)
    shelf = cube(f"Side table shelf {label}", (tx, 0.205, tz), (0.50, 0.40, 0.026), oak, collection, 0.008)
    shelf.rotation_euler[1] = table_angle
    parts.append(shelf)
    for sx in (-1, 1):
        for sz in (-1, 1):
            lx, lz = rotate_plan(sx * 0.238, sz * 0.188, table_angle)
            parts.append(cube(f"Side table leg {label} {sx} {sz}", (tx + lx, 0.26, tz + lz), (0.042, 0.042, 0.52), oak, collection, 0.008))
    # Haworthia rosette in a stoneware pot on the table top (procedural fallback).
    stoneware = accent_material("Side table planter stoneware", "#9C9384", 0.62, 0.0, "stone", clearcoat=0.04)
    soil = accent_material("Planter soil", "#3A2F26", 0.96, 0.0, None)
    leaf_mats = (
        accent_material("Haworthia leaf deep", "#586850", 0.6, 0.0, None, sheen=0.15),
        accent_material("Haworthia leaf sage", "#74846A", 0.58, 0.0, None, sheen=0.15),
        accent_material("Haworthia leaf silver", "#94A088", 0.56, 0.0, None, sheen=0.2),
    )
    parts.append(tapered_between(f"Side table planter {label}", (px, base, pz), (px, base + 0.112, pz), 0.066, 0.086, stoneware, collection, vertices=28))
    parts.append(cylinder(f"Side table planter rim {label}", (px, base + 0.106, pz), 0.089, 0.012, stoneware, collection, vertices=28))
    parts.append(cylinder(f"Side table soil {label}", (px, base + 0.112, pz), 0.078, 0.010, soil, collection, vertices=24))
    rng = random.Random(f"side-table-haworthia-{label}")
    for leaf_index in range(22):
        ring = 0 if leaf_index < 11 else 1
        azimuth = (leaf_index % 11) / 11 * math.tau + ring * 0.28 + rng.uniform(0.0, 0.2)
        if ring == 0:
            tilt = 1.02 + rng.uniform(0.0, 0.16)  # upright inner rosette
            reach, length, lift = 0.028, 0.095 + rng.uniform(0.0, 0.03), 0.018
        else:
            tilt = 0.55 + rng.uniform(0.0, 0.18)  # spreading outer leaves
            reach, length, lift = 0.048, 0.12 + rng.uniform(0.0, 0.035), 0.004
        leaf_width = 0.026 + rng.uniform(0.0, 0.008)
        anchor = Vector((
            px + math.sin(azimuth) * reach,
            base + 0.112 + lift,
            pz + math.cos(azimuth) * reach,
        ))
        direction = Vector((
            math.sin(azimuth) * math.cos(tilt),
            math.sin(tilt),
            math.cos(azimuth) * math.cos(tilt),
        ))
        center = anchor + direction * (length * 0.42)
        leaf = leaf_mesh(
            f"Side table haworthia {label} {leaf_index + 1}", tuple(center),
            (0.0, 0.0, 0.0), length, leaf_width, leaf_mats[leaf_index % 3], collection,
        )
        # Worker world: X = plan x, Y = height, Z = plan depth. Point the leaf's
        # local +Y (tip) along the rosette direction.
        leaf.rotation_mode = "QUATERNION"
        leaf.rotation_quaternion = direction.to_track_quat("Y", "Z")
        parts.append(leaf)
    return parts


def add_decorations(preview, collection):
    """Deterministic soft decor derived from placed assets: rugs and vignettes."""
    assets = preview["render"].get("assets", [])
    created = []
    vignette_budget = 3
    for asset in assets:
        if asset.get("provenance") == "catalog_placeholder" and asset.get("confidence", 0) < .55:
            continue
        category = asset.get("category")
        if category not in {"sofa", "table"}:
            continue
        catalog_id = str(asset.get("catalog_id", ""))
        is_sofa = category == "sofa"
        is_coffee = "coffee" in catalog_id
        is_dining = "dining" in catalog_id and not is_coffee
        # Rugs only under sofas and dining tables. A coffee table already sits on
        # the sofa's rug, so a second living rug would overlap it almost exactly.
        if is_sofa or is_dining:
            created.append(add_rug(asset, collection))
        if vignette_budget > 0 and is_sofa:
            created.extend(add_side_table_vignette(asset, vignette_budget, collection))
            vignette_budget -= 1
    return created


def point_in_polygon(px, pz, polygon):
    inside = False
    count = len(polygon)
    for index in range(count):
        ax, az = polygon[index]
        bx, bz = polygon[(index + 1) % count]
        if (az > pz) != (bz > pz) and px < (bx - ax) * (pz - az) / (bz - az + 1e-12) + ax:
            inside = not inside
    return inside


# Curtain assembly constants (mirrored by scripts/audit_clipping.py and workbench.js).
CURTAIN_ROD_RADIUS = 0.014
CURTAIN_ROD_EXTRA = 0.22
CURTAIN_FINIAL_RADIUS = 0.026
CURTAIN_PANEL_FRACTION = 0.27
CURTAIN_PANEL_SHIFT = 0.02
CURTAIN_PANEL_AMPLITUDE = 0.052
CURTAIN_SHEER_FRACTION = 0.92
CURTAIN_SHEER_OFFSET = 0.035
CURTAIN_SHEER_AMPLITUDE = 0.018
CURTAIN_ROD_ABOVE_TOP = 0.085
CURTAIN_SIDE_CLEARANCE = 0.02
CURTAIN_INSIDE_EXTRA = 0.072
CURTAIN_DEFAULT_WALL_MM = 240.0


def curtain_inside_distance(preview, opening):
    """Normal offset from the wall centreline: half wall thickness + 72 mm.

    52 mm of that is the pleat amplitude and the rest is rod/finial air gap, so
    a 240 mm wall puts the rod 192 mm inside and a 120 mm partition 132 mm.
    """
    walls = preview.get("construction", {}).get("walls", [])
    host = next((wall for wall in walls if wall.get("id") == opening.get("host_wall_id")), None) or {}
    wall_mm = float(host.get("width_mm") or host.get("thickness_mm") or CURTAIN_DEFAULT_WALL_MM)
    return wall_mm / 2000.0 + CURTAIN_INSIDE_EXTRA


def curtain_side_limits(preview, opening):
    """Free lateral run (metres) from the window centre to the nearest adjacent
    opening or wall corner on each side, along the window's local +X axis."""
    construction = preview.get("construction", {})
    walls = construction.get("walls", [])
    openings = construction.get("openings", [])
    host = next((wall for wall in walls if wall.get("id") == opening.get("host_wall_id")), None)
    px, py = opening["position"]["x_mm"], opening["position"]["y_mm"]
    angle = math.radians(opening.get("rotation_deg", 0))
    tx, tz = rotate_plan(1.0, 0.0, angle)

    def project(wx, wz):
        return (wx - px) * tx + (wz - py) * tz

    left = right = float("inf")
    if host is not None:
        a = project(host["start"]["x_mm"], host["start"]["y_mm"])
        b = project(host["end"]["x_mm"], host["end"]["y_mm"])
        low, high = min(a, b), max(a, b)
        if low < 0:
            left = min(left, -low)
        if high > 0:
            right = min(right, high)
    half_own = float(opening["width_mm"]) / 2.0
    for other in openings:
        if other.get("id") == opening.get("id"):
            continue
        if host is None or other.get("host_wall_id") != host.get("id"):
            continue
        ox, oy = other["position"]["x_mm"], other["position"]["y_mm"]
        other_angle = math.radians(other.get("rotation_deg", 0))
        otx, otz = rotate_plan(1.0, 0.0, other_angle)
        half_other = float(other.get("width_mm") or 0.0) / 2.0
        e1 = project(ox + otx * half_other, oy + otz * half_other)
        e2 = project(ox - otx * half_other, oy - otz * half_other)
        o_low, o_high = min(e1, e2), max(e1, e2)
        if o_high <= -half_own:
            left = min(left, -o_high)
        elif o_low >= half_own:
            right = min(right, o_low)
    return left / 1000.0, right / 1000.0


def curtain_layout(preview, opening):
    """Curtain assembly in window-local metres, clipped to the free lateral run.

    Each side gets a 20 mm gap to its obstruction; the rod shortens, the finial
    shrinks if needed, and the pleated stack slides inward along the rod while
    keeping its fullness instead of intruding into a door/window or wall corner.
    """
    width = min(3.2, float(opening["width_mm"]) / 1000.0)
    half = width / 2.0
    left_limit, right_limit = curtain_side_limits(preview, opening)
    sides = {}
    for sign, limit in ((-1, left_limit), (1, right_limit)):
        cap = float("inf") if math.isinf(limit) else max(0.0, limit - CURTAIN_SIDE_CLEARANCE)
        panel_half_desired = width * CURTAIN_PANEL_FRACTION / 2.0
        panel_center_desired = half + CURTAIN_PANEL_SHIFT
        if math.isinf(cap):
            finial_radius = CURTAIN_FINIAL_RADIUS
            rod_half = half + CURTAIN_ROD_EXTRA
            panel_half = panel_half_desired
            panel_center = panel_center_desired
        else:
            finial_radius = min(CURTAIN_FINIAL_RADIUS, max(0.0, cap - half))
            rod_half = min(half + CURTAIN_ROD_EXTRA, max(0.0, cap - finial_radius))
            panel_half = min(panel_half_desired, max(0.0, cap))
            panel_center = min(panel_center_desired, max(0.0, cap - panel_half))
        sides[sign] = {
            "cap": cap, "finial_radius": finial_radius, "rod_half": rod_half,
            "panel_half": panel_half, "panel_center": panel_center,
        }
    symmetric_cap = min(sides[-1]["cap"], sides[1]["cap"])
    sheer_width = width * CURTAIN_SHEER_FRACTION
    if math.isfinite(symmetric_cap):
        sheer_width = min(sheer_width, 2.0 * symmetric_cap)
    return {"width": width, "half": half, "sides": sides, "sheer_width": sheer_width}


def room_inside_normal(preview, opening, distance=None):
    """Unit plan normal pointing from an opening on a wall into the room.

    Preview openings carry a wall tangent rotation but not an inward sign, so
    probe both sides against the room polygons; fall back to the rotation
    frame when the room list is unavailable. ``distance`` defaults to the host
    wall half-thickness plus the curtain pleat/air allowance.
    """
    x, z = opening["position"]["x_mm"] / 1000, opening["position"]["y_mm"] / 1000
    angle = math.radians(opening.get("rotation_deg", 0))
    offset = curtain_inside_distance(preview, opening) if distance is None else distance
    # Openings carry local X along the wall and local Z across it, so the room
    # normal is the rotated local Z axis (±1.0, 0.0 probed the wall tangent and
    # hung curtains on the wall centreline).
    candidates = [rotate_plan(0.0, 1.0, angle), rotate_plan(0.0, -1.0, angle)]
    rooms = preview.get("construction", {}).get("rooms", [])
    for nx, nz in candidates:
        probe_x, probe_z = x + nx * 0.35, z + nz * 0.35
        for room in rooms:
            polygon = [(point["x_mm"] / 1000, point["y_mm"] / 1000) for point in room.get("boundary", [])]
            if len(polygon) >= 3 and point_in_polygon(probe_x, probe_z, polygon):
                return nx * offset, nz * offset
    return candidates[0][0] * offset, candidates[0][1] * offset


def add_curtains(preview, collection):
    """Floor-length pleated linen drapes flanking every eligible window, hung
    from a dark bronze rod with finials and brackets.

    The assembly follows the same layout as workbench.js addCurtains: normal
    offset from the host wall thickness, sheer pushed further into the room
    whichever local Z sign is inward, and rod/finials/panels clipped laterally
    to the nearest adjacent opening or wall corner.
    """
    rod = accent_material("Curtain rod bronze", "#2B2927", 0.34, 0.85, "metal")
    linen = accent_material("Curtain linen", "#D6CBB8", 0.92, 0.0, "fabric", sheen=0.4, sheen_roughness=0.65)
    sheer = accent_material("Curtain sheer", "#E8E1D5", 0.94, 0.0, "fabric", sheen=0.3, sheen_roughness=0.7)
    created = []
    for opening in preview["construction"].get("openings", []):
        if opening["kind"] == "door" or not opening.get("eligible_for_blender", True):
            continue
        x, z = opening["position"]["x_mm"] / 1000, opening["position"]["y_mm"] / 1000
        angle = math.radians(opening.get("rotation_deg", 0))
        layout = curtain_layout(preview, opening)
        width = layout["width"]
        left_side, right_side = layout["sides"][-1], layout["sides"][1]
        top = mm_or(opening.get("sill_height_mm"), 900) / 1000 + mm_or(opening.get("height_mm"), 1420) / 1000
        # Parts are authored origin-shifted in the opening's unrotated frame;
        # parent_parts_at_origin removes (x, z) and the root applies the wall rotation.
        world_dx, world_dz = room_inside_normal(preview, opening)
        local_dx, local_dz = rotate_plan(world_dx, world_dz, -angle)
        inward = -1.0 if local_dz < 0 else 1.0
        bx, bz = x + local_dx, z + local_dz
        root = bpy.data.objects.new(f"Curtains {opening['id']}", None)
        collection.objects.link(root)
        rod_y = top + CURTAIN_ROD_ABOVE_TOP
        rod_length = max(0.02, left_side["rod_half"] + right_side["rod_half"])
        rod_center_x = (right_side["rod_half"] - left_side["rod_half"]) / 2.0
        parts = [
            cylinder(f"Curtain rod {opening['id']}", (bx + rod_center_x, rod_y, bz), CURTAIN_ROD_RADIUS, rod_length, rod, collection, rotation=(0, math.radians(90), 0), vertices=24),
        ]
        for sign, side in ((-1, left_side), (1, right_side)):
            tag = "L" if sign < 0 else "R"
            if side["finial_radius"] > 0.0005:
                parts.append(sphere(f"Curtain finial {tag} {opening['id']}", (bx + sign * side["rod_half"], rod_y, bz), side["finial_radius"], rod, collection))
            bracket_x = sign * min(width / 2 + 0.12, side["rod_half"])
            parts.append(cylinder(f"Curtain rod bracket {tag} {opening['id']}", (bx + bracket_x, rod_y + 0.01, bz), .012, .08, rod, collection, rotation=(0, 0, 0), vertices=16))
        panel_top = rod_y - 0.015
        panel_bottom = 0.025
        for sign, side in ((-1, left_side), (1, right_side)):
            panel_width = side["panel_half"] * 2.0
            if panel_width <= 0.001:
                continue
            panel_center = bx + sign * side["panel_center"]
            # Pleated cloth: a vertical ribbon with a sinusoidal cross-section.
            columns, folds, amplitude = 30, 6, CURTAIN_PANEL_AMPLITUDE
            vertices, faces = [], []
            for column in range(columns + 1):
                u = column / columns
                px = panel_center - panel_width / 2 + panel_width * u
                wave = math.sin(u * math.pi * 2 * folds + (0.6 if sign > 0 else 0.0))
                pz = bz + amplitude * wave * (0.72 + 0.28 * (1 - u))
                vertices.append((px, panel_bottom, pz))
                vertices.append((px, panel_top, pz))
            for column in range(columns):
                a = column * 2
                faces.append((a, a + 2, a + 3, a + 1))
            mesh = bpy.data.meshes.new(f"Curtain panel {opening['id']} {sign}")
            mesh.from_pydata(vertices, [], faces)
            mesh.update()
            panel = bpy.data.objects.new(f"Curtain panel {opening['id']} {sign}", mesh)
            collection.objects.link(panel)
            panel.data.materials.append(linen)
            shade_smooth(panel)
            parts.append(panel)
        # Slim sheer further into the room than the drapes, drawn with fewer folds.
        sheer_vertices, sheer_faces = [], []
        sheer_columns = 24
        sheer_width = max(0.02, layout["sheer_width"])
        for column in range(sheer_columns + 1):
            u = column / sheer_columns
            px = bx - sheer_width / 2.0 + sheer_width * u
            pz = bz + inward * CURTAIN_SHEER_OFFSET + CURTAIN_SHEER_AMPLITUDE * math.sin(u * math.pi * 2 * 9)
            sheer_vertices.append((px, panel_bottom + 0.02, pz))
            sheer_vertices.append((px, panel_top - 0.02, pz))
        for column in range(sheer_columns):
            a = column * 2
            sheer_faces.append((a, a + 2, a + 3, a + 1))
        sheer_mesh = bpy.data.meshes.new(f"Curtain sheer {opening['id']}")
        sheer_mesh.from_pydata(sheer_vertices, [], sheer_faces)
        sheer_mesh.update()
        sheer_panel = bpy.data.objects.new(f"Curtain sheer {opening['id']}", sheer_mesh)
        collection.objects.link(sheer_panel)
        sheer_panel.data.materials.append(sheer)
        shade_smooth(sheer_panel)
        parts.append(sheer_panel)
        parent_parts_at_origin(root, parts, x, z)
        root.rotation_euler[1] = angle
        created.append(root)
    return created


def add_baseboards(preview, collection):
    """Slim shadow-gap skirting on both faces of every renderable wall,
    honouring the optional trim_start_mm / trim_end_mm render contract."""
    material = accent_material("Skirting warm greige", "#D8D0C1", 0.46, 0.0, "paint")
    created = []
    for wall in preview["construction"]["walls"]:
        if not wall.get("renderable", True):
            continue
        sx, sz = wall["start"]["x_mm"] / 1000, wall["start"]["y_mm"] / 1000
        ex, ez = wall["end"]["x_mm"] / 1000, wall["end"]["y_mm"] / 1000
        raw_dx, raw_dz = ex - sx, ez - sz
        raw_length = math.hypot(raw_dx, raw_dz)
        if raw_length < .3:
            continue
        raw_ux, raw_uz = raw_dx / raw_length, raw_dz / raw_length
        trim_start = float(wall.get("trim_start_mm") or 0) / 1000
        trim_end = float(wall.get("trim_end_mm") or 0) / 1000
        sx, sz = sx + raw_ux * trim_start, sz + raw_uz * trim_start
        ex, ez = ex - raw_ux * trim_end, ez - raw_uz * trim_end
        dx, dz = ex - sx, ez - sz
        length = math.hypot(dx, dz)
        if length < .3:
            continue
        ux, uz = dx / length, dz / length
        angle = -math.atan2(dz, dx)
        thickness_mm = wall.get("thickness_mm") or wall["width_mm"]
        half_thickness = thickness_mm / 2000 + .008
        for sign in (-1, 1):
            strip = cube(
                f"Skirting {wall['id']} {sign}",
                (sx + ux * length / 2 - uz * half_thickness * sign, .042, sz + uz * length / 2 + ux * half_thickness * sign),
                (length, .084, .014),
                material, collection, .003,
            )
            strip.rotation_euler[1] = angle
            created.append(strip)
    return created


def add_wall_with_openings(wall, preview, height, material, collection):
    sx, sz = wall["start"]["x_mm"] / 1000, wall["start"]["y_mm"] / 1000
    ex, ez = wall["end"]["x_mm"] / 1000, wall["end"]["y_mm"] / 1000
    # Optional render contract (geom-lead): trim_start_mm / trim_end_mm shrink
    # or extend each end along the centreline so corner boxes meet cleanly.
    raw_dx, raw_dz = ex - sx, ez - sz
    raw_length = math.hypot(raw_dx, raw_dz)
    if raw_length > 1e-6:
        raw_ux, raw_uz = raw_dx / raw_length, raw_dz / raw_length
        trim_start = float(wall.get("trim_start_mm") or 0) / 1000
        trim_end = float(wall.get("trim_end_mm") or 0) / 1000
        sx, sz = sx + raw_ux * trim_start, sz + raw_uz * trim_start
        ex, ez = ex - raw_ux * trim_end, ez - raw_uz * trim_end
    dx, dz = ex - sx, ez - sz
    length = math.hypot(dx, dz)
    if length < .12:
        return []
    ux, uz = dx / length, dz / length
    angle = -math.atan2(dz, dx)
    thickness = (wall.get("thickness_mm") or wall["width_mm"]) / 1000
    records = []

    def part(name, start_m, end_m, bottom_m, top_m):
        if end_m - start_m < .03 or top_m - bottom_m < .03:
            return
        center = (start_m + end_m) / 2
        obj = cube(
            name,
            (sx + ux * center, (bottom_m + top_m) / 2, sz + uz * center),
            (end_m - start_m, top_m - bottom_m, thickness),
            material,
            collection,
            .006,
        )
        obj.rotation_euler[1] = angle
        obj["host_wall_id"] = wall["id"]
        records.append((obj, (sx, sz), (ex, ez)))

    hosted = []
    source_is_cad = preview["construction"].get("source") == "cad_import"
    for opening in preview["construction"].get("openings", []):
        if source_is_cad or not opening.get("eligible_for_blender", True):
            continue
        if opening.get("host_wall_id") != wall["id"]:
            continue
        px = opening["position"]["x_mm"] / 1000 - sx
        pz = opening["position"]["y_mm"] / 1000 - sz
        hosted.append((max(0.0, min(length, px * ux + pz * uz)), opening))
    hosted.sort(key=lambda item: item[0])
    cursor = 0.0
    for index, (center, opening) in enumerate(hosted, start=1):
        half = min(opening["width_mm"] / 2000, length / 2)
        start_m, end_m = max(cursor, center - half), min(length, center + half)
        part(f"{wall['id']} segment {index}", cursor, start_m, 0, height)
        if opening["kind"] == "door":
            part(f"{wall['id']} door head", start_m, end_m, min(height, mm_or(opening.get("height_mm"), 2100) / 1000), height)
        else:
            sill = mm_or(opening.get("sill_height_mm"), 900) / 1000
            opening_top = min(height, sill + min(1.42, mm_or(opening.get("height_mm"), 1420) / 1000))
            part(f"{wall['id']} window sill wall", start_m, end_m, 0, sill)
            part(f"{wall['id']} window head", start_m, end_m, opening_top, height)
        cursor = max(cursor, end_m)
    part(f"{wall['id']} final segment", cursor, length, 0, height)
    return records


def add_staircase(stair, collection):
    cx, cz = stair["center"]["x_mm"] / 1000, stair["center"]["y_mm"] / 1000
    width, length = stair["width_mm"] / 1000, stair["length_mm"] / 1000
    total_height = stair["floor_height_mm"] / 1000
    steps = stair["steps_per_flight"]
    landing_depth = max(1.0, min(length * .28, width * .62))
    run_length = length - landing_depth
    tread = run_length / steps
    run_start = -length / 2
    run_end = run_start + run_length
    flight_width = width * .43
    rise = total_height / (steps * 2)
    concrete = principled_material("Stair stone", (0.42, 0.40, 0.36, 1), .34, 0.0, "stone")
    metal = catalog_material("mat_metal_black")
    root = bpy.data.objects.new(stair["id"], None); collection.objects.link(root)

    def world(local_x, local_z):
        angle = math.radians(stair.get("orientation_deg", 0))
        return (cx + local_x * math.cos(angle) - local_z * math.sin(angle), cz + local_x * math.sin(angle) + local_z * math.cos(angle))

    stair_angle = math.radians(stair.get("orientation_deg", 0))
    half_height = total_height * .5
    slab_length = math.hypot(run_length, half_height)
    slope_angle = math.atan2(half_height, run_length)
    slab_z = (run_start + run_end) / 2
    for name, local_x, center_y, pitch in (
        ("Flight A support slab", -width * .25, half_height * .5 - .08, -slope_angle),
        ("Flight B support slab", width * .25, half_height * 1.5 - .08, slope_angle),
    ):
        slab_x, slab_world_z = world(local_x, slab_z)
        slab = cube(
            name,
            (slab_x, center_y, slab_world_z),
            (flight_width * .92, .16, slab_length),
            concrete,
            collection,
            .012,
        )
        slab.rotation_euler[0] = pitch
        slab.rotation_euler[1] = stair_angle
        slab.parent = root

    tread_thickness = max(.09, min(.14, rise * .72))
    for index in range(steps):
        x, z = world(-width * .25, run_start + tread * (index + .5))
        top_y = rise * (index + 1)
        step = cube(f"Flight A {index+1}", (x, top_y - tread_thickness / 2, z), (flight_width, tread_thickness, tread * 1.08), concrete, collection, .012)
        step.rotation_euler[1] = stair_angle; step.parent = root
    landing_x, landing_z = world(0, run_end + landing_depth / 2)
    landing_thickness = max(.14, rise)
    landing = cube("Half landing", (landing_x, total_height * .5 - landing_thickness / 2, landing_z), (width, landing_thickness, landing_depth), concrete, collection, .012)
    landing.rotation_euler[1] = math.radians(stair.get("orientation_deg", 0)); landing.parent = root
    for index in range(steps):
        x, z = world(width * .25, run_end - tread * (index + .5))
        top_y = half_height + rise * (index + 1)
        step = cube(f"Flight B {index+1}", (x, top_y - tread_thickness / 2, z), (flight_width, tread_thickness, tread * 1.08), concrete, collection, .012)
        step.rotation_euler[1] = stair_angle; step.parent = root

    def railing(name, local_x, start_z, end_z, start_y, end_y):
        start_x, start_world_z = world(local_x, start_z)
        end_x, end_world_z = world(local_x, end_z)
        rail = cylinder_between(name, (start_x, start_y + 1.0, start_world_z), (end_x, end_y + 1.0, end_world_z), .022, metal, collection)
        if rail:
            rail.parent = root
        for post_index in range(5):
            fraction = post_index / 4
            post_z = start_z + (end_z - start_z) * fraction
            step_y = start_y + (end_y - start_y) * fraction
            post_x, post_world_z = world(local_x, post_z)
            post = cylinder_between(
                f"{name} post {post_index + 1}",
                (post_x, step_y + .04, post_world_z),
                (post_x, step_y + 1.0, post_world_z),
                .016,
                metal,
                collection,
            )
            if post:
                post.parent = root

    railing("Flight A outer rail", -width * .48, run_start, run_end, 0, total_height * .5)
    railing("Flight B outer rail", width * .48, run_end, run_start, total_height * .5, total_height)
    platform_y = total_height * .5
    rail_z = run_end + landing_depth * .88
    left_x, left_z = world(-width * .48, rail_z)
    right_x, right_z = world(width * .48, rail_z)
    platform_rail = cylinder_between(
        "Landing guard rail",
        (left_x, platform_y + 1.0, left_z),
        (right_x, platform_y + 1.0, right_z),
        .022,
        metal,
        collection,
    )
    if platform_rail:
        platform_rail.parent = root
    for local_x in (-width * .48, 0, width * .48):
        post_x, post_z = world(local_x, rail_z)
        post = cylinder_between(
            "Landing guard post",
            (post_x, platform_y + .04, post_z),
            (post_x, platform_y + 1.0, post_z),
            .016,
            metal,
            collection,
        )
        if post:
            post.parent = root
    return root


def add_opening_frames(preview, collection):
    wood = catalog_material("mat_walnut")
    entry_mat = principled_material("Entry security door", (0.11, .045, .025, 1), .34, .24, "wood")
    metal = catalog_material("mat_metal_black")
    glass = catalog_material("mat_glass")
    records = []
    selected_openings = sorted(
        (
            opening
            for opening in preview["construction"]["openings"]
            if opening.get("eligible_for_blender", True)
        ),
        key=lambda opening: (not opening.get("is_entry", False), opening["id"]),
    )[:96]
    for opening in selected_openings:
        x, z = opening["position"]["x_mm"] / 1000, opening["position"]["y_mm"] / 1000
        width = min(3.2, opening["width_mm"] / 1000)
        rotation = math.radians(opening.get("rotation_deg", 0))
        if opening["kind"] == "door":
            door_mat = entry_mat if opening.get("is_entry") else wood
            frame_height = mm_or(opening.get("height_mm"), 2200) / 1000
            frame_depth = .18 if opening.get("is_entry") else .12
            root = bpy.data.objects.new(opening["id"], None); collection.objects.link(root)
            root["is_entry"] = bool(opening.get("is_entry"))
            root["host_wall_id"] = opening.get("host_wall_id") or ""
            root["validation_status"] = opening.get("validation_status", "pass")
            source_position = opening.get("source_position") or opening["position"]
            root["source_x_mm"] = source_position["x_mm"]
            root["source_y_mm"] = source_position["y_mm"]
            parts = [
                cube("Entry jamb L" if opening.get("is_entry") else "Door jamb L", (x - width / 2, frame_height / 2, z), (.07, frame_height, frame_depth), door_mat, collection, .008),
                cube("Entry jamb R" if opening.get("is_entry") else "Door jamb R", (x + width / 2, frame_height / 2, z), (.07, frame_height, frame_depth), door_mat, collection, .008),
                cube("Entry door head" if opening.get("is_entry") else "Door head", (x, frame_height, z), (width + .14, .07, frame_depth), door_mat, collection, .008),
            ]
            parent_parts_at_origin(root, parts, x, z)
            if width > 3.0 and not opening.get("is_entry"):
                glazing = catalog_material("mat_glass")
                sliding_parts = []
                panel_width = (width - .16) / 4
                for panel_index in range(4):
                    panel_x = x - width / 2 + .08 + panel_width * (panel_index + .5)
                    sliding_parts.append(
                        cube(
                            f"Sliding glass panel {panel_index + 1}",
                            (panel_x, (frame_height - .14) / 2, z),
                            (panel_width - .035, frame_height - .14, .032),
                            glazing,
                            collection,
                            .006,
                        )
                    )
                parent_parts_at_origin(root, sliding_parts, x, z)
            else:
                leaf_count = 2 if width > 1.4 and not opening.get("is_entry") else 1
                leaf_width = max(.45, (width - .10) / leaf_count)
                hinge_specs = [(-width / 2 + .055, 1, -18)]
                if leaf_count == 2:
                    hinge_specs.append((width / 2 - .055, -1, 18))
                for leaf_index, (hinge_x, direction, open_angle) in enumerate(hinge_specs, start=1):
                    hinge = bpy.data.objects.new(f"Door hinge {leaf_index}", None)
                    collection.objects.link(hinge)
                    hinge.parent = root
                    hinge.location = (hinge_x, 0, 0)
                    leaf = cube(
                        "Entry security door leaf" if opening.get("is_entry") else f"Door leaf {leaf_index}",
                        (x, (frame_height - .10) / 2, z),
                        (leaf_width, frame_height - .10, .055 if opening.get("is_entry") else .045),
                        door_mat,
                        collection,
                        .012,
                    )
                    leaf.parent = hinge
                    leaf.location = (direction * leaf_width / 2, (frame_height - .10) / 2, 0)
                    hinge.rotation_euler[1] = math.radians(open_angle if leaf_count == 2 else -28)
            if opening.get("is_entry"):
                lock = cube("Smart entry lock", (x + width * .27, 1.05, z - .055), (.045, .28, .075), metal, collection, .008)
                threshold = cube("Entry threshold", (x, .018, z), (width + .08, .036, .20), metal, collection, .006)
                parent_parts_at_origin(root, [lock, threshold], x, z)
            root.rotation_euler[1] = rotation
            records.append((root, (x, z)))
        else:
            sill_height = mm_or(opening.get("sill_height_mm"), 900) / 1000
            window_height = mm_or(opening.get("height_mm"), 1420) / 1000
            frame_depth = .10
            center_y = sill_height + window_height / 2
            root = bpy.data.objects.new(opening["id"], None); collection.objects.link(root)
            root["host_wall_id"] = opening.get("host_wall_id") or ""
            root["validation_status"] = opening.get("validation_status", "pass")
            source_position = opening.get("source_position") or opening["position"]
            root["source_x_mm"] = source_position["x_mm"]
            root["source_y_mm"] = source_position["y_mm"]
            frame = [
                cube("Window pane", (x, center_y, z), (width - .10, window_height - .10, .028), glass, collection, .004),
                cube("Window frame L", (x - width / 2, center_y, z), (.055, window_height, frame_depth), wood, collection, .006),
                cube("Window frame R", (x + width / 2, center_y, z), (.055, window_height, frame_depth), wood, collection, .006),
                cube("Window frame top", (x, sill_height + window_height, z), (width + .055, .055, frame_depth), wood, collection, .006),
                cube("Window sill", (x, sill_height, z), (width + .10, .06, frame_depth + .08), wood, collection, .006),
                cube("Window mullion", (x, center_y, z), (.045, window_height - .06, frame_depth), wood, collection, .004),
            ]
            parent_parts_at_origin(root, frame, x, z)
            root.rotation_euler[1] = rotation
            records.append((root, (x, z)))
    return records


def add_mep(preview, collection):
    materials = {system: principled_material(f"MEP {system}", color, .36, .12) for system, color in SYSTEM_COLORS.items()}
    for route in preview["mep"]["routes"]:
        for index in range(len(route["points"]) - 1):
            first, second = route["points"][index], route["points"][index + 1]
            start = (first["x_mm"] / 1000, .10 + index * .006, first["y_mm"] / 1000)
            end = (second["x_mm"] / 1000, .10 + index * .006, second["y_mm"] / 1000)
            cylinder_between(f"{route['label']} {index+1}", start, end, max(.012, (route.get("diameter_mm") or 20) / 2000), materials[route["system"]], collection)


def point_camera(camera, target):
    forward = Vector(target) - camera.location
    if forward.length <= 1e-9:
        # Camera exactly on target would zero the basis vectors; keep the
        # previous orientation instead of crashing the whole render.
        return
    forward = forward.normalized()
    right = forward.cross(Vector((0, 1, 0)))
    if right.length <= 1e-9:
        right = Vector((1, 0, 0))
    right = right.normalized()
    up = right.cross(forward).normalized()
    camera.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def point_segment_distance(point, start, end):
    px, pz = point
    sx, sz = start
    ex, ez = end
    dx, dz = ex - sx, ez - sz
    length_squared = dx * dx + dz * dz
    if length_squared <= 1e-9:
        return math.hypot(px - sx, pz - sz)
    fraction = max(0.0, min(1.0, ((px - sx) * dx + (pz - sz) * dz) / length_squared))
    return math.hypot(px - (sx + fraction * dx), pz - (sz + fraction * dz))


def segments_intersect(first_start, first_end, second_start, second_end):
    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def on_segment(a, b, point):
        return (
            min(a[0], b[0]) - 1e-6 <= point[0] <= max(a[0], b[0]) + 1e-6
            and min(a[1], b[1]) - 1e-6 <= point[1] <= max(a[1], b[1]) + 1e-6
        )

    a, b, c, d = first_start, first_end, second_start, second_end
    o1, o2, o3, o4 = cross(a, b, c), cross(a, b, d), cross(c, d, a), cross(c, d, b)
    if (o1 > 0 > o2 or o1 < 0 < o2) and (o3 > 0 > o4 or o3 < 0 < o4):
        return True
    return (
        (abs(o1) <= 1e-6 and on_segment(a, b, c))
        or (abs(o2) <= 1e-6 and on_segment(a, b, d))
        or (abs(o3) <= 1e-6 and on_segment(c, d, a))
        or (abs(o4) <= 1e-6 and on_segment(c, d, b))
    )


def set_camera_wall_cutaway(wall_records, camera_point, target_point, enabled):
    def segment_clearance(start, end):
        return min(
            point_segment_distance(start, camera_point, target_point),
            point_segment_distance(end, camera_point, target_point),
            point_segment_distance(camera_point, start, end),
            point_segment_distance(target_point, start, end),
        )

    for obj, start, end in wall_records:
        blocks_view = (
            point_segment_distance(camera_point, start, end) < 2.0
            or segment_clearance(start, end) < 1.2
            or segments_intersect(camera_point, target_point, start, end)
        )
        obj.hide_render = enabled and blocks_view


def set_camera_opening_cutaway(opening_records, camera_point, target_point, enabled):
    for root, point in opening_records:
        blocks_view = (
            math.hypot(point[0] - camera_point[0], point[1] - camera_point[1]) < 2.4
            or point_segment_distance(point, camera_point, target_point) < 1.35
        )
        hidden = enabled and blocks_view
        root.hide_render = hidden
        for child in root.children_recursive:
            child.hide_render = hidden


def set_object_tree_hidden(root, hidden):
    root.hide_render = hidden
    for child in root.children_recursive:
        child.hide_render = hidden


def configure_presentation_shell(shell, camera_point, target_point, enabled):
    for wall in shell:
        wall.hide_render = not enabled
    if not enabled:
        return
    dx, dz = target_point[0] - camera_point[0], target_point[1] - camera_point[1]
    length = max(.001, math.hypot(dx, dz))
    forward = (dx / length, dz / length)
    right = (-forward[1], forward[0])
    back, left, right_wall = shell
    back.location = (
        target_point[0] + forward[0] * 1.6,
        1.4,
        target_point[1] + forward[1] * 1.6,
    )
    back.rotation_euler[1] = -math.atan2(right[1], right[0])
    for wall, sign in ((left, -1), (right_wall, 1)):
        wall.location = (
            target_point[0] + right[0] * 3.0 * sign - forward[0] * .4,
            1.4,
            target_point[1] + right[1] * 3.0 * sign - forward[1] * .4,
        )
        wall.rotation_euler[1] = -math.atan2(forward[1], forward[0])


def configure_cycles(scene, final_quality):
    """v0.4.0 opt-in path-traced still: Cycles on GPU when a backend exists."""
    scene.render.engine = "CYCLES"
    cycles = scene.cycles
    try:
        preferences = bpy.context.preferences.addons["cycles"].preferences
        for backend in ("OPTIX", "CUDA"):
            try:
                preferences.compute_device_type = backend
                preferences.get_devices()
                devices = [device for device in preferences.devices if device.type == backend]
                if devices:
                    for device in preferences.devices:
                        device.use = device.type == backend
                    cycles.device = "GPU"
                    break
            except Exception:
                continue
    except Exception:
        pass
    for attribute, value in (
        ("samples", 128 if final_quality else 64),
        ("use_adaptive_sampling", True),
        ("adaptive_threshold", 0.02),
        ("use_denoising", True),
        ("max_bounces", 6),
        ("diffuse_bounces", 4),
        ("glossy_bounces", 3),
        ("transmission_bounces", 4),
        ("transparent_max_bounces", 8),
        ("caustics_reflective", False),
        ("caustics_refractive", False),
    ):
        try:
            setattr(cycles, attribute, value)
        except Exception:
            pass
    try:
        cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass


def configure_scene(scene, width, depth, options):
    final_quality = options.get("quality") == "final"
    engine = str(options.get("engine") or os.environ.get("DESIGN_BLENDER_ENGINE") or "eevee").lower()
    if engine == "cycles":
        configure_cycles(scene, final_quality)
    else:
        try:
            scene.render.engine = "BLENDER_EEVEE_NEXT"
        except TypeError:
            scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 1600 if final_quality else 1120
    scene.render.resolution_y = 1024 if final_quality else 720
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    # Legacy EEVEE attributes (use_gtao/use_ssr/use_raytraced_shadows/...):
    # EEVEE Next removed or renamed them, so on 4.2+/5.x these are silently
    # skipped. Kept only so older engines still start; the supported controls
    # are configured explicitly right below.
    for attribute, value in (
        ("taa_render_samples", 96 if final_quality else 48),
        ("use_raytracing", True),
        ("use_shadows", True),
        ("use_raytraced_shadows", True),
        ("use_gtao", True),
        ("use_ssr", True),
        ("use_ssr_refraction", True),
        ("taa_samples", 32),
    ):
        try:
            setattr(scene.eevee, attribute, value)
        except AttributeError:
            pass
    # EEVEE Next: ray-traced screen-space lighting with its own denoiser, plus
    # Fast GI (horizon-scan AO / indirect approximation) and softer shadow rays.
    # Every attribute is probed defensively: RNA names and enum values can
    # differ between 5.x point releases, and an unsupported one must never
    # abort the render.
    eevee = scene.eevee
    ray_tracing = getattr(eevee, "ray_tracing_options", None)
    if ray_tracing is not None:
        for attribute, value in (
            ("resolution_scale", "1" if final_quality else "2"),
            ("screen_trace_quality", 0.5 if final_quality else 0.25),
            ("screen_trace_thickness", 0.2),
            ("trace_max_roughness", 0.5),
            ("use_denoise", True),
            ("denoise_spatial", True),
            ("denoise_temporal", True),
            ("denoise_bilateral", True),
        ):
            try:
                setattr(ray_tracing, attribute, value)
            except (AttributeError, TypeError, ValueError):
                pass
    for attribute, value in (
        ("use_fast_gi", True),
        ("fast_gi_method", "GLOBAL_ILLUMINATION"),
        ("fast_gi_distance", 2.5),
        ("fast_gi_ray_count", 2),
        ("fast_gi_step_count", 8),
        ("fast_gi_quality", 0.5),
        ("shadow_ray_count", 2 if final_quality else 1),
        ("shadow_step_count", 8 if final_quality else 6),
    ):
        try:
            setattr(eevee, attribute, value)
        except (AttributeError, TypeError, ValueError):
            pass
    scene.world = bpy.data.worlds.new("Residential daylight")
    scene.world.use_nodes = True
    background = scene.world.node_tree.nodes.get("Background")
    weather = options.get("weather", "sunny")
    # Warm-neutral ambient so interiors never pick up a blue-grey cast.
    weather_worlds = {
        "sunny": ((0.58, 0.50, 0.41, 1), .40),
        "cloudy": ((0.50, 0.47, 0.43, 1), .34),
        "rainy": ((0.20, 0.21, 0.23, 1), .22),
        # Night keeps a cool moonlit dome: through the windows it draws faint
        # cool outlines on the walls, against the warm practicals.  The colour
        # carries the moonlit-sky luminance (strength multiplies it, so a near
        # black dome would stay near black — the old 0.08 read as pure black).
        "night": ((0.55, 0.65, 0.85, 1), .10),
    }
    world_color, world_strength = weather_worlds.get(weather, weather_worlds["sunny"])
    if not options.get("daylight", True):
        world_strength = min(world_strength, .10)
    background.inputs["Color"].default_value = world_color
    background.inputs["Strength"].default_value = world_strength
    if weather == "sunny" and options.get("daylight", True):
        # Physical Nishita sky gives window views and ambient light real
        # colour gradients instead of a flat backdrop. Kept at a restrained
        # strength: the old 0.55 + exposure 0.35 combination washed the walls.
        # The caller may aim the sun explicitly (geographic location → solar
        # angles); otherwise the scene default (30° / 150°) applies.
        elevation_deg = float(options.get("sun_elevation_deg") or 30.0)
        azimuth_deg = float(options.get("sun_azimuth_deg") or 150.0)
        try:
            sky = scene.world.node_tree.nodes.new("ShaderNodeTexSky")
            sky.sky_type = "NISHITA"
            sky.sun_elevation = math.radians(elevation_deg)
            sky.sun_rotation = math.radians(azimuth_deg)
            sky.altitude = 40
            sky.air_density = 1.25
            sky.dust_density = 2.4
            scene.world.node_tree.links.new(sky.outputs["Color"], background.inputs["Color"])
            background.inputs["Strength"].default_value = 0.38
        except Exception:
            pass
        # A real key light with a direction: without it the dome dominates and
        # everything reads flat.  Same elevation/azimuth as the sky's sun so
        # the shadows agree with the bright side of the windows; slightly warm
        # (~5000 K) against the cool sky dome for a warm/cool contrast.
        try:
            key_data = bpy.data.lights.new("Daylight key", type="SUN")
            key_data.energy = 3.2  # W/m²: a hazy-sky key, not full noon
            key_data.angle = math.radians(1.8)  # slightly soft penumbra
            key_data.color = (1.0, 0.955, 0.895)
            key = bpy.data.objects.new("Daylight key", key_data)
            scene.collection.objects.link(key)
            key.rotation_euler = (math.radians(90.0 - elevation_deg), 0.0, math.radians(azimuth_deg))
        except Exception:
            pass
    scene.render.film_transparent = False
    try:
        scene.view_settings.view_transform = "AgX"
    except Exception:
        pass
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    try:
        scene.view_settings.exposure = -0.15
    except Exception:
        pass
    _configure_compositor(scene, final_quality=options.get("quality") == "final")


def _configure_compositor(scene, *, final_quality: bool) -> None:
    """Subtle lens character on the stills.

    Bloom picks up only the highlights past 1.0 (light lenses, glossy sun
    pools) at a mix level that keeps the AgX base dominant, plus a gentle
    edge falloff matching the live viewport's vignette.
    """
    try:
        scene.render.use_compositing = True
        scene.use_nodes = True
        tree = scene.node_tree
        tree.nodes.clear()
        render_layers = tree.nodes.new("CompositorNodeRLayers")
        glare = tree.nodes.new("CompositorNodeGlare")
        glare.glare_type = "BLOOM"
        try:
            glare.quality = "HIGH" if final_quality else "MEDIUM"
        except Exception:
            pass
        glare.threshold = 1.0
        glare.mix = -0.55  # mostly the original render; the bloom only breathes
        glare.size = 8 if final_quality else 6
        # Edge falloff: image × (1 − 0.22 · (1 − ellipse mask)).
        ellipse = tree.nodes.new("CompositorNodeEllipseMask")
        ellipse.width = 1.42
        ellipse.height = 1.18
        darken = tree.nodes.new("CompositorNodeMixRGB")
        darken.blend_type = "MULTIPLY"
        darken.inputs["Fac"].default_value = 1.0
        darken.inputs["Color2"].default_value = (0.78, 0.78, 0.78, 1.0)
        invert = tree.nodes.new("CompositorNodeMath")
        invert.operation = "SUBTRACT"
        invert.inputs[0].default_value = 1.0
        scale = tree.nodes.new("CompositorNodeMath")
        scale.operation = "MULTIPLY"
        scale.inputs[1].default_value = 0.22
        vignette = tree.nodes.new("CompositorNodeMixRGB")
        vignette.blend_type = "MIX"
        vignette.inputs["Color2"].default_value = (0.0, 0.0, 0.0, 1.0)
        composite = tree.nodes.new("CompositorNodeComposite")
        links = tree.links
        links.new(render_layers.outputs["Image"], glare.inputs["Image"])
        links.new(glare.outputs["Image"], darken.inputs["Color1"])
        links.new(glare.outputs["Image"], vignette.inputs["Color1"])
        links.new(render_layers.outputs["Image"], vignette.inputs["Color2"])
        links.new(ellipse.outputs["Mask"], invert.inputs[1])
        links.new(invert.outputs["Value"], scale.inputs[0])
        links.new(scale.outputs["Value"], vignette.inputs["Fac"])
        links.new(vignette.outputs["Image"], composite.inputs["Image"])
    except Exception:
        pass


def _set_material_emission(prefix, color, strength):
    """Drive the Principled emission of every material starting with ``prefix``."""
    for material in bpy.data.materials:
        if not material.name.startswith(prefix) or not material.use_nodes:
            continue
        for node in material.node_tree.nodes:
            if node.type != "BSDF_PRINCIPLED":
                continue
            for key in ("Emission Color", "Emission"):
                socket = node.inputs.get(key)
                if socket is not None:
                    try:
                        socket.default_value = (*color, 1.0)
                    except Exception:
                        pass
            socket = node.inputs.get("Emission Strength")
            if socket is not None:
                try:
                    socket.default_value = strength
                except Exception:
                    pass


def add_ceiling_system(preview, collection, options):
    ceiling = accent_material("Ceiling mineral paint", "#EFEAE0", 0.84, 0.0, "wall")
    lit = emissive_material("Fixture lens on", (1.0, .82, .62, 1), 2.6)
    unlit = accent_material("Fixture lens off", "#3A3835", 0.4, 0.25, "metal")
    trim = accent_material("Downlight bronze trim", "#2B2927", 0.34, 0.8, "metal")
    panels = []
    for zone in preview["render"].get("ceiling_zones", []):
        x = zone["center"]["x_mm"] / 1000
        z = zone["center"]["y_mm"] / 1000
        elevation = zone["elevation_mm"] / 1000
        drop = zone.get("drop_mm", 120) / 1000
        panel = cube(
            zone["label"],
            (x, elevation - drop / 2, z),
            (zone["width_mm"] / 1000, drop, zone["depth_mm"] / 1000),
            ceiling,
            collection,
            .018,
        )
        panel.rotation_euler[1] = math.radians(zone.get("rotation_deg", 0))
        panels.append(panel)
    fixtures = []
    for fixture in preview["render"].get("light_fixtures", []):
        x = fixture["position"]["x_mm"] / 1000
        z = fixture["position"]["y_mm"] / 1000
        y = fixture["elevation_mm"] / 1000
        enabled = (
            options.get("ceiling_lights", True)
            if fixture.get("group", "ceiling") == "ceiling"
            else options.get("accent_lights", True)
        )
        if fixture.get("kind") == "pendant":
            # Same CC0 pendant the workbench hangs from the ceiling underside
            # (fit height 820 mm, anchor top).  Its globe material carries the
            # warm emissive; the procedural lens below stays as the fallback.
            lamp = _place_gltf(
                "modern_ceiling_lamp_01", mode="height", dims=(0.4316, 0.4316, 0.82), yaw_offset=0.0,
                location=(x, y + 0.045 - 0.82, z), rotation_y=0.0,
                label=fixture["label"], collection=collection,
            )
            if lamp is not None:
                _set_material_emission("modern_ceiling_globe", (1.0, 0.70, 0.42), 2.4 if enabled else 0.0)
                fixtures.append(lamp)
                continue
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=32,
            radius=.085 if fixture.get("kind") == "pendant" else .052,
            depth=.028,
            location=(x, y, z),
            rotation=(math.pi / 2, 0, 0),
        )
        lens = bpy.context.object
        lens.name = fixture["label"]
        lens.data.materials.append(lit if enabled else unlit)
        link_to_collection(lens, collection)
        rim_size = .20 if fixture.get("kind") == "pendant" else .135
        rim = cube(f"{fixture['label']} trim", (x, y + .016, z), (rim_size, .022, rim_size), trim, collection, rim_size * .45)
        fixtures.extend((lens, rim))
    return panels, fixtures


def add_lighting(preview, width, depth, height, options):
    size = max(width, depth)
    weather = options.get("weather", "sunny")
    daylight_on = options.get("daylight", True)
    bpy.ops.object.light_add(type="SUN", location=(width * .4, height * 2.2, depth * .3))
    sun = bpy.context.object
    sun.name = f"{weather.title()} daylight"
    sun_energies = {"sunny": 2.9, "cloudy": 0.9, "rainy": .3, "night": 0.0}
    sun.data.energy = sun_energies.get(weather, 2.9) if daylight_on else 0.0
    sun.data.color = (1.0, .93, .84)
    sun.data.angle = math.radians(4.5 if weather == "sunny" else 22)
    sun.rotation_euler = (math.radians(27), math.radians(-21), math.radians(-31))
    # Soft warm bounce INSIDE the room (the old fill sat above the ceiling).
    bpy.ops.object.light_add(type="POINT", location=(width * .38, height * .70, depth * .30))
    fill = bpy.context.object
    fill.name = "Warm interior bounce"
    # Sunny gets a real sun key above, so the fake GI drops; other weathers
    # keep the warm bounce as their main soft source.  At night a small warm
    # bounce stands in for floor/ceiling interreflection — without it any wall
    # outside a fixture's reach goes pure black.
    fill.data.energy = (170 if weather == "sunny" else 190) if daylight_on else 110
    fill.data.color = (1.0, .91, .80)
    fill.data.shadow_soft_size = min(1.6, size * .16)
    for fixture in preview["render"].get("light_fixtures", []):
        group = fixture.get("group", "ceiling")
        enabled = options.get("ceiling_lights", True) if group == "ceiling" else options.get("accent_lights", True)
        bpy.ops.object.light_add(
            type="AREA",
            location=(
                fixture["position"]["x_mm"] / 1000,
                fixture["elevation_mm"] / 1000 - .12,
                fixture["position"]["y_mm"] / 1000,
            ),
        )
        light = bpy.context.object
        light.name = fixture["label"]
        # Disk-shaped area lights throw the elongated highlights a real
        # downlight leaves on a lacquered table; point lights only make round
        # blobs.  Watts are scaled up because an area light spreads them over
        # the disc.
        light.data.shape = "DISK"
        light.data.size = .22 if group == "accent" else .34
        light.data.energy = fixture.get("power_w", 9) * (9 if enabled else 0) * 4.0
        light.data.color = (1.0, .74, .52) if group == "accent" else (1.0, .86, .70)


def main(input_path, blend_path, image_path):
    global _PROCEDURAL_BINDINGS, _RUNTIME_ASSET_CONFIG
    preview = json.loads(Path(input_path).read_text(encoding="utf-8"))
    options = preview.get("render_options", {})
    _RUNTIME_ASSET_CONFIG = preview.get("runtime_assets") if isinstance(preview.get("runtime_assets"), dict) else {}
    _PROCEDURAL_BINDINGS = None
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    width = preview["width_mm"] / 1000
    depth = preview["height_mm"] / 1000
    height = preview["render"]["wall_height_mm"] / 1000
    configure_scene(scene, width, depth, options)

    root = bpy.data.collections.new("Scene IR"); scene.collection.children.link(root)
    architecture = bpy.data.collections.new("Architecture"); root.children.link(architecture)
    floor_collection = bpy.data.collections.new("Floor Slab and Finish"); root.children.link(floor_collection)
    openings = bpy.data.collections.new("Doors and Windows"); root.children.link(openings)
    furniture = bpy.data.collections.new("Catalog Furniture"); root.children.link(furniture)
    presentation = bpy.data.collections.new("Material Presentation Room"); root.children.link(presentation)
    stairs = bpy.data.collections.new("Staircases"); root.children.link(stairs)
    ceiling = bpy.data.collections.new("Ceilings and Lighting"); root.children.link(ceiling)
    mep = bpy.data.collections.new("MEP Coordination"); root.children.link(mep); mep.hide_render = True

    slab_objects = []
    slabs = preview["render"].get("floor_slabs") or [{"id": "floor_slab_main", "label": "Structural floor slab", "width_mm": preview["width_mm"], "depth_mm": preview["height_mm"], "thickness_mm": 140, "finish_thickness_mm": 18, "finish_material_id": "mat_oak"}]
    for slab in slabs:
        slab_thickness = slab.get("thickness_mm", 140) / 1000
        finish_thickness = slab.get("finish_thickness_mm", 18) / 1000
        slab_width, slab_depth = slab["width_mm"] / 1000, slab["depth_mm"] / 1000
        structural = cube(slab.get("label", "Structural floor slab"), (slab_width / 2, -slab_thickness / 2, slab_depth / 2), (slab_width, slab_thickness, slab_depth), principled_material("Structural concrete", (.34, .35, .34, 1), .92, 0, "stone"), floor_collection, .008)
        finish_id = slab.get("finish_material_id", "mat_oak")
        finish_tone = finish_id if finish_id.startswith("#") else None
        finish = cube("Oak floor finish", (slab_width / 2, finish_thickness / 2, slab_depth / 2), (slab_width, finish_thickness, slab_depth), floor_slab_finish_material(finish_id, tone_hex=finish_tone), floor_collection, .004)
        slab_objects.extend((structural, finish))
    for zone in preview["render"].get("floor_zones", []):
        zone_height = max(.006, zone.get("elevation_mm", 22) / 1000)
        zone_object = cube(
            zone["label"],
            (
                zone["center"]["x_mm"] / 1000,
                zone_height / 2 + .018,
                zone["center"]["y_mm"] / 1000,
            ),
            (zone["width_mm"] / 1000, zone_height, zone["depth_mm"] / 1000),
            floor_zone_material(zone["material_id"]),
            floor_collection,
            .004,
        )
        zone_object.rotation_euler[1] = math.radians(zone.get("rotation_deg", 0))
        slab_objects.append(zone_object)
    show_floor_slab = options.get("show_floor_slab", True)
    for slab_object in slab_objects:
        slab_object.hide_render = not show_floor_slab
    transparent_walls = options.get("transparent_walls", False)
    wall_hex = preview["render"].get("wall_color_hex")
    if wall_hex and isinstance(wall_hex, str) and len(wall_hex) == 7 and wall_hex.startswith("#"):
        wall_rgb = srgb_hex_to_linear(wall_hex)
    else:
        wall_rgb = srgb_hex_to_linear("#DED6C8")
    wall_mat = principled_material("Client wall paint", wall_rgb, .78, texture="wall", alpha=.18 if transparent_walls else 1.0)
    wall_exterior_mat = principled_material("Exterior mineral paint", (*tuple(channel * 0.90 for channel in wall_rgb[:3]), 1), .80, texture="wall", alpha=.18 if transparent_walls else 1.0)
    presentation_wall = accent_material("Presentation warm wall", "#D7CEC0", .72, 0.0, "wall")
    presentation_shell = [
        cube("Presentation back wall", (0, 1.4, 0), (6.0, 2.8, .12), presentation_wall, presentation, .015),
        cube("Presentation left wall", (0, 1.4, 0), (4.8, 2.8, .12), presentation_wall, presentation, .015),
        cube("Presentation right wall", (0, 1.4, 0), (4.8, 2.8, .12), presentation_wall, presentation, .015),
    ]
    configure_presentation_shell(presentation_shell, (0, 0), (1, 1), False)
    wall_records = []
    for wall in preview["construction"]["walls"]:
        if not wall.get("renderable", True):
            continue
        exterior = bool(wall.get("is_exterior")) or wall.get("kind") == "exterior"
        wall_records.extend(add_wall_with_openings(wall, preview, height, wall_exterior_mat if exterior else wall_mat, architecture))

    opening_records = add_opening_frames(preview, openings)
    add_baseboards(preview, architecture)
    asset_records = [
        add_asset(asset, furniture)
        for asset in preview["render"].get("assets", [])
    ]
    add_decorations(preview, furniture)
    add_curtains(preview, openings)
    for stair in preview["render"].get("staircases", []): add_staircase(stair, stairs)
    add_mep(preview, mep)
    wall_records.extend(add_socket_plates(preview, architecture))
    ceiling_panels, fixture_meshes = add_ceiling_system(preview, ceiling, options)
    # Full ceiling shell for interior eye-level views: the decorative zones
    # alone left open gaps to the world above the camera.
    ceiling_shell = cube(
        "Ceiling shell", (width / 2, height + 0.012, depth / 2),
        (width + 0.8, 0.024, depth + 0.8),
        accent_material("Ceiling mineral paint", "#EFEAE0", 0.84, 0.0, "wall"), ceiling, 0.0,
    )
    ceiling_panels.append(ceiling_shell)
    add_lighting(preview, width, depth, height, options)
    bpy.ops.object.light_add(type="AREA", location=(width / 2, 2.6, depth / 2))
    presentation_light = bpy.context.object
    presentation_light.name = "Presentation key light"
    presentation_light.data.shape = "DISK"
    presentation_light.data.size = 3.6
    presentation_light.data.color = (1.0, .90, .78)

    views = preview["render"].get("camera_views", [])
    if not views:
        views = [{"id": "camera_default", "label": "默认视角", "position": {"x_mm": 500, "y_mm": 1600, "z_mm": 500}, "target": {"x_mm": width * 500, "y_mm": 900, "z_mm": depth * 500}, "lens_mm": 28}]
    camera = None
    rendered_paths = []
    for index, view in enumerate(views):
        if camera is None:
            bpy.ops.object.camera_add(); camera = bpy.context.object; camera.name = "Human eye camera"; scene.camera = camera
        camera.location = (view["position"]["x_mm"] / 1000, view["position"]["y_mm"] / 1000, view["position"]["z_mm"] / 1000)
        target = (view["target"]["x_mm"] / 1000, view["target"]["y_mm"] / 1000, view["target"]["z_mm"] / 1000)
        is_human_view = view["id"].startswith("camera_human")
        is_stair_view = view["id"] == "camera_stair"
        needs_cutaway = (is_human_view or is_stair_view) and not transparent_walls
        set_camera_wall_cutaway(
            wall_records,
            (camera.location.x, camera.location.z),
            (target[0], target[2]),
            needs_cutaway,
        )
        set_camera_opening_cutaway(
            opening_records,
            (camera.location.x, camera.location.z),
            (target[0], target[2]),
            needs_cutaway,
        )
        # Low-confidence CAD clusters are useful in overview audits, but their
        # guessed categories should not overlap reviewed case furniture in a
        # presentation image.
        for asset_data, asset_root in zip(
            preview["render"].get("assets", []), asset_records, strict=False
        ):
            hide_placeholder = (
                is_human_view
                and asset_data.get("provenance") == "catalog_placeholder"
                and asset_data.get("confidence", 0) < .55
            )
            set_object_tree_hidden(asset_root, hide_placeholder)
        stairs.hide_render = False
        configure_presentation_shell(
            presentation_shell,
            (camera.location.x, camera.location.z),
            (target[0], target[2]),
            False,
        )
        presentation_light.data.energy = (
            (220 if is_stair_view else 110 if is_human_view else 0)
            if options.get("accent_lights", True)
            else 0
        )
        presentation_light.location = (
            (camera.location.x + target[0]) / 2,
            2.7,
            (camera.location.z + target[2]) / 2,
        )
        point_camera(presentation_light, target)
        camera.data.lens = view.get("lens_mm", 28)
        camera.data.sensor_fit = "HORIZONTAL"
        fov_deg = view.get("fov_deg")
        if isinstance(fov_deg, (int, float)) and 10 <= fov_deg <= 140:
            # New preview contract: explicit horizontal FOV wins over lens_mm.
            camera.data.lens = 18.0 / math.tan(math.radians(fov_deg) / 2)
        camera.data.clip_start = .04
        camera.data.sensor_width = 36
        camera.data.dof.use_dof = True
        # Focus on the framed subject even for close-ups (camera clip_start is
        # .04 m and the orbit can get within .6 m), and let a view carry its
        # own aperture; default stays at the historical f/6.3.
        camera.data.dof.focus_distance = max(0.4, (Vector(target) - camera.location).length)
        camera.data.dof.aperture_fstop = float(view.get("fstop", 6.3))
        for panel in ceiling_panels:
            panel.hide_render = not is_human_view
        for fixture_mesh in fixture_meshes:
            fixture_mesh.hide_render = not is_human_view
        point_camera(camera, target)
        output = Path(image_path) if index == 0 else Path(image_path).with_name(f"{Path(image_path).stem}-{view['id']}.png")
        scene.render.filepath = str(output)
        bpy.ops.render.render(write_still=True)
        rendered_paths.append(str(output))

    scene["rendered_images"] = json.dumps(rendered_paths, ensure_ascii=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:]
    if len(args) != 3:
        raise SystemExit("expected preview.json blend_path image_path")
    try:
        main(*args)
    except BaseException:
        # Blender's --background exits 0 even when the script raises; turn any
        # worker failure into a nonzero exit so callers never mistake stale
        # output files from a previous render for a fresh result.
        traceback.print_exc()
        sys.exit(1)
