"""Generate ``data/pbr_library.json`` from the bundled CC0 PBR sets.

The furniture material registry has one source of truth: this manifest.  Both
renderers (Blender worker, WebGL workbench) carry hand-maintained mirrors of
its *items* and *material_map*, and ``tests/test_pbr_library.py`` keeps all
three in sync — same pattern as the flooring library.

Texture sources (CC0 1.0, fetched by ``tools/fetch_pbr_sets.py``):

* ambientCG Fabric019, Leather037, PaintedPlaster017, Metal009
* three furniture items alias existing flooring sets (no duplicate files)

Usage::

    python tools/build_pbr_manifest.py
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "src" / "residential_design"
PBR_DIR = PKG / "web" / "assets" / "pbr"
FLOORING_DIR = PKG / "web" / "assets" / "flooring"
MANIFEST_PATH = PKG / "data" / "pbr_library.json"
LICENSES_PATH = PKG / "data" / "asset_licenses.json"

MAP_FILES = {"diff": "diff.jpg", "nor_gl": "nor_gl.jpg", "rough": "rough.jpg", "ao": "ao.jpg", "metal": "metal.jpg"}

# item_id -> display info.  Aliased items reuse an existing flooring set's
# files (texture_dir relative to web/assets), so nothing is duplicated on disk.
ITEMS: dict[str, dict] = {
    "pbr_oak_warm": {
        "display_name": "暖橡木（家具面）",
        "category": "wood",
        "texture_dir": "../flooring/floor_oak_natural_wide",
        "repeat_m": 0.75,
        "roughness": 0.45,
        "normal_strength": 0.45,
        "metallic": 0,
        "asset_id": "Planks??? (flooring set; see flooring_library.json)",
        "source": "bundled flooring set floor_oak_natural_wide",
    },
    "pbr_walnut_dark": {
        "display_name": "深胡桃木（家具面）",
        "category": "wood",
        "texture_dir": "../flooring/floor_walnut_dark",
        "repeat_m": 0.8,
        "roughness": 0.42,
        "normal_strength": 0.45,
        "metallic": 0,
        "asset_id": "(flooring set; see flooring_library.json)",
        "source": "bundled flooring set floor_walnut_dark",
    },
    "pbr_stone_light": {
        "display_name": "浅石材（台面）",
        "category": "stone",
        "texture_dir": "../flooring/floor_limestone_cream",
        "repeat_m": 0.9,
        "roughness": 0.4,
        "normal_strength": 0.5,
        "metallic": 0,
        "asset_id": "(flooring set; see flooring_library.json)",
        "source": "bundled flooring set floor_limestone_cream",
    },
    "pbr_fabric_linen": {
        "display_name": "亚麻织物",
        "category": "fabric",
        "repeat_m": 0.35,
        "roughness": 0.88,
        "normal_strength": 0.55,
        "metallic": 0,
        "asset_id": "Fabric019",
        "source": "ambientCG",
    },
    "pbr_leather_grain": {
        "display_name": "皮革纹理",
        "category": "leather",
        "repeat_m": 0.45,
        "roughness": 0.41,
        "normal_strength": 0.5,
        "metallic": 0,
        "asset_id": "Leather037",
        "source": "ambientCG",
    },
    "pbr_plaster_paint": {
        "display_name": "漆面 / 石膏",
        "category": "paint",
        "repeat_m": 1.4,
        "roughness": 0.62,
        "normal_strength": 0.35,
        "metallic": 0,
        "asset_id": "PaintedPlaster017",
        "source": "ambientCG",
    },
    "pbr_metal_brushed": {
        "display_name": "拉丝金属",
        "category": "metal",
        "repeat_m": 0.5,
        "roughness": 0.34,
        "normal_strength": 0.4,
        "metallic": 1,
        "asset_id": "Metal009",
        "source": "ambientCG",
    },
}

# Catalog material id -> PBR item + multiply tint (sRGB).  Tints recolour one
# shared texture per family (three leather tones from one leather set, etc.).
MATERIAL_MAP: dict[str, dict] = {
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

SOURCE_URL = "https://ambientcg.com"


def _folder_for(item_id: str, item: dict) -> Path:
    texture_dir = item.get("texture_dir")
    if texture_dir:
        return (PBR_DIR / texture_dir).resolve()
    return PBR_DIR / item_id


def _digest(path: Path) -> tuple[str, int, list[int]]:
    data = path.read_bytes()
    # JPEG SOF0/SOF2 carry the dimensions; the flooring test uses the same walk.
    index, width, height = 2, 0, 0
    while index < len(data):
        if data[index] != 0xFF:
            index += 1
            continue
        marker = data[index + 1]
        index += 2
        if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
            continue
        length = int.from_bytes(data[index : index + 2], "big")
        if marker in (0xC0, 0xC1, 0xC2):
            height = int.from_bytes(data[index + 3 : index + 5], "big")
            width = int.from_bytes(data[index + 5 : index + 7], "big")
            break
        index += length - 2
    return hashlib.sha256(data).hexdigest(), len(data), [width, height]


def build() -> dict:
    items: dict[str, dict] = {}
    for item_id, meta in ITEMS.items():
        folder = _folder_for(item_id, meta)
        textures = {}
        for kind, filename in MAP_FILES.items():
            path = folder / filename
            if not path.is_file():
                continue
            sha256, size, dims = _digest(path)
            textures[kind] = {"file": filename, "sha256": sha256, "size_bytes": size, "resolution": dims}
        if not {"diff", "nor_gl", "rough"}.issubset(textures):
            raise SystemExit(f"{item_id}: missing required maps in {folder}")
        items[item_id] = {
            **meta,
            "texture_dir": meta.get("texture_dir"),
            "textures": textures,
            "license": "CC0-1.0",
            "source_url": SOURCE_URL if meta["source"] == "ambientCG" else None,
        }
    return {
        "schema": "pbr-library/1.0",
        "note": "Furniture PBR texture registry; mirrors live in blender_worker.py (PBR_LIBRARY) and web/workbench.js (PBR_LIBRARY)."
        " Refetch sets with tools/fetch_pbr_sets.py and regenerate with tools/build_pbr_manifest.py.",
        "items": items,
        "material_map": MATERIAL_MAP,
    }


def licenses(manifest: dict) -> dict:
    """License entries for the newly bundled ambientCG sets."""
    entries = {}
    for item_id, item in manifest["items"].items():
        if item["source"] != "ambientCG":
            continue
        entries[item_id] = {
            "name": f"PBR 贴图套图 {item['asset_id']}（{item['display_name']}）",
            "license": "CC0-1.0",
            "source": "ambientCG",
            "attribution": f"ambientCG {item['asset_id']} (CC0 1.0); bundled 1K JPG diff/nor_gl/rough",
            "commercial_use": True,
            "redistributable": True,
            "url": item["source_url"],
            "kind": "texture",
        }
    return entries


def main() -> None:
    manifest = build()
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    license_payload = json.loads(LICENSES_PATH.read_text(encoding="utf-8"))
    license_payload["assets"].update(licenses(manifest))
    LICENSES_PATH.write_text(json.dumps(license_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    total = sum(t["size_bytes"] for item in manifest["items"].values() for t in item["textures"].values())
    print(f"wrote {MANIFEST_PATH.relative_to(ROOT)} ({len(manifest['items'])} items, {total / 1e6:.1f} MB of maps)")


if __name__ == "__main__":
    main()
