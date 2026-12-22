"""Build a reproducible source/web release and the update manifest.

Usage:
    python scripts/build_release.py --notes "plugin workbench"
    python scripts/build_release.py --dist tmp/release --notes "CI dry run"

The script deliberately excludes `.env`, runtime databases, caches and local
build output. Artifacts are written under dist/ (served at /downloads/) and the
manifest is written to dist/update_manifest.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tomllib
import zipfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE_FILES = (
    "README.md",
    "README.zh-CN.md",
    "LICENSE",
    "NOTICE",
    "CITATION.cff",
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
    "SECURITY.md",
    "THIRD_PARTY_NOTICES.md",
    ".env.example",
    "start.bat",
    "Dockerfile",
    "docker-compose.yml",
    "pyproject.toml",
)
SOURCE_DIRS = ("src", "docs", "scripts", "tests", "platforms", "tools", "services")
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", "build"}
SKIP_SUFFIXES = {".pyc", ".pyo", ".log", ".tmp", ".keystore"}


def project_version() -> str:
    payload = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return str(payload["project"]["version"])


def iter_files(path: Path):
    if path.is_file():
        yield path
        return
    for child in sorted(path.rglob("*")):
        if not child.is_file():
            continue
        if any(part in SKIP_DIRS for part in child.parts):
            continue
        if child.suffix in SKIP_SUFFIXES:
            continue
        yield child


def add_to_zip(archive: zipfile.ZipFile, path: Path, arc_root: str = "") -> None:
    for file in iter_files(path):
        relative = file.relative_to(ROOT)
        arcname = Path(arc_root) / relative if arc_root else relative
        archive.write(file, arcname.as_posix())


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build(version: str, notes: str, dist: Path, mandatory: bool) -> dict[str, object]:
    dist.mkdir(parents=True, exist_ok=True)

    source_name = f"rd-source-{version}.zip"
    source_path = dist / source_name
    with zipfile.ZipFile(source_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name in SOURCE_FILES:
            path = ROOT / name
            if path.exists():
                archive.write(path, name)
        for name in SOURCE_DIRS:
            path = ROOT / name
            if path.exists():
                add_to_zip(archive, path)

    web_name = f"rd-web-{version}.zip"
    web_path = dist / web_name
    web_root = ROOT / "src" / "residential_design" / "web"
    with zipfile.ZipFile(web_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        add_to_zip(archive, web_root)

    released_at = datetime.now(UTC).date().isoformat()
    source_artifact = {
        "url": f"/downloads/{source_name}",
        "sha256": sha256(source_path),
        "size_bytes": source_path.stat().st_size,
        "notes": "完整源码包；不包含 .env、数据库和运行缓存。",
    }
    web_artifact = {
        "url": f"/downloads/{web_name}",
        "sha256": sha256(web_path),
        "size_bytes": web_path.stat().st_size,
        "notes": "PWA 静态资源包；解压后覆盖 residential_design/web。",
    }
    android_source = ROOT / "platforms" / "android" / "build" / "rd-android-debug.apk"
    if android_source.is_file():
        android_name = f"rd-android-{version}-debug.apk"
        android_path = dist / android_name
        shutil.copy2(android_source, android_path)
        android_artifact = {
            "url": f"/downloads/{android_name}",
            "sha256": sha256(android_path),
            "size_bytes": android_path.stat().st_size,
            "notes": "WebView 外壳，debug keystore 签名；正式发布请用 release keystore 重新签名。",
        }
    else:
        android_artifact = {
            **source_artifact,
            "notes": "源码包；运行 platforms/android/build_apk.ps1 后重新构建清单。",
        }
    platforms = {
        "web": web_artifact,
        "windows": {
            **source_artifact,
            "notes": "源码包；用 Tauri 2 构建 Windows 安装包后替换此 artifact。",
        },
        "macos": {
            **source_artifact,
            "notes": "源码包；用 Tauri 2 构建 macOS .app/.dmg 后替换此 artifact。",
        },
        "linux": {
            **source_artifact,
            "notes": "源码包；用 Tauri 2 构建 AppImage/.deb 后替换此 artifact。",
        },
        "ios": {
            **source_artifact,
            "notes": "源码包；用 Capacitor iOS 工程构建 .ipa 后替换此 artifact。",
        },
        "android": android_artifact,
        "harmonyos": {
            **source_artifact,
            "notes": "源码包；用 ArkWeb 外壳构建 HarmonyOS 应用后替换此 artifact。",
        },
    }
    manifest = {
        "version": version,
        "released_at": released_at,
        "notes": notes,
        "mandatory": mandatory,
        "platforms": platforms,
    }
    manifest_path = dist / "update_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {
        "manifest": str(manifest_path),
        "source": str(source_path),
        "web": str(web_path),
        "version": version,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Residential Design release artifacts")
    parser.add_argument("--notes", default="常规更新", help="release notes")
    parser.add_argument("--dist", default="dist", help="output directory (relative to repo)")
    parser.add_argument("--version", default="", help="override version")
    parser.add_argument("--mandatory", action="store_true", help="mark update mandatory")
    args = parser.parse_args()

    version = args.version or project_version()
    dist = (ROOT / args.dist).resolve() if not Path(args.dist).is_absolute() else Path(args.dist)
    result = build(version, args.notes, dist, args.mandatory)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
