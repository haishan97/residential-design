"""QA scratch: furniture vs wall-solid / door-approach conflicts on baseline preview."""
import json
import math
from pathlib import Path

from shapely.geometry import Polygon

d = json.loads((Path(__file__).resolve().parent.parent / "evidence" / "preview_baseline.json").read_text(encoding="utf-8"))
walls = d["construction"]["walls"]
assets = d["render"]["assets"]


def asset_poly(a):
    cx, cy = a["position"]["x_mm"], a["position"]["y_mm"]
    w, dep = a["width_mm"], a["depth_mm"]
    ang = math.radians(a.get("rotation_deg", 0) % 360)
    c, s = math.cos(ang), math.sin(ang)
    pts = []
    for lx, ly in ((w / 2, dep / 2), (-w / 2, dep / 2), (-w / 2, -dep / 2), (w / 2, -dep / 2)):
        pts.append((cx + lx * c - ly * s, cy + lx * s + ly * c))
    return Polygon(pts)


def wall_poly(w):
    ax, ay = w["start"]["x_mm"], w["start"]["y_mm"]
    bx, by = w["end"]["x_mm"], w["end"]["y_mm"]
    L = math.hypot(bx - ax, by - ay)
    ux, uy = (bx - ax) / L, (by - ay) / L
    nx, ny = -uy, ux
    half = w["width_mm"] / 2
    s0 = float(w.get("trim_start_mm") or 0)
    s1 = L - float(w.get("trim_end_mm") or 0)
    pts = []
    for sdist, t in ((s0, half), (s1, half), (s1, -half), (s0, -half)):
        pts.append((ax + ux * sdist + nx * t, ay + uy * sdist + ny * t))
    return Polygon(pts)


def is_floor(a):
    if a["category"] in {"tv"}:
        return False
    return not (a["category"] == "ac" and a["height_mm"] <= 500)


print("== asset footprint vs wall solid (intersection area mm^2)")
for a in assets:
    if not is_floor(a):
        print(f"  [wall-hung, skipped] {a['id']} ({a['category']})")
        continue
    ap = asset_poly(a)
    for w in walls:
        wp = wall_poly(w)
        inter = ap.intersection(wp)
        if not inter.is_empty and inter.area > 1:
            # penetration depth estimate: bbox overlap min dimension
            minx, miny, maxx, maxy = inter.bounds
            print(f"  {a['id']:32} ({a['category']:9}) x {w['id']:7} area={inter.area:9.0f} bbox_overlap={maxx-minx:.0f}x{maxy-miny:.0f}")

print("\n== asset footprint outside building footprint")
W, H = d["width_mm"], d["height_mm"]
for a in assets:
    ap = asset_poly(a)
    minx, miny, maxx, maxy = ap.bounds
    if minx < 0 or miny < 0 or maxx > W or maxy > H:
        print(f"  {a['id']:32} bounds=({minx:.0f},{miny:.0f},{maxx:.0f},{maxy:.0f}) outside 0..{W}/0..{H}")

print("\n== door approach zones (both sides, depth=opening width) vs floor assets")
wmap = {w["id"]: w for w in walls}
for o in d["construction"]["openings"]:
    if o["kind"] != "door":
        continue
    w = wmap[o["host_wall_id"]]
    ax, ay = w["start"]["x_mm"], w["start"]["y_mm"]
    bx, by = w["end"]["x_mm"], w["end"]["y_mm"]
    L = math.hypot(bx - ax, by - ay)
    ux, uy = (bx - ax) / L, (by - ay) / L
    nx, ny = -uy, ux
    centre = (o["position"]["x_mm"] - ax) * ux + (o["position"]["y_mm"] - ay) * uy
    width = o["width_mm"]
    depth = width
    half_t = w["width_mm"] / 2
    for side in (1, -1):
        # zone from wall face outward depth on this side
        pts = []
        for sdist, t in (
            (centre - width / 2, side * half_t),
            (centre + width / 2, side * half_t),
            (centre + width / 2, side * (half_t + depth)),
            (centre - width / 2, side * (half_t + depth)),
        ):
            pts.append((ax + ux * sdist + nx * t, ay + uy * sdist + ny * t))
        zone = Polygon(pts)
        for a in assets:
            if not is_floor(a):
                continue
            ap = asset_poly(a)
            inter = ap.intersection(zone)
            if not inter.is_empty and inter.area > 100:
                minx, miny, maxx, maxy = inter.bounds
                print(f"  door {o['id']:15} side={side:+d} ({'positive normal' if side>0 else 'negative normal'}) blocked by {a['id']:30} ({a['category']:8}) overlap area={inter.area:8.0f} bbox={maxx-minx:.0f}x{maxy-miny:.0f}")
