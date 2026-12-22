"""v0.4.0 QA read-only API probe (GET + the sanitised vision probe POST)."""
from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "docs" / "qa" / "v0.4.0"
OUT.mkdir(parents=True, exist_ok=True)
BASE = "http://127.0.0.1:8001"
FLAGSHIP = "prj_d049d31606214521a987262739fca210"
OLD = "prj_9f752736e5e24a74ac7bf25fb2e179e7"

SECRET_PATTERNS = [
    r"sk-[A-Za-z0-9_-]{12,}",
    r"Bearer\s+[A-Za-z0-9._-]{12,}",
    r"(?i)(api[_-]?key|secret|password|access[_-]?token)\s*[\"']?\s*[:=]\s*[\"'][^\"']{8,}",
]
SECRET_KEY_NAMES = {"api_key", "apikey", "access_token", "secret", "password", "token", "authorization"}

report: dict = {"base_url": BASE, "at": datetime.now(UTC).isoformat(timespec="seconds"), "checks": {}}
problems: list[str] = []


def scan_secrets(label: str, payload: object) -> None:
    text = json.dumps(payload, ensure_ascii=False)
    for pattern in SECRET_PATTERNS:
        if re.search(pattern, text):
            problems.append(f"{label}: matches secret pattern {pattern}")
    if isinstance(payload, dict):
        for key in payload:
            if str(key).lower() in SECRET_KEY_NAMES:
                problems.append(f"{label}: exposes key field {key}")


with httpx.Client(base_url=BASE, timeout=20.0) as client:
    # --- health / version / agents ---
    health = client.get("/health")
    report["checks"]["health"] = {"status": health.status_code, "body": health.json() if health.status_code == 200 else health.text[:200]}
    if health.status_code != 200 or health.json().get("status") != "ok":
        problems.append("health not ok")

    agent = client.get("/v1/system/agent")
    ab = agent.json()
    scan_secrets("system/agent", ab)
    report["checks"]["semantic_agent"] = {"status": agent.status_code, "body": ab}

    vision = client.get("/v1/system/vision-agent")
    vb = vision.json()
    scan_secrets("system/vision-agent", vb)
    report["checks"]["vision_agent_status"] = {"status": vision.status_code, "body": vb}

    probe = client.post("/v1/system/vision-agent/probe")
    pb = probe.json()
    scan_secrets("system/vision-agent/probe", pb)
    report["checks"]["vision_agent_probe"] = {"status": probe.status_code, "body": pb}

    # --- projects ---
    projects = client.get("/v1/projects")
    plist = projects.json()
    report["checks"]["projects"] = {
        "status": projects.status_code,
        "count": len(plist),
        "items": [
            {k: item.get(k) for k in ("project_id", "name", "latest_spec_version", "outcome", "status", "open_question_count", "updated_at")}
            for item in plist
        ],
    }

    for label, pid in (("flagship", FLAGSHIP), ("legacy_regression", OLD)):
        entry: dict = {}
        detail = client.get(f"/v1/projects/{pid}")
        entry["detail_status"] = detail.status_code
        if detail.status_code == 200:
            db = detail.json()
            spec = db.get("spec") or db
            entry["spec_version"] = spec.get("spec_version")
            entry["name"] = spec.get("name")
            entry["outcome"] = db.get("validation", {}).get("outcome") if isinstance(db.get("validation"), dict) else db.get("outcome")
            entry["source_text"] = str(spec.get("source_text") or "")[:200]
            entry["room_count"] = len(spec.get("rooms") or [])
        msgs = client.get(f"/v1/projects/{pid}/messages")
        if msgs.status_code == 200:
            mlist = msgs.json()
            entry["messages"] = [
                {
                    "role": m.get("role"),
                    "model": m.get("model"),
                    "agent_source": m.get("agent_source"),
                    "created_at": m.get("created_at"),
                    "content_len": len(str(m.get("content") or "")),
                    "content_head": str(m.get("content") or "").replace("\n", " ")[:160],
                }
                for m in mlist
            ]
        prev = client.get(f"/v1/projects/{pid}/preview")
        entry["preview_status"] = prev.status_code
        if prev.status_code == 200:
            pv = prev.json()
            c = pv["construction"]
            r = pv["render"]
            wa = c.get("wall_audit") or {}
            entry["preview"] = {
                "spec_version": pv.get("spec_version"),
                "width_mm": pv.get("width_mm"),
                "height_mm": pv.get("height_mm"),
                "rooms": len(c.get("rooms") or []),
                "walls": len(c.get("walls") or []),
                "wall_kinds": {k: sum(1 for w in c["walls"] if w["kind"] == k) for k in sorted({w["kind"] for w in c.get("walls") or []})},
                "wall_widths": sorted({w["width_mm"] for w in c.get("walls") or []}),
                "openings": len(c.get("openings") or []),
                "openings_status": {s: sum(1 for o in c["openings"] if o["validation_status"] == s) for s in sorted({o["validation_status"] for o in c.get("openings") or []})},
                "assets": len(r.get("assets") or []),
                "asset_materials": sorted({a["material_id"] for a in r.get("assets") or []}),
                "cameras": len(r.get("camera_views") or []),
                "wall_height_mm": r.get("wall_height_mm"),
                "wall_audit_ok": wa.get("ok"),
                "wall_audit_after": wa.get("walls_after"),
                "wall_audit_overlap_after": wa.get("overlap_conflicts_after"),
                "wall_topology_ok": (r.get("wall_topology") or {}).get("ok"),
                "mep_points": len((pv.get("mep") or {}).get("points") or []),
                "mep_routes": len((pv.get("mep") or {}).get("routes") or []),
            }
            (OUT / f"preview_{label}.json").write_text(json.dumps(pv, ensure_ascii=False, indent=1), encoding="utf-8")
        report["checks"][label] = entry

    # --- catalog / licenses / remote assets ---
    for key, path in (
        ("catalog", "/v1/catalog/assets"),
        ("licenses_summary", "/v1/licenses/summary"),
        ("remote_assets", "/v1/assets/remote"),
        ("system_update", "/v1/system/update"),
    ):
        r = client.get(path)
        body = r.json() if "json" in r.headers.get("content-type", "") else r.text[:500]
        if key == "catalog" and isinstance(body, dict):
            body = {"materials": len(body.get("materials") or []), "assets": len(body.get("assets") or []), "keys": sorted(body.keys())}
        if key == "remote_assets" and isinstance(body, (dict, list)):
            text = json.dumps(body, ensure_ascii=False)
            body = {"type": type(body).__name__, "len": len(body), "bytes": len(text), "mentions_model_library": "model_library" in text, "head": text[:500]}
        report["checks"][key] = {"status": r.status_code, "body": body}

    # --- static service worker from live server ---
    sw = client.get("/sw.js")
    disk_sw = ROOT / "src" / "residential_design" / "web" / "sw.js"
    report["checks"]["sw"] = {
        "status": sw.status_code,
        "content_type": sw.headers.get("content-type"),
        "cache_control": sw.headers.get("cache-control"),
        "service_worker_allowed": sw.headers.get("service-worker-allowed"),
        "bytes": len(sw.content),
        "sha256": hashlib.sha256(sw.content).hexdigest(),
        "matches_disk": hashlib.sha256(sw.content).hexdigest() == hashlib.sha256(disk_sw.read_bytes()).hexdigest(),
        "cache_names": sorted(set(re.findall(r"rd-[a-z0-9-]+", sw.text))),
        "has_skip_waiting": "skipWaiting" in sw.text,
        "has_clients_claim": "clients.claim" in sw.text,
    }

    # --- static shell availability (v0.4.0 assets) ---
    for path in ("/", "/plugins", "/assets/workbench.js", "/assets/vendor/GLTFLoader.js", "/assets/assets/models/modern_arm_chair_01/modern_arm_chair_01_1k.gltf"):
        r = client.get(path)
        report["checks"].setdefault("static", {})[path] = {"status": r.status_code, "bytes": len(r.content), "content_type": r.headers.get("content-type", "").split(";")[0]}

report["problems"] = problems
(OUT / "api_probe.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=1))
