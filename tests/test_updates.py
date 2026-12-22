from __future__ import annotations

from residential_design.plugins.updates import (
    UpdateArtifact,
    UpdateManifest,
    check_update,
    is_newer,
    load_update_manifest,
)


def test_version_comparison():
    assert is_newer("0.2.0", "0.1.9")
    assert is_newer("0.10.0", "0.9.9")
    assert not is_newer("1.0", "1.0.0")
    assert is_newer("1.0.1", "1.0")


def test_check_update_requires_platform_artifact():
    manifest = UpdateManifest(
        version="0.2.0",
        released_at="2026-12-01",
        notes="plugin platform",
        platforms={
            "web": UpdateArtifact(
                url="/downloads/residential-design-0.2.0.zip",
                sha256="a" * 64,
                size_bytes=1024,
            )
        },
    )
    available = check_update(manifest, current="0.1.0", platform="web")
    assert available["update_available"] is True
    assert available["artifact"]["url"].endswith(".zip")
    assert check_update(manifest, current="0.2.0", platform="web")[
        "update_available"
    ] is False
    assert check_update(manifest, current="0.1.0", platform="ios")[
        "update_available"
    ] is False


def test_default_manifest_loads():
    manifest = load_update_manifest()
    assert manifest.version
    assert isinstance(manifest.platforms, dict)
