"""v0.4.0 QA: independently verify local GLTF asset library manifest against disk."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WEB = ROOT / "src" / "residential_design" / "web"
MODELS = WEB / "assets" / "models"
manifest = json.loads((ROOT / "src" / "residential_design" / "data" / "model_library.json").read_text(encoding="utf-8"))
report: dict = {"manifest": {}, "models": {}, "problems": []}
problems: list[str] = report["problems"]

models = manifest["models"]
disk_files = sorted(p for p in MODELS.rglob("*") if p.is_file())
report["manifest"] = {
    "version": manifest.get("version"),
    "generated_at": manifest.get("generated_at"),
    "resolution": manifest.get("resolution"),
    "format": manifest.get("format"),
    "base_path": manifest.get("base_path"),
    "web_base": manifest.get("web_base"),
    "model_count": manifest.get("model_count"),
    "total_files": manifest.get("total_files"),
    "total_bytes": manifest.get("total_bytes"),
    "total_triangles": manifest.get("total_triangles"),
    "actual_model_dirs": len([p for p in MODELS.iterdir() if p.is_dir()]),
    "actual_files": len(disk_files),
    "actual_bytes": sum(p.stat().st_size for p in disk_files),
}
if manifest.get("model_count") != len(models) or len(models) != 7:
    problems.append(f"model_count mismatch: manifest={manifest.get('model_count')} entries={len(models)}")
if manifest.get("total_files") != len(disk_files) or len(disk_files) != 38:
    problems.append(f"total_files mismatch: manifest={manifest.get('total_files')} disk={len(disk_files)}")
if manifest.get("total_bytes") != report["manifest"]["actual_bytes"]:
    problems.append(f"total_bytes mismatch: manifest={manifest.get('total_bytes')} disk={report['manifest']['actual_bytes']}")

manifest_paths: set[str] = set()
for model_id, model in models.items():
    entry = model.get("entry")
    entry_path = WEB / entry if entry else None
    info = {
        "name": model.get("name"),
        "license": model.get("license"),
        "source": model.get("source"),
        "source_url": model.get("source_url"),
        "author": model.get("author"),
        "entry": entry,
        "entry_exists": bool(entry_path and entry_path.is_file()),
        "files": len(model.get("files") or []),
        "file_count": model.get("file_count"),
        "total_bytes": model.get("total_bytes"),
        "triangles": model.get("triangles"),
        "mismatches": [],
    }
    if model.get("license") != "CC0-1.0":
        problems.append(f"{model_id}: license={model.get('license')}")
    if not info["entry_exists"]:
        problems.append(f"{model_id}: entry missing {entry}")
    actual_model_files = sorted(p for p in (MODELS / model_id).rglob("*") if p.is_file()) if (MODELS / model_id).is_dir() else []
    actual_bytes = sum(p.stat().st_size for p in actual_model_files)
    if len(actual_model_files) != model.get("file_count"):
        problems.append(f"{model_id}: file_count manifest={model.get('file_count')} disk={len(actual_model_files)}")
    if actual_bytes != model.get("total_bytes"):
        problems.append(f"{model_id}: total_bytes manifest={model.get('total_bytes')} disk={actual_bytes}")
    for item in model.get("files") or []:
        rel = item["path"]
        path = MODELS / model_id / rel
        manifest_paths.add(str(path.resolve()))
        if not path.is_file():
            info["mismatches"].append(f"missing:{rel}")
            continue
        data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        md5 = hashlib.md5(data).hexdigest()
        if sha != item.get("sha256"):
            info["mismatches"].append(f"sha256:{rel}")
        if md5 != item.get("md5"):
            info["mismatches"].append(f"md5:{rel}")
        if len(data) != item.get("size_bytes"):
            info["mismatches"].append(f"size:{rel}")
        if item.get("verified") is not True:
            info["mismatches"].append(f"verified!=true:{rel}")
    # GLTF references must resolve locally (no external URI).
    if entry_path and entry_path.is_file():
        gltf = json.loads(entry_path.read_text(encoding="utf-8"))
        uris = [b.get("uri") for b in gltf.get("buffers") or []] + [img.get("uri") for img in gltf.get("images") or []]
        missing_refs = [u for u in uris if u and not u.startswith("data:") and not (entry_path.parent / u).is_file()]
        info["gltf_refs"] = len([u for u in uris if u])
        info["gltf_external_refs"] = [u for u in uris if u and (u.startswith("http") or u.startswith("//"))]
        if missing_refs:
            problems.append(f"{model_id}: gltf missing local refs {missing_refs}")
        if info["gltf_external_refs"]:
            problems.append(f"{model_id}: external refs {info['gltf_external_refs']}")
        info["meshes"] = len(gltf.get("meshes") or [])
        info["nodes"] = len(gltf.get("nodes") or [])
        info["materials"] = len(gltf.get("materials") or [])
        info["textures"] = len(gltf.get("textures") or [])
    if info["mismatches"]:
        problems.append(f"{model_id}: mismatches {info['mismatches']}")
    report["models"][model_id] = info

unreferenced = sorted(str(p.resolve()) for p in disk_files if str(p.resolve()) not in manifest_paths)
if unreferenced:
    problems.append(f"unreferenced files on disk: {unreferenced}")
report["unreferenced"] = unreferenced
report["all_hashes_ok"] = not problems
out = ROOT / "docs" / "qa" / "v0.4.0" / "asset_library_verification.json"
out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=1))
