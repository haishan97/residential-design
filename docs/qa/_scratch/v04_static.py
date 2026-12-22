"""v0.4.0 QA: PWA v9 static shell, version markers, perf doc/JSON consistency."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[3]
WEB = ROOT / "src" / "residential_design" / "web"
OUT = ROOT / "docs" / "qa" / "v0.4.0"
BASE = "http://127.0.0.1:8001"
report: dict = {"problems": []}
problems: list[str] = report["problems"]

sw_text = (WEB / "sw.js").read_text(encoding="utf-8")
cache_name = re.search(r'const CACHE = "([^"]+)"', sw_text).group(1)
shell_block = re.search(r"const SHELL = \[(.*?)\];", sw_text, re.S).group(1)
shell = re.findall(r'"([^"]+)"', shell_block)
report["pwa"] = {"cache_name": cache_name, "shell_count": len(shell), "shell": []}
if cache_name != "rd-shell-v9":
    problems.append(f"cache name {cache_name}")
if len(shell) != 17:
    problems.append(f"shell count {len(shell)}")
if "skipWaiting" not in sw_text or "clients.claim" not in sw_text or "caches.delete" not in sw_text:
    problems.append("SW lifecycle hooks missing")
with httpx.Client(base_url=BASE, timeout=20.0) as client:
    for entry in shell:
        live = client.get(entry)
        if entry == "/":
            disk = WEB / "index.html"
        elif entry == "/plugins":
            disk = WEB / "plugins.html"
        elif entry.startswith("/assets/"):
            disk = WEB / entry[len("/assets/"):]
        else:
            disk = None
        sha_live = hashlib.sha256(live.content).hexdigest()
        sha_disk = hashlib.sha256(disk.read_bytes()).hexdigest() if disk and disk.is_file() else None
        ok = live.status_code == 200 and sha_disk is not None and sha_live == sha_disk
        report["pwa"]["shell"].append({"entry": entry, "status": live.status_code, "bytes": len(live.content), "sha256_16": sha_live[:16], "matches_disk": sha_live == sha_disk})
        if not ok:
            problems.append(f"shell {entry}: status={live.status_code} live==disk:{sha_live == sha_disk}")
    # GLTF vendor files + sample model reachable via SW-eligible static paths
    for path in ("/assets/vendor/GLTFLoader.js", "/assets/vendor/BufferGeometryUtils.js", "/assets/assets/models/modern_arm_chair_01/modern_arm_chair_01_1k.gltf"):
        r = client.get(path)
        report["pwa"].setdefault("extra_static", {})[path] = {"status": r.status_code, "bytes": len(r.content)}
        if r.status_code != 200:
            problems.append(f"static {path} status {r.status_code}")

# Old snapshot comparison
snap = (ROOT / "docs/performance/sw_v8_snapshot.js").read_text(encoding="utf-8")
old_cache = re.search(r'const CACHE = "([^"]+)"', snap).group(1)
report["pwa"]["old_snapshot"] = {"cache_name": old_cache, "sha256": hashlib.sha256(snap.encode("utf-8")).hexdigest(), "bytes": len(snap.encode("utf-8"))}
if old_cache != "rd-shell-v8":
    problems.append(f"old snapshot cache {old_cache}")
if hashlib.sha256(snap.encode("utf-8")).hexdigest() != "bdbd0488970e1a5c7951cdf029171c02878d7939ef7cf34313651d984af1eb19":
    problems.append("sw_v8 snapshot sha mismatch")

# Upgrade evidence JSON summaries
upgrade = {}
for name in ("pwa_upgrade_live_v8_to_v9.json", "pwa_upgrade_seeded_v9.json", "pwa_upgrade_live_v8_to_v9_server_switch.json"):
    data = json.loads((ROOT / "docs" / "performance" / name).read_text(encoding="utf-8"))
    checks = data.get("checks") or {}
    failed = [k for k, v in checks.items() if not v]
    upgrade[name] = {"mode": data.get("mode"), "generated_at": data.get("generated_at"), "passed": data.get("passed"), "checks": len(checks), "failed": failed}
    if failed:
        problems.append(f"{name}: failed checks {failed}")
report["upgrade_evidence"] = upgrade

# Version markers
markers = {}
for rel in ("web/index.html", "web/app.js", "web/styles.css", "web/plugins.html", "web/sw.js"):
    text = (ROOT / "src" / "residential_design" / rel).read_text(encoding="utf-8")
    markers[rel] = sorted(set(re.findall(r"0\.4\.0", text)))[:3]
markers["config.py"] = sorted(set(re.findall(r'app_version: str = "([^"]+)"', (ROOT / "src" / "residential_design" / "config.py").read_text(encoding="utf-8"))))
markers["pyproject.toml"] = sorted(set(re.findall(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M)))
markers["dist/update_manifest.json"] = json.loads((ROOT / "dist" / "update_manifest.json").read_text(encoding="utf-8")).get("latest")
report["version_markers"] = markers

# Perf JSON vs Markdown consistency
perf = json.loads((ROOT / "docs" / "performance" / "perf_v0.4.0.json").read_text(encoding="utf-8"))
md = (ROOT / "docs" / "performance" / "v0.4.0-benchmark.md").read_text(encoding="utf-8")
webgl = perf["webgl"]
home = perf["pages"]["/"]
summary = {
    "label": perf["meta"]["label"],
    "generated_at": perf["meta"]["generated_at"],
    "frames": webgl["count"],
    "mean_ms": webgl["mean_ms"],
    "estimated_fps": webgl["estimated_fps"],
    "p95_ms": webgl["p95_ms"],
    "objects": webgl["objects"],
    "triangles": webgl["triangles"],
    "is_software": webgl["is_software_renderer"],
    "gltf_status": perf["gltf_assets"]["status"],
    "gltf_requests": perf["gltf_assets"]["request_count"],
    "gltf_bytes": perf["gltf_assets"]["size_bytes"],
    "home_fcp_ms": home["paints"].get("first-contentful-paint") if isinstance(home.get("paints"), dict) else None,
    "home_errors": home.get("errors"),
    "plugins_errors": perf["pages"]["/plugins"].get("errors"),
    "sw_served": perf["meta"]["sw_served"],
}
report["perf"] = summary
for needle in ("3.89 FPS", "24 帧", "256.93 ms", "Objects 309", "Tris 171,417", "loaded 5/5", "FCP 204.0 ms", "SwiftShader"):
    if needle not in md:
        problems.append(f"benchmark md missing marker {needle!r}")
if webgl["count"] != 24 or webgl["is_software_renderer"] is not True:
    problems.append("perf frames/software flag unexpected")
if perf["gltf_assets"]["status"]["loaded"] != 5 or perf["gltf_assets"]["status"]["failed"] != 0:
    problems.append("gltf status unexpected")
if home.get("errors") not in ({}, None) and any(home["errors"].values()):
    problems.append(f"home errors {home.get('errors')}")
report["all_static_ok"] = not problems
(OUT / "pwa_perf_static_verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({k: v for k, v in report.items() if k != "pwa"}, ensure_ascii=False, indent=1))
print("pwa:", json.dumps({k: v for k, v in report["pwa"].items() if k != "shell"}, ensure_ascii=False))
print("shell ok:", sum(1 for x in report["pwa"]["shell"] if x["matches_disk"] and x["status"] == 200), "/", len(report["pwa"]["shell"]))
