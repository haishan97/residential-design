from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path


DATA_ROOT = Path(__file__).with_name("data")


@lru_cache
def load_asset_catalog() -> dict[str, list[dict[str, object]]]:
    return json.loads((DATA_ROOT / "asset_catalog.json").read_text(encoding="utf-8"))


@lru_cache
def load_case_library() -> dict[str, object]:
    return json.loads((DATA_ROOT / "case_library.json").read_text(encoding="utf-8"))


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
