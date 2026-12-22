"""QA scratch: confirm opening conflicts, exterior classification, palette stats on baseline."""
import colorsys
import json
import math
from pathlib import Path

from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

d = json.loads((Path(__file__).resolve().parent.parent / "evidence" / "preview_baseline.json").read_text(encoding="utf-8"))
c = d["construction"]
walls = {w["id"]: w for w in c["walls"]}

# --- opening intervals
print("== openings on host walls")
for o in c["openings"]:
    w = walls[o["host_wall_id"]]
    dx, dy = w["end"]["x_mm"] - w["start"]["x_mm"], w["end"]["y_mm"] - w["start"]["y_mm"]
    length = math.hypot(dx, dy)
    ux, uy = dx / length, dy / length
    axis = (-o["rotation_deg"]) % 180
    ar = math.radians(axis)
    ax, ay = math.cos(ar), math.sin(ar)
    parallel = abs(ax * ux + ay * uy)
    px, py = o["position"]["x_mm"] - w["start"]["x_mm"], o["position"]["y_mm"] - w["start"]["y_mm"]
    center = px * ux + py * uy
    perp = abs(-px * uy + py * ux)
    lo, hi = center - o["width_mm"] / 2, center + o["width_mm"] / 2
    print(f'{o["id"]:14} host={w["id"]:7} len={length:7.0f} parallel={parallel:.3f} perp={perp:.1f} center={center:7.1f} interval=[{lo:7.1f},{hi:7.1f}] margin L={lo:7.1f} R={length-hi:7.1f} status={o["validation_status"]}')
by_host = {}
for o in c["openings"]:
    by_host.setdefault(o["host_wall_id"], []).append(o)
for hid, ops in by_host.items():
    for i in range(len(ops)):
        for j in range(i + 1, len(ops)):
            a, b = ops[i], ops[j]
            w = walls[hid]
            length = math.hypot(w["end"]["x_mm"] - w["start"]["x_mm"], w["end"]["y_mm"] - w["start"]["y_mm"])
            ux, uy = (w["end"]["x_mm"] - w["start"]["x_mm"]) / length, (w["end"]["y_mm"] - w["start"]["y_mm"]) / length
            ca = (a["position"]["x_mm"] - w["start"]["x_mm"]) * ux + (a["position"]["y_mm"] - w["start"]["y_mm"]) * uy
            cb = (b["position"]["x_mm"] - w["start"]["x_mm"]) * ux + (b["position"]["y_mm"] - w["start"]["y_mm"]) * uy
            gap = abs(cb - ca) - (a["width_mm"] + b["width_mm"]) / 2
            print(f"  same-host pair {a['id']} vs {b['id']}: centre distance={abs(cb-ca):.0f} clear gap={gap:.0f} mm")

# --- exterior classification via room union
polys = [Polygon([(p["x_mm"], p["y_mm"]) for p in r["boundary"]]) for r in c["rooms"]]
union = unary_union(polys)
print("\n== rooms union area", union.area / 1e6, "m2; sum", sum(p.area for p in polys) / 1e6, "footprint", d["width_mm"] * d["height_mm"] / 1e6)
for i in range(len(polys)):
    for j in range(i + 1, len(polys)):
        inter = polys[i].intersection(polys[j]).area
        if inter > 1:
            print("  room overlap", c["rooms"][i]["id"], c["rooms"][j]["id"], inter)
ext, intr, stray = [], [], []
for w in c["walls"]:
    sx, sy, ex, ey = w["start"]["x_mm"], w["start"]["y_mm"], w["end"]["x_mm"], w["end"]["y_mm"]
    mx, my = (sx + ex) / 2, (sy + ey) / 2
    dx, dy = ex - sx, ey - sy
    L = math.hypot(dx, dy)
    nx, ny = -dy / L, dx / L
    eps = 5.0
    side_a = union.contains(Point(mx + nx * eps, my + ny * eps))
    side_b = union.contains(Point(mx - nx * eps, my - ny * eps))
    if side_a and side_b:
        intr.append(w["id"])
    elif side_a != side_b:
        ext.append(w["id"])
    else:
        stray.append(w["id"])
print("geometric exterior:", len(ext), ext)
print("geometric interior:", len(intr), intr)
print("stray:", stray)

# --- palette stats
cat = json.loads(Path("src/residential_design/data/asset_catalog.json").read_text(encoding="utf-8"))
print("\n== palette HSV")
for m in cat["materials"]:
    h = m["base_color"].lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    hh, s, v = colorsys.rgb_to_hsv(r, g, b)
    print(f'{m["id"]:22} {m["base_color"]} H={hh*360:5.1f} S={s:.3f} V={v:.3f} rough={m.get("roughness")} metal={m.get("metallic")}')
