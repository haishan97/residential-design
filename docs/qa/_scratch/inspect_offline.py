"""QA scratch: inspect offline previews from current preview.py (not a deliverable)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import qa_smoke as qa  # noqa: E402
from residential_design.catalog import load_asset_catalog  # noqa: E402
from residential_design.models import ProjectContext, ProjectSpec  # noqa: E402
from residential_design.preview import build_preview  # noqa: E402

out = Path(__file__).resolve().parent.parent / "evidence"
catalog = load_asset_catalog()
for area, baths in ((90, 1), (128, 2), (160, 3)):
    spec = ProjectSpec(source_text=f"{area}平方米新房", project_context=ProjectContext(area_min_m2=area, area_max_m2=area, bathroom_count=baths))
    preview = build_preview(spec)
    payload = preview.model_dump(mode="json")
    (out / f"offline_{area}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n================ {area}m2 / {baths} baths ================")
    c = payload["construction"]
    print("width,height", payload["width_mm"], payload["height_mm"], "rooms", len(c["rooms"]), "walls", len(c["walls"]), "openings", len(c["openings"]), "assets", len(payload["render"]["assets"]), "cameras", len(payload["render"]["camera_views"]))
    print("wall kinds", {k: sum(1 for w in c["walls"] if w["kind"] == k) for k in {w["kind"] for w in c["walls"]}})
    print("wall widths", sorted({w["width_mm"] for w in c["walls"]}))
    wa = c.get("wall_audit")
    print("wall_audit:")
    print(json.dumps(wa, ensure_ascii=False, indent=1)[:3500])
    wt = payload["render"].get("wall_topology")
    print("wall_topology:")
    print(json.dumps(wt, ensure_ascii=False, indent=1)[:2500])
    print("walls:")
    for w in c["walls"]:
        print(" ", {k: w.get(k) for k in ("id", "kind", "width_mm", "is_exterior", "thickness_mm", "trim_start_mm", "trim_end_mm", "run_id", "renderable")}, (w["start"]["x_mm"], w["start"]["y_mm"]), "->", (w["end"]["x_mm"], w["end"]["y_mm"]))
    print("rooms:")
    for r in c["rooms"]:
        xs = [p["x_mm"] for p in r["boundary"]]
        ys = [p["y_mm"] for p in r["boundary"]]
        print(" ", r["id"], r["name"], r["type"], (min(xs), min(ys), max(xs), max(ys)))
    print("openings:")
    for o in c["openings"]:
        print(" ", o["id"], o["kind"], o["position"], o["rotation_deg"], "host", o.get("host_wall_id"), o["width_mm"], o["validation_status"], o.get("validation_issues"))
    print("assets:")
    for a in payload["render"]["assets"]:
        print(" ", a["id"], a["catalog_id"], a["category"], a["material_id"], a["position"], a["width_mm"], a["depth_mm"], a["height_mm"], "rot", a["rotation_deg"], "room", a.get("room_name"))
    print("cameras:")
    for cam in payload["render"]["camera_views"]:
        print(" ", cam["id"], cam["label"], cam["position"], "->", cam["target"])
    clearance = qa.analyze_furniture_clearance(payload)
    print("FURNITURE CLEARANCE:", json.dumps(clearance, ensure_ascii=False, indent=1))
    metrics = {}
    checks = qa.audit_preview(payload, catalog, metrics)
    print("FAILED CHECKS:")
    for ch in checks:
        if ch.status != "PASS":
            print(f"  {ch.status} {ch.name}: {ch.detail}")
