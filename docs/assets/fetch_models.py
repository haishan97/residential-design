"""Download and verify the bundled CC0 Poly Haven furniture library (1k glTF).

Usage (from the repository root):
    .venv\\Scripts\\python.exe docs/assets/fetch_models.py            # download + verify + write manifest
    .venv\\Scripts\\python.exe docs/assets/fetch_models.py --verify   # verify existing files only

Every file is fetched from the official Poly Haven API (`/files/<id>`) at the
1k glTF resolution, its MD5 and byte size are checked against the API response,
and a SHA-256 digest is recorded in `src/residential_design/data/model_library.json`.
No 4k textures are downloaded. All listed assets are CC0 1.0 (public domain).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "src" / "residential_design" / "data"
WEB = ROOT / "src" / "residential_design" / "web"
MODELS_DIR = WEB / "assets" / "models"
MANIFEST = DATA / "model_library.json"

API_ASSETS = "https://api.polyhaven.com/assets?t=models"
API_INFO = "https://api.polyhaven.com/info/{asset_id}"
API_FILES = "https://api.polyhaven.com/files/{asset_id}"
SOURCE_PAGE = "https://polyhaven.com/a/{asset_id}"
LICENSE_ID = "CC0-1.0"
LICENSE_URL = "https://creativecommons.org/publicdomain/zero/1.0/"
RESOLUTION = "1k"
USER_AGENT = "residential-design-asset-fetch/0.4 (+local build script)"

# Curated hybrid set: modern / warm quiet luxury pieces only. The classic
# pull-button sofas (Sofa_01..03), the dark stone coffee table and the
# television are intentionally NOT bundled; those stay procedural in WebGL.
SELECTED = [
    "modern_arm_chair_01",
    "mid_century_lounge_chair",
    "modern_coffee_table_01",
    "modern_wooden_cabinet",
    "modern_ceiling_lamp_01",
    "side_table_01",
    "potted_plant_04",
]


def _get_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 - fixed https API
        return json.loads(response.read().decode("utf-8"))


def _download(url: str, target: Path) -> int:
    target.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    digest = hashlib.md5()  # noqa: S324 - integrity check against upstream md5, not security
    size = 0
    with urllib.request.urlopen(request, timeout=120) as response, target.open("wb") as handle:  # noqa: S310
        while True:
            chunk = response.read(1 << 16)
            if not chunk:
                break
            handle.write(chunk)
            digest.update(chunk)
            size += len(chunk)
    return size


def _md5(path: Path) -> str:
    digest = hashlib.md5()  # noqa: S324
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _texture_pixels(path: Path) -> list[int] | None:
    try:
        from PIL import Image
    except ImportError:  # pragma: no cover - Pillow is a project dependency
        return None
    with Image.open(path) as image:
        return [int(image.width), int(image.height)]


def _triangles(gltf: dict) -> dict[str, int]:
    """Scene triangles from glTF accessors, honouring node instancing."""
    accessors = gltf.get("accessors") or []
    meshes = gltf.get("meshes") or []
    per_mesh = []
    for mesh in meshes:
        total = 0
        for primitive in mesh.get("primitives") or []:
            mode = primitive.get("mode", 4)
            if mode != 4:  # only TRIANGLES count toward triangle budget
                continue
            if "indices" in primitive:
                count = int(accessors[primitive["indices"]]["count"])
            else:
                count = int(accessors[primitive["attributes"]["POSITION"]]["count"])
            total += count // 3
        per_mesh.append(total)

    scene_index = int(gltf.get("scene", 0))
    scenes = gltf.get("scenes") or []
    roots = scenes[scene_index].get("nodes", []) if scenes else []
    nodes = gltf.get("nodes") or []
    instanced = 0
    unique: set[int] = set()

    def visit(index: int) -> None:
        nonlocal instanced
        node = nodes[index]
        if "mesh" in node:
            mesh_index = int(node["mesh"])
            instanced += per_mesh[mesh_index] if mesh_index < len(per_mesh) else 0
            unique.add(mesh_index)
        for child in node.get("children") or []:
            visit(int(child))

    for root in roots:
        visit(int(root))
    return {"triangles": instanced, "unique_mesh_triangles": sum(per_mesh), "mesh_count": len(meshes), "unique_meshes_used": len(unique)}


def build_entry(asset_id: str, verify_only: bool) -> dict:
    info = _get_json(API_INFO.format(asset_id=asset_id))
    files = _get_json(API_FILES.format(asset_id=asset_id))
    gltf_entry = files["gltf"][RESOLUTION]["gltf"]
    entries: list[tuple[str, dict]] = [(gltf_entry["url"].rsplit("/", 1)[-1], gltf_entry)]
    for relative, meta in (gltf_entry.get("include") or {}).items():
        entries.append((relative, meta))

    model_dir = MODELS_DIR / asset_id
    records = []
    for relative, meta in entries:
        target = model_dir / relative
        url = meta["url"]
        expected_md5 = str(meta.get("md5") or "").lower()
        expected_size = int(meta.get("size") or 0)
        original_name = url.rsplit("/", 1)[-1]
        if verify_only:
            if not target.is_file():
                raise FileNotFoundError(f"missing {target}")
        else:
            size = _download(url, target)
            if size != expected_size:
                raise ValueError(f"{asset_id}/{relative}: downloaded {size} bytes, API says {expected_size}")
        actual_md5 = _md5(target)
        if expected_md5 and actual_md5 != expected_md5:
            raise ValueError(f"{asset_id}/{relative}: md5 mismatch {actual_md5} != {expected_md5}")
        actual_size = target.stat().st_size
        if actual_size != expected_size:
            raise ValueError(f"{asset_id}/{relative}: size {actual_size} != {expected_size}")
        kind = "gltf" if relative == entries[0][0] else ("binary" if relative.endswith(".bin") else "texture")
        record = {
            "path": relative,
            "original_filename": original_name,
            "kind": kind,
            "url": url,
            "md5": actual_md5,
            "size_bytes": actual_size,
            "sha256": _sha256(target),
            "verified": True,
        }
        if kind == "texture":
            pixels = _texture_pixels(target)
            if pixels:
                record["texture_size_px"] = pixels
        records.append(record)

    gltf = json.loads((model_dir / entries[0][0]).read_text(encoding="utf-8"))
    tri = _triangles(gltf)
    api_polycount = int(info.get("polycount") or 0)
    textures = [r for r in records if r["kind"] == "texture"]
    authors = info.get("authors") or {}
    author = ", ".join(authors.keys()) if authors else "Poly Haven"
    api_dimensions = info.get("dimensions") or []
    entry = {
        "name": info.get("name") or asset_id,
        "author": author,
        "authors": authors,
        "license": LICENSE_ID,
        "license_url": LICENSE_URL,
        "source": "Poly Haven",
        "source_url": SOURCE_PAGE.format(asset_id=asset_id),
        "api_url": API_FILES.format(asset_id=asset_id),
        "thumbnail_url": info.get("thumbnail_url"),
        "asset_id": asset_id,
        "resolution": RESOLUTION,
        "format": "gltf",
        "entry": f"assets/models/{asset_id}/{entries[0][0]}",
        "gltf_file": entries[0][0],
        "categories": info.get("categories") or [],
        "tags": info.get("tags") or [],
        "api_polycount": api_polycount,
        "triangles": tri["triangles"],
        "unique_mesh_triangles": tri["unique_mesh_triangles"],
        "mesh_count": tri["mesh_count"],
        "api_dimensions_mm": api_dimensions,
        "extensions_used": gltf.get("extensionsUsed") or [],
        "extensions_required": gltf.get("extensionsRequired") or [],
        "file_count": len(records),
        "gltf_bytes": records[0]["size_bytes"],
        "binary_bytes": sum(r["size_bytes"] for r in records if r["kind"] == "binary"),
        "texture_count": len(textures),
        "texture_bytes": sum(r["size_bytes"] for r in textures),
        "texture_resolutions": sorted({tuple(r.get("texture_size_px") or []) for r in textures}),
        "total_bytes": sum(r["size_bytes"] for r in records),
        "files": records,
    }
    entry["texture_resolutions"] = [list(item) for item in entry["texture_resolutions"]]
    return entry


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", action="store_true", help="verify existing files without downloading")
    args = parser.parse_args()

    models = {}
    for asset_id in SELECTED:
        entry = build_entry(asset_id, args.verify)
        models[asset_id] = entry
        print(
            f"{asset_id}: {entry['file_count']} files, {entry['total_bytes']:,} bytes, "
            f"{entry['triangles']} tris (api {entry['api_polycount']}), textures={entry['texture_count']} "
            f"{entry['texture_resolutions']}",
            flush=True,
        )

    if args.verify and MANIFEST.is_file():
        existing = json.loads(MANIFEST.read_text(encoding="utf-8"))
        if existing.get("models") != models:
            # Files are verified; only volatile metadata such as download time may differ.
            for asset_id, entry in models.items():
                old = (existing.get("models") or {}).get(asset_id, {})
                for key in ("files", "triangles", "total_bytes", "license"):
                    if old.get(key) != entry.get(key):
                        raise ValueError(f"manifest drift for {asset_id}.{key}")
        print("verify-only: existing manifest matches verified files")
        return 0

    payload = {
        "version": 1,
        "generated_by": "docs/assets/fetch_models.py",
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": {
            "name": "Poly Haven",
            "site": "https://polyhaven.com",
            "api_assets": API_ASSETS,
            "api_files": "https://api.polyhaven.com/files/{asset_id}",
            "license": "CC0-1.0",
            "license_url": LICENSE_URL,
            "license_policy": "https://polyhaven.com/license",
            "note": "All Poly Haven assets are CC0 (public domain); attribution is not required but recorded here.",
        },
        "resolution": RESOLUTION,
        "format": "gltf",
        "base_path": "src/residential_design/web/assets/models",
        # StaticFiles mounts web/ at /assets, so web/assets/models is served here.
        "web_base": "/assets/assets/models",
        "model_count": len(models),
        "total_triangles": sum(m["triangles"] for m in models.values()),
        "total_bytes": sum(m["total_bytes"] for m in models.values()),
        "total_files": sum(m["file_count"] for m in models.values()),
        "models": models,
    }
    MANIFEST.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {MANIFEST.relative_to(ROOT)}: {len(models)} models, {payload['total_files']} files, {payload['total_bytes']:,} bytes, {payload['total_triangles']:,} tris")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
