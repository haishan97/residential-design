from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA_ROOT = Path(__file__).resolve().parents[1] / "data"
LICENSE_PATH = DATA_ROOT / "asset_licenses.json"
REMOTE_PATH = DATA_ROOT / "remote_assets.json"

ALLOWED_LICENSES = frozenset(
    {
        "CC0-1.0",
        "CC-BY-4.0",
        "Project-Internal-Demo-1.0",
        "User-Provided-1.0",
    }
)
LICENSE_LABELS = {
    "CC0-1.0": "CC0 1.0 公共领域",
    "CC-BY-4.0": "CC BY 4.0 署名",
    "Project-Internal-Demo-1.0": "项目内部演示（不可商用/不可再分发）",
    "User-Provided-1.0": "用户提供（仅本地使用）",
}


class LicenseError(RuntimeError):
    pass


@dataclass(frozen=True)
class LicenseEntry:
    asset_id: str
    name: str
    license: str
    source: str
    attribution: str | None
    commercial_use: bool
    redistributable: bool
    url: str | None
    kind: str  # asset | material | remote
    category: str | None = None
    size_bytes: int = 0
    tags: tuple[str, ...] = ()
    source_url: str | None = None

    @property
    def label(self) -> str:
        return LICENSE_LABELS.get(self.license, self.license)

    def to_dict(self) -> dict[str, Any]:
        return {
            "asset_id": self.asset_id,
            "name": self.name,
            "license": self.license,
            "license_label": self.label,
            "source": self.source,
            "attribution": self.attribution,
            "commercial_use": self.commercial_use,
            "redistributable": self.redistributable,
            "url": self.url,
            "kind": self.kind,
            "category": self.category,
            "size_bytes": self.size_bytes,
            "tags": list(self.tags),
            "source_url": self.source_url,
        }

    @classmethod
    def from_dict(cls, asset_id: str, data: dict[str, Any], kind: str) -> LicenseEntry:
        license_id = str(data.get("license") or "")
        if license_id not in ALLOWED_LICENSES:
            raise LicenseError(f"{asset_id}: unsupported license {license_id!r}")
        attribution = data.get("attribution")
        if license_id == "CC-BY-4.0" and not attribution:
            raise LicenseError(f"{asset_id}: CC BY 4.0 requires attribution")
        url = data.get("url")
        if kind == "remote" and (not url or not str(url).startswith("https://")):
            raise LicenseError(f"{asset_id}: remote assets require an https URL")
        return cls(
            asset_id=asset_id,
            name=str(data.get("name") or asset_id),
            license=license_id,
            source=str(data.get("source") or ""),
            attribution=str(attribution) if attribution else None,
            commercial_use=bool(data.get("commercial_use")),
            redistributable=bool(data.get("redistributable")),
            url=str(url) if url else None,
            kind=kind,
            category=str(data.get("category")) if data.get("category") else None,
            size_bytes=int(data.get("size_bytes") or 0),
            tags=tuple(str(tag) for tag in (data.get("tags") or [])),
            source_url=str(data.get("source_url")) if data.get("source_url") else None,
        )


class LicenseRegistry:
    def __init__(self, entries: dict[str, LicenseEntry]) -> None:
        self.entries = entries

    @classmethod
    def load(
        cls,
        *,
        license_path: Path | None = None,
        remote_path: Path | None = None,
    ) -> LicenseRegistry:
        license_file = license_path or LICENSE_PATH
        remote_file = remote_path or REMOTE_PATH
        payload = json.loads(license_file.read_text(encoding="utf-8"))
        entries: dict[str, LicenseEntry] = {}
        for kind in ("assets", "materials"):
            for asset_id, data in (payload.get(kind) or {}).items():
                if asset_id in entries:
                    raise LicenseError(f"duplicate license entry: {asset_id}")
                entries[asset_id] = LicenseEntry.from_dict(
                    asset_id, data, "asset" if kind == "assets" else "material"
                )
        if remote_file.is_file():
            remote = json.loads(remote_file.read_text(encoding="utf-8"))
            for data in remote.get("assets") or []:
                asset_id = str(data.get("id") or "")
                if not asset_id:
                    raise LicenseError("remote asset without id")
                if asset_id in entries:
                    raise LicenseError(f"duplicate license entry: {asset_id}")
                entries[asset_id] = LicenseEntry.from_dict(asset_id, data, "remote")
        return cls(entries)

    def get(self, asset_id: str) -> LicenseEntry | None:
        return self.entries.get(asset_id)

    def require(self, asset_id: str) -> LicenseEntry:
        entry = self.get(asset_id)
        if entry is None:
            raise LicenseError(f"asset is not licensed: {asset_id}")
        return entry

    def list(self, kind: str | None = None) -> list[LicenseEntry]:
        values = [entry for entry in self.entries.values() if kind is None or entry.kind == kind]
        return sorted(values, key=lambda item: (item.kind, item.asset_id))

    def remote_assets(self) -> list[LicenseEntry]:
        return self.list("remote")

    def summary(self) -> dict[str, Any]:
        by_license: dict[str, int] = {}
        by_kind: dict[str, int] = {}
        commercial = 0
        for entry in self.entries.values():
            by_license[entry.license] = by_license.get(entry.license, 0) + 1
            by_kind[entry.kind] = by_kind.get(entry.kind, 0) + 1
            if entry.commercial_use:
                commercial += 1
        return {
            "total": len(self.entries),
            "by_kind": by_kind,
            "by_license": by_license,
            "commercial_use": commercial,
            "allowed_licenses": sorted(ALLOWED_LICENSES),
        }

    def missing_from_catalog(self, catalog: dict[str, Any]) -> list[str]:
        missing: list[str] = []
        for key in ("assets", "materials"):
            for item in catalog.get(key) or []:
                asset_id = str(item.get("id") or "")
                if not asset_id or asset_id not in self.entries:
                    missing.append(asset_id or "<missing-id>")
        return missing

    def assert_catalog_licensed(self, catalog: dict[str, Any]) -> None:
        missing = self.missing_from_catalog(catalog)
        if missing:
            raise LicenseError(
                "catalog assets without a license entry: " + ", ".join(sorted(missing))
            )


@lru_cache
def load_license_registry() -> LicenseRegistry:
    return LicenseRegistry.load()
