from __future__ import annotations

import json

import pytest

from residential_design.catalog import load_asset_catalog
from residential_design.plugins.licensing import (
    LicenseEntry,
    LicenseError,
    LicenseRegistry,
    load_license_registry,
)
from residential_design.plugins.net import UnsafeUrlError, validate_public_http_url


def test_every_catalog_asset_and_material_has_a_license():
    registry = load_license_registry()
    missing = registry.missing_from_catalog(load_asset_catalog())
    assert missing == []
    summary = registry.summary()
    assert summary["total"] >= 45
    assert summary["by_kind"] == {"asset": 28, "material": 18, "remote": 3}
    assert summary["commercial_use"] == 7  # 3 remote + 4 CC0 texture sets


def test_cc_by_requires_attribution():
    with pytest.raises(LicenseError):
        LicenseEntry.from_dict(
            "x", {"name": "x", "license": "CC-BY-4.0"}, "asset"
        )


def test_unknown_license_is_rejected(tmp_path):
    path = tmp_path / "licenses.json"
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "assets": {"x": {"name": "x", "license": "MIT"}},
                "materials": {},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(LicenseError):
        LicenseRegistry.load(license_path=path, remote_path=tmp_path / "none.json")


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/x",
        "http://127.0.0.1/x",
        "http://10.0.0.1/x",
        "http://192.168.1.1/x",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/x",
        "ftp://example.com/x",
        "file:///etc/passwd",
    ],
)
def test_public_url_guard_rejects_local_and_non_http(url):
    with pytest.raises(UnsafeUrlError):
        validate_public_http_url(url)


def test_public_url_guard_accepts_public_literal():
    assert (
        validate_public_http_url("https://93.184.216.34/model.glb")
        == "https://93.184.216.34/model.glb"
    )
