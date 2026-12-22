from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator

DATA_ROOT = Path(__file__).resolve().parents[1] / "data"
DEFAULT_MANIFEST_PATH = DATA_ROOT / "update_manifest.json"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class UpdateArtifact(BaseModel):
    url: str
    sha256: str = ""
    size_bytes: int = 0
    min_version: str | None = None
    notes: str | None = None

    @field_validator("url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        if value.startswith("/downloads/"):
            return value
        if value.startswith("https://"):
            return value
        raise ValueError("update URL must be https:// or /downloads/")

    @field_validator("sha256")
    @classmethod
    def _validate_sha(cls, value: str) -> str:
        if value and not _SHA256.match(value):
            raise ValueError("sha256 must be 64 lowercase hex characters")
        return value


class UpdateManifest(BaseModel):
    version: str
    released_at: str
    notes: str = ""
    mandatory: bool = False
    platforms: dict[str, UpdateArtifact] = Field(default_factory=dict)


def parse_version(value: str) -> tuple[int, ...]:
    parts: list[int] = []
    for piece in value.strip().lstrip("v").split("."):
        match = re.match(r"^\d+", piece)
        parts.append(int(match.group(0)) if match else 0)
    return tuple(parts) or (0,)


def is_newer(candidate: str, current: str) -> bool:
    return parse_version(candidate) > parse_version(current)


def load_update_manifest(path: Path | str | None = None) -> UpdateManifest:
    manifest_path = Path(path) if path else DEFAULT_MANIFEST_PATH
    if not manifest_path.is_file() and manifest_path != DEFAULT_MANIFEST_PATH:
        manifest_path = DEFAULT_MANIFEST_PATH
    if not manifest_path.is_file():
        return UpdateManifest(
            version="0.1.0",
            released_at="",
            notes="No update manifest configured.",
            platforms={},
        )
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    return UpdateManifest.model_validate(payload)


def check_update(
    manifest: UpdateManifest, *, current: str, platform: str
) -> dict[str, Any]:
    artifact = manifest.platforms.get(platform)
    available = bool(artifact) and is_newer(manifest.version, current)
    return {
        "current": current,
        "latest": manifest.version,
        "released_at": manifest.released_at,
        "notes": manifest.notes,
        "update_available": available,
        "mandatory": manifest.mandatory and available,
        "platform": platform,
        "artifact": artifact.model_dump() if artifact and available else None,
    }
