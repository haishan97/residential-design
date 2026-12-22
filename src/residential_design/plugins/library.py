from __future__ import annotations

import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from .licensing import ALLOWED_LICENSES, LicenseError


class LibraryError(RuntimeError):
    pass


_LOCKS: dict[str, asyncio.Lock] = {}


def _lock_for(path: Path) -> asyncio.Lock:
    key = str(path.resolve())
    lock = _LOCKS.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _LOCKS[key] = lock
    return lock


class UserAssetLibrary:
    """Small local furniture library for plugin-generated assets.

    The file is deliberately separate from the bundled catalog so user
    captures and product scans never overwrite licensed demo assets.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def _read(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {"version": 1, "assets": []}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise LibraryError(f"cannot read user asset library: {exc}") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("assets"), list):
            raise LibraryError("user asset library has an invalid shape")
        return payload

    def _write(self, payload: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(self.path.suffix + ".tmp")
        temp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        os.replace(temp, self.path)

    def _validate(self, asset: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(asset, dict):
            raise LibraryError("asset must be an object")
        asset_id = str(asset.get("id") or "").strip()
        name = str(asset.get("name") or "").strip()
        category = str(asset.get("category") or "furniture").strip()
        if not asset_id:
            raise LibraryError("asset id is required")
        if not name:
            raise LibraryError("asset name is required")
        dimensions: dict[str, int] = {}
        for key in ("width_mm", "depth_mm", "height_mm"):
            try:
                value = int(asset.get(key) or 0)
            except (TypeError, ValueError) as exc:
                raise LibraryError(f"{key} must be an integer") from exc
            if value < 10 or value > 10000:
                raise LibraryError(f"{key} must be between 10 and 10000 mm")
            dimensions[key] = value
        license_id = str(asset.get("license") or "User-Provided-1.0")
        if license_id not in ALLOWED_LICENSES:
            raise LicenseError(f"unsupported user asset license: {license_id}")
        cleaned = {
            "id": asset_id,
            "name": name,
            "category": category,
            "type": str(asset.get("type") or category),
            "width_mm": dimensions["width_mm"],
            "depth_mm": dimensions["depth_mm"],
            "height_mm": dimensions["height_mm"],
            "material": str(asset.get("material") or ""),
            "finish": str(asset.get("finish") or ""),
            "features": list(asset.get("features") or [])[:20],
            "source": str(asset.get("source") or "user"),
            "provider": str(asset.get("provider") or ""),
            "mode": str(asset.get("mode") or "parametric"),
            "confidence": float(asset.get("confidence") or 0.0),
            "needs_verification": bool(asset.get("needs_verification", True)),
            "license": license_id,
            "attribution": str(asset.get("attribution") or ""),
            "commercial_use": bool(asset.get("commercial_use", False)),
            "redistributable": bool(asset.get("redistributable", False)),
            "thumbnail_data_url": str(asset.get("thumbnail_data_url") or "")[:200_000],
            "spec": asset.get("spec") if isinstance(asset.get("spec"), dict) else {},
            "created_at": str(asset.get("created_at") or datetime.now(UTC).isoformat()),
        }
        return cleaned

    async def list(
        self, *, query: str | None = None, category: str | None = None
    ) -> list[dict[str, Any]]:
        async with _lock_for(self.path):
            payload = self._read()
        assets = [item for item in payload["assets"] if isinstance(item, dict)]
        if category:
            assets = [item for item in assets if item.get("category") == category]
        if query:
            needle = query.casefold()
            assets = [
                item
                for item in assets
                if needle in str(item.get("name", "")).casefold()
                or needle in str(item.get("category", "")).casefold()
            ]
        return sorted(assets, key=lambda item: str(item.get("created_at", "")), reverse=True)

    async def get(self, asset_id: str) -> dict[str, Any] | None:
        async with _lock_for(self.path):
            payload = self._read()
        for item in payload["assets"]:
            if isinstance(item, dict) and item.get("id") == asset_id:
                return item
        return None

    async def add(self, asset: dict[str, Any]) -> dict[str, Any]:
        cleaned = self._validate(asset)
        if not cleaned["id"].startswith(("user_", "plugin_")):
            cleaned["id"] = f"user_{uuid4().hex[:12]}"
        async with _lock_for(self.path):
            payload = self._read()
            assets = [item for item in payload["assets"] if isinstance(item, dict)]
            if len(assets) >= 500:
                raise LibraryError("user asset library is full (500 items)")
            existing = next((i for i in assets if i.get("id") == cleaned["id"]), None)
            if existing is not None:
                assets[assets.index(existing)] = cleaned
            else:
                assets.append(cleaned)
            payload["version"] = 1
            payload["assets"] = assets
            self._write(payload)
        return cleaned

    async def delete(self, asset_id: str) -> bool:
        async with _lock_for(self.path):
            payload = self._read()
            assets = [item for item in payload["assets"] if isinstance(item, dict)]
            remaining = [item for item in assets if item.get("id") != asset_id]
            if len(remaining) == len(assets):
                return False
            payload["assets"] = remaining
            self._write(payload)
            return True
