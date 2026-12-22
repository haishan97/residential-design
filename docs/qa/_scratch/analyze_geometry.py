"""QA scratch: analyze wall topology + assets of a preview JSON (not a deliverable)."""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "evidence" / "preview_baseline.json"
d = json.loads(path.read_text(encoding="utf-8"))
c = d["construction"]
walls = c["walls"]
print("rooms", len(c["rooms"]), "walls", len(walls), "openings", len(c["openings"]))
print("wall kinds", Counter(w["kind"] for w in walls))
print("wall keys", sorted({k for w in walls for k in w}))


def key(w):
    a = (w["start"]["x_mm"], w["start"]["y_mm"])
    b = (w["end"]["x_mm"], w["end"]["y_mm"])
    return tuple(sorted((a, b)))


zero = []
for w in walls:
    a = (w["start"]["x_mm"], w["start"]["y_mm"])
    b = (w["end"]["x_mm"], w["end"]["y_mm"])
    length = ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
    orient = "H" if a[1] == b[1] else ("V" if a[0] == b[0] else "D")
    print(f'{w["id"]:>8} {w["kind"]:>10} {orient} {a} -> {b} len={length:.0f} w={w.get("width_mm")} renderable={w.get("renderable")}')
    if length <= 0:
        zero.append(w["id"])
print("zero-length:", zero)

keys = Counter(key(w) for w in walls)
dups = [k for k, n in keys.items() if n > 1]
print("exact duplicates:", len(dups))
for k in dups:
    print("  dup", k, [w["id"] for w in walls if key(w) == k])

# collinear overlap (including containment) between distinct keys
overlaps = []
for i in range(len(walls)):
    for j in range(i + 1, len(walls)):
        w1, w2 = walls[i], walls[j]
        if key(w1) == key(w2):
            continue
        a1 = (w1["start"]["x_mm"], w1["start"]["y_mm"])
        b1 = (w1["end"]["x_mm"], w1["end"]["y_mm"])
        a2 = (w2["start"]["x_mm"], w2["start"]["y_mm"])
        b2 = (w2["end"]["x_mm"], w2["end"]["y_mm"])
        # axis aligned only
        if a1[1] == b1[1] and a2[1] == b2[1] and a1[1] == a2[1]:
            lo = max(min(a1[0], b1[0]), min(a2[0], b2[0]))
            hi = min(max(a1[0], b1[0]), max(a2[0], b2[0]))
            if hi > lo:
                overlaps.append((w1["id"], w2["id"], "H", lo, hi, hi - lo))
        elif a1[0] == b1[0] and a2[0] == b2[0] and a1[0] == a2[0]:
            lo = max(min(a1[1], b1[1]), min(a2[1], b2[1]))
            hi = min(max(a1[1], b1[1]), max(a2[1], b2[1]))
            if hi > lo:
                overlaps.append((w1["id"], w2["id"], "V", lo, hi, hi - lo))
print("collinear overlaps:", len(overlaps))
for o in overlaps:
    print("  overlap", o)

# T-junction: endpoint of one wall strictly inside another collinear? or perpendicular endpoint touching interior
t_touch = []
for i in range(len(walls)):
    for j in range(len(walls)):
        if i == j:
            continue
        w1, w2 = walls[i], walls[j]
        a1 = (w1["start"]["x_mm"], w1["start"]["y_mm"])
        b1 = (w1["end"]["x_mm"], w1["end"]["y_mm"])
        a2 = (w2["start"]["x_mm"], w2["start"]["y_mm"])
        b2 = (w2["end"]["x_mm"], w2["end"]["y_mm"])
        if a1[1] == b1[1] and a2[0] == b2[0]:
            # w1 horizontal, w2 vertical: does w2 end on w1 interior?
            if a1[0] < a2[0] < b1[0] or b1[0] < a2[0] < a1[0]:
                ylo, yhi = sorted((a2[1], b2[1]))
                if ylo <= a1[1] <= yhi:
                    t_touch.append((w2["id"], w1["id"], a2))
print("T-touch (vertical end on horizontal interior):", len(t_touch))
for t in t_touch[:30]:
    print("  T", t)

print("\n--- rooms")
for r in c["rooms"]:
    xs = [p["x_mm"] for p in r["boundary"]]
    ys = [p["y_mm"] for p in r["boundary"]]
    print(r["id"], r["name"], r["type"], (min(xs), min(ys), max(xs), max(ys)))

print("\n--- openings")
for o in c["openings"]:
    print(o["id"], o["kind"], o["position"], o["rotation_deg"], "host=", o.get("host_wall_id"), o.get("validation_status"), o.get("validation_issues"))

r = d["render"]
print("\n--- render keys", sorted(r.keys()))
print("assets", len(r["assets"]), "cameras", len(r["camera_views"]), "ceiling", len(r["ceiling_zones"]), "lights", len(r["light_fixtures"]), "materials", len(r["material_ids"]))
for a in r["assets"]:
    print(" ", a["id"], a["catalog_id"], a["category"], a["material_id"], a["position"], a["width_mm"], a["depth_mm"], a["height_mm"], "rot", a["rotation_deg"], a.get("room_name"))
print("material_ids", r["material_ids"])
for cv in r["camera_views"]:
    print(" cam", cv)
print("mep points", len(d["mep"]["points"]), "routes", len(d["mep"]["routes"]))
print("top-level keys", sorted(d.keys()))
