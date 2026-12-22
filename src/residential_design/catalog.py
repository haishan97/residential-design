from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path


DATA_ROOT = Path(__file__).with_name("data")


@lru_cache
def load_asset_catalog() -> dict[str, object]:
    return json.loads((DATA_ROOT / "asset_catalog.json").read_text(encoding="utf-8"))


@lru_cache
def load_case_library() -> dict[str, object]:
    return json.loads((DATA_ROOT / "case_library.json").read_text(encoding="utf-8"))


@lru_cache
def load_real_product_library() -> dict[str, object]:
    path = DATA_ROOT / "real_product_library.json"
    if not path.is_file():
        return {"schema": None, "status": "awaiting_user_assets", "assets": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def public_real_product_manifest() -> dict[str, object]:
    """Return the real-product manifest with audit-only fields stripped.

    The workbench only needs the render gate, binding hints, measured
    dimensions and the local web URL.  Authorization evidence paths, reviewer
    identities and product-image records never leave the backend.
    """

    manifest = load_real_product_library()
    assets: dict[str, dict[str, object]] = {}
    for asset_id, entry in (manifest.get("assets") or {}).items():
        if not isinstance(entry, dict):
            continue
        scope = entry.get("license_scope") if isinstance(entry.get("license_scope"), dict) else {}
        bbox = entry.get("bbox") if isinstance(entry.get("bbox"), dict) else {}
        assets[asset_id] = {
            "asset_id": entry.get("asset_id"),
            "source_type": entry.get("source_type"),
            "platform": entry.get("platform"),
            "product_title": entry.get("product_title"),
            "sku_code": entry.get("sku_code"),
            "product_url": entry.get("product_url"),
            "price_cny": entry.get("price_cny"),
            "authorization_status": entry.get("authorization_status"),
            "status": entry.get("status"),
            "review_status": entry.get("review_status"),
            "render_gate": entry.get("render_gate"),
            "revocation": entry.get("revocation"),
            "expires_at": scope.get("expires_at"),
            "dimensions_mm": entry.get("dimensions_mm"),
            "pivot_check": entry.get("pivot_check"),
            "bbox": {"min_mm": bbox.get("min_mm")},
            "workbench_hint": entry.get("workbench_hint"),
            "web_url": entry.get("web_url"),
            "license": entry.get("license"),
            "bind_catalog_ids": entry.get("bind_catalog_ids") or [],
            "bind_categories": entry.get("bind_categories") or [],
            "triangle_count": entry.get("triangle_count"),
            "sha256": entry.get("sha256"),
        }
    return {
        "schema": manifest.get("schema"),
        "status": manifest.get("status"),
        "counts": manifest.get("counts"),
        "assets": assets,
        "web_binding": manifest.get("web_binding"),
    }


def asset_by_id(identifier: str) -> dict[str, object]:
    for asset in load_asset_catalog()["assets"]:
        if asset["id"] == identifier:
            return asset
    raise KeyError(identifier)


def material_by_id(identifier: str) -> dict[str, object]:
    for material in load_asset_catalog()["materials"]:
        if material["id"] == identifier:
            return material
    raise KeyError(identifier)
