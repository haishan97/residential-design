from __future__ import annotations

import hashlib
import importlib.util
import json
import zipfile
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]


def _release_builder() -> ModuleType:
    spec = importlib.util.spec_from_file_location("rd_build_release", ROOT / "scripts" / "build_release.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def test_build_release_packages_full_source_and_web(tmp_path: Path) -> None:
    builder = _release_builder()
    result = builder.build("0.0.0-test", "release packaging test", tmp_path / "dist", False)
    source = Path(result["source"])
    web = Path(result["web"])
    manifest_path = Path(result["manifest"])
    assert source.is_file() and web.is_file() and manifest_path.is_file()

    with zipfile.ZipFile(source) as archive:
        source_names = set(archive.namelist())
    for required in (
        "README.md",
        "README.zh-CN.md",
        "LICENSE",
        "NOTICE",
        "start.bat",
        "tools/i18n/parts/zh-CN.app.json",
        "tools/i18n/parts/en-US.app.json",
        "scripts/build_i18n_dicts.py",
        "scripts/build_release.py",
        "services/cloud_3dgs_gateway/app.py",
        "services/cloud_3dgs_gateway/README.md",
        "src/residential_design/procedural_modeling.py",
        "src/residential_design/blender_worker.py",
        "src/residential_design/web/i18n/index.js",
        "src/residential_design/web/i18n/zh-CN.js",
        "src/residential_design/web/i18n/en-US.js",
        "tests/test_hci_i18n.py",
        "tests/test_cloud_3dgs_gateway.py",
    ):
        assert required in source_names, required
    forbidden_prefixes = ("data/runtime/", "handoff/", "dist/", "tmp/", ".venv/")
    leaked = sorted(
        name
        for name in source_names
        if name == ".env"
        or name.startswith(forbidden_prefixes)
        or "__pycache__" in name
        or name.endswith(".pyc")
    )
    assert leaked == [], leaked[:20]

    with zipfile.ZipFile(web) as archive:
        web_names = set(archive.namelist())
    for required in (
        "src/residential_design/web/index.html",
        "src/residential_design/web/styles.css",
        "src/residential_design/web/workbench.js",
        "src/residential_design/web/sw.js",
        "src/residential_design/web/i18n/index.js",
        "src/residential_design/web/i18n/zh-CN.js",
        "src/residential_design/web/i18n/en-US.js",
    ):
        assert required in web_names, required
    assert not any("__pycache__" in name or name.endswith(".pyc") for name in web_names)

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["version"] == "0.0.0-test"
    web_artifact = manifest["platforms"]["web"]
    assert web_artifact["url"] == "/downloads/rd-web-0.0.0-test.zip"
    assert web_artifact["sha256"] == _sha256(web)
    assert web_artifact["size_bytes"] == web.stat().st_size
    source_artifact = manifest["platforms"]["windows"]
    assert source_artifact["url"] == "/downloads/rd-source-0.0.0-test.zip"
    assert source_artifact["sha256"] == _sha256(source)
    assert source_artifact["size_bytes"] == source.stat().st_size
