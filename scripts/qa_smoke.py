#!/usr/bin/env python3
"""Read-only HTTP release smoke for Residential Design.

Usage (PowerShell)::

    .venv\\Scripts\\python.exe scripts/qa_smoke.py `
        --base-url http://127.0.0.1:8001 `
        --project-id prj_9f752736e5e24a74ac7bf25fb2e179e7 `
        --save-preview docs/qa/evidence/preview_final.json `
        --json-out docs/qa/evidence/smoke_final.json

The script only issues ``GET`` requests. It never creates, edits or deletes
projects, overlays, renders or any other server-side state.

What it checks
--------------
* API: ``/health``, ``/v1/system/agent``, ``/v1/projects``, ``/v1/catalog/assets``
  and the selected project's ``/preview``.
* Geometry: wall count, zero-length walls, exact duplicates, collinear overlaps,
  proper crossings, graph connectivity, exterior/interior classification
  (compatible with an optional ``topology_audit`` block), rooms, openings and
  door/window clearance on a shared host wall.
* Interior: catalog ids/materials, professional (non-cartoonish) HSV palette,
  asset catalog references and dimensions, camera count/height/sightline and
  whether each human view is anchored to the furniture its label promises.
* Web shell: ``/`` and ``/plugins`` return 200 with the key DOM ids, and every
  locally referenced static asset answers 200.

Exit code: ``0`` when every check is PASS (WARN allowed), ``1`` otherwise.
The pure ``audit_*`` functions are reused by ``tests/test_release_quality.py``
so the HTTP smoke and the offline release gate apply identical rules.
"""
from __future__ import annotations

import argparse
import colorsys
import json
import math
import posixpath
import re
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

DEFAULT_BASE_URL = "http://127.0.0.1:8001"
USER_AGENT = "residential-design-qa-smoke/1.0 (read-only)"

# ---------------------------------------------------------------------------
# Release thresholds (single source of truth for smoke + pytest gate)
# ---------------------------------------------------------------------------
MAX_SATURATION = 0.72  # HSV saturation ceiling for a calm, professional palette
MIN_VALUE = 0.06
MAX_VALUE = 0.97
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

ROOM_COUNT_RANGE = (3, 24)
WALL_COUNT_RANGE = (4, 400)
OPENING_COUNT_RANGE = (4, 120)
ASSET_COUNT_RANGE = (6, 200)
CAMERA_COUNT_RANGE = (4, 24)
MIN_HUMAN_CAMERAS = 3
WALL_WIDTH_RANGE_MM = (50.0, 600.0)
EXTERIOR_MIN_COUNT = 4
INTERIOR_MIN_COUNT = 1
OPENING_MIN_CLEARANCE_MM = 100.0
CAMERA_MIN_WALL_CLEARANCE_MM = 100.0
CAMERA_EYE_HEIGHT_MM = (1400.0, 1800.0)
ROOM_OVERLAP_TOLERANCE_MM2 = 1000.0
ROOM_MIN_AREA_MM2 = 200_000.0
ROOM_COVERAGE_RANGE = (0.50, 1.02)
SIGHTLINE_ENDPOINT_TOLERANCE_MM = 50.0
CAMERA_TARGET_ANCHOR_TOLERANCE_MM = 120.0
WALL_PENETRATION_TOLERANCE_MM = 25.0  # floor furniture may touch, not sink into, a wall
DOOR_BLOCK_AREA_MM2 = 20_000.0  # 0.02 m² inside a door approach zone = blocking
DOOR_MINOR_AREA_MM2 = 500.0  # smaller intrusions are reported as WARN
WALL_HUNG_CATEGORIES = {"tv"}

EXTERIOR_KINDS = {"exterior", "external", "outer", "facade", "外墙", "承重外墙"}
INTERIOR_KINDS = {
    "interior",
    "inner",
    "partition",
    "internal",
    "partition_wall",
    "non_load_bearing",
    "内墙",
    "隔墙",
    "隔墙板",
}

REQUIRED_INDEX_IDS = (
    "new-project",
    "project-list",
    "project-title",
    "project-status",
    "open-import",
    "open-export",
    "open-settings",
    "workflow-panel",
    "composer",
    "message-input",
    "cad-workspace",
    "cad-stage",
    "drawing",
    "mep-legend",
    "blender-workspace",
    "blender-canvas",
    "blender-stage",
    "render-gallery",
    "close-render-gallery",
    "scene-outliner",
    "asset-library",
    "settings-dialog",
    "settings-agent",
    "agent-info",
    "agent-probe",
    "custom-rule-form",
    "toast-stack",
)
REQUIRED_PLUGIN_IDS = (
    "api-status",
    "plugin-list",
    "plugin-count",
    "license-total",
    "check-update",
    "plugin-name",
    "form-panel",
    "result-panel",
    "run-plan",
    "run-image",
    "run-product",
    "run-assets",
    "retry-run",
    "submit-answers",
    "open-library",
    "toast",
)
REQUIRED_STATIC_PATHS = (
    "/assets/app.js",
    "/assets/styles.css",
    "/assets/workbench.js",
    "/assets/vendor/three.module.js",
    "/assets/vendor/three.core.min.js",
    "/assets/vendor/OrbitControls.js",
    "/assets/vendor/lucide.min.js",
    "/assets/manifest.webmanifest",
    "/assets/icons/icon.svg",
    "/sw.js",
    "/plugins",
)

TOPOLOGY_BAD_KEY_RE = re.compile(
    r"(duplicate|overlap|collinear|conflict|zero_length|degenerate|dangling)", re.I
)
TOPOLOGY_EXEMPT_KEY_RE = re.compile(
    r"(resolved|fixed|repaired|removed|merged|split|expected|tolerat|untrimmed|raw_|before|original|nominal|gross|source|deduplicat)",
    re.I,
)
TOPOLOGY_OK_KEY_RE = re.compile(r"^(ok|passed|valid|clean|is_valid|healthy)$", re.I)


# ---------------------------------------------------------------------------
# Result model
# ---------------------------------------------------------------------------
@dataclass
class Check:
    section: str
    name: str
    status: str  # PASS | FAIL | WARN
    detail: str = ""


def _add(
    checks: list[Check],
    section: str,
    name: str,
    ok: bool,
    detail: str = "",
    *,
    warn: bool = False,
) -> Check:
    status = "PASS" if ok else ("WARN" if warn else "FAIL")
    check = Check(section=section, name=name, status=status, detail=detail)
    checks.append(check)
    return check


def summarize(checks: list[Check]) -> dict[str, Any]:
    counts = Counter(check.status for check in checks)
    failed = [check.name for check in checks if check.status == "FAIL"]
    warned = [check.name for check in checks if check.status == "WARN"]
    return {
        "total": len(checks),
        "passed": counts.get("PASS", 0),
        "failed": counts.get("FAIL", 0),
        "warned": counts.get("WARN", 0),
        "ok": not failed,
        "failed_checks": failed,
        "warned_checks": warned,
    }


# ---------------------------------------------------------------------------
# Colour helpers
# ---------------------------------------------------------------------------
def hex_to_rgb(hex_color: str) -> tuple[float, float, float]:
    if not isinstance(hex_color, str) or not HEX_COLOR_RE.match(hex_color):
        raise ValueError(f"invalid hex colour: {hex_color!r}")
    raw = hex_color.lstrip("#")
    return tuple(int(raw[index : index + 2], 16) / 255 for index in (0, 2, 4))  # type: ignore[return-value]


def hex_hsv(hex_color: str) -> tuple[float, float, float]:
    red, green, blue = hex_to_rgb(hex_color)
    hue, saturation, value = colorsys.rgb_to_hsv(red, green, blue)
    return hue * 360.0, saturation, value


def linear_rgb_to_hex(rgb: tuple[float, float, float] | list[float]) -> str:
    """Convert Blender linear RGB floats (0..1) to an sRGB hex string."""

    def encode(channel: float) -> int:
        channel = max(0.0, min(1.0, float(channel)))
        srgb = channel * 12.92 if channel <= 0.0031308 else 1.055 * channel ** (1 / 2.4) - 0.055
        return round(max(0.0, min(1.0, srgb)) * 255)

    red, green, blue = (encode(value) for value in rgb[:3])
    return f"#{red:02x}{green:02x}{blue:02x}"


def palette_verdict(hex_color: str) -> tuple[bool, str]:
    """Return (professional?, reason) for a colour.

    Cartoon / toy-like materials are bright *and* saturated. A calm residential
    palette keeps HSV saturation at or below 0.72 and avoids near-black / pure
    white extremes. Warm woods and terracotta leathers (S≈0.55–0.66) pass.
    """

    if not isinstance(hex_color, str) or not HEX_COLOR_RE.match(hex_color):
        return False, f"非法色值 {hex_color!r}"
    _, saturation, value = hex_hsv(hex_color)
    if saturation > MAX_SATURATION:
        return False, f"饱和度过高 S={saturation:.3f}>{MAX_SATURATION} ({hex_color})"
    if not MIN_VALUE <= value <= MAX_VALUE:
        return False, f"明度越界 V={value:.3f} 不在 [{MIN_VALUE},{MAX_VALUE}] ({hex_color})"
    return True, f"S={saturation:.3f} V={value:.3f}"


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------
def _xy(point: dict[str, Any]) -> tuple[float, float]:
    return float(point["x_mm"]), float(point["y_mm"])


def _round_point(x: float, y: float) -> tuple[float, float]:
    return round(x, 3), round(y, 3)


def analyze_walls(walls: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministic wall topology audit computed from raw segments."""

    segments: list[tuple[str, float, float, float, float]] = []
    for index, wall in enumerate(walls):
        ax, ay = _xy(wall["start"])
        bx, by = _xy(wall["end"])
        segments.append((str(wall.get("id") or f"wall@{index}"), ax, ay, bx, by))

    zero_length: list[str] = []
    endpoint_groups: dict[tuple[tuple[float, float], tuple[float, float]], list[str]] = defaultdict(list)
    lengths: dict[str, float] = {}
    for wall_id, ax, ay, bx, by in segments:
        length = math.hypot(bx - ax, by - ay)
        lengths[wall_id] = length
        if length <= 1e-6:
            zero_length.append(wall_id)
        key = tuple(sorted((_round_point(ax, ay), _round_point(bx, by))))
        endpoint_groups[key].append(wall_id)
    duplicates = [ids for ids in endpoint_groups.values() if len(ids) > 1]

    overlaps: list[dict[str, Any]] = []
    crossings: list[dict[str, str]] = []
    count = len(segments)
    for i in range(count):
        id1, ax, ay, bx, by = segments[i]
        d1x, d1y = bx - ax, by - ay
        len1 = math.hypot(d1x, d1y)
        if len1 <= 1e-9:
            continue
        for j in range(i + 1, count):
            id2, cx, cy, dx, dy = segments[j]
            d2x, d2y = dx - cx, dy - cy
            len2 = math.hypot(d2x, d2y)
            if len2 <= 1e-9:
                continue
            cross = d1x * d2y - d1y * d2x
            if abs(cross) <= 1e-9 * len1 * len2:
                # Parallel: collinear only when the offset from line 1 is zero.
                if abs((cx - ax) * d1y - (cy - ay) * d1x) > 1e-6 * len1:
                    continue
                key1 = tuple(sorted((_round_point(ax, ay), _round_point(bx, by))))
                key2 = tuple(sorted((_round_point(cx, cy), _round_point(dx, dy))))
                if key1 == key2:
                    continue  # exact duplicate, already reported above
                denom = d1x * d1x + d1y * d1y
                t2 = ((bx - ax) * d1x + (by - ay) * d1y) / denom
                t3 = ((cx - ax) * d1x + (cy - ay) * d1y) / denom
                t4 = ((dx - ax) * d1x + (dy - ay) * d1y) / denom
                low = max(min(0.0, t2), min(t3, t4))
                high = min(max(0.0, t2), max(t3, t4))
                if high - low > 1e-9:
                    overlaps.append(
                        {"a": id1, "b": id2, "overlap_mm": round((high - low) * len1, 1)}
                    )
            else:
                o1 = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
                o2 = (bx - ax) * (dy - ay) - (by - ay) * (dx - ax)
                o3 = (dx - cx) * (ay - cy) - (dy - cy) * (ax - cx)
                o4 = (dx - cx) * (by - cy) - (dy - cy) * (bx - cx)
                if o1 * o2 < -1e-9 and o3 * o4 < -1e-9:
                    crossings.append({"a": id1, "b": id2})

    # Graph connectivity: every wall endpoint must join at least two walls.
    adjacency: dict[tuple[float, float], set[tuple[float, float]]] = defaultdict(set)
    for _, ax, ay, bx, by in segments:
        a = (round(ax, 1), round(ay, 1))
        b = (round(bx, 1), round(by, 1))
        if a == b:
            continue
        adjacency[a].add(b)
        adjacency[b].add(a)
    seen: set[tuple[float, float]] = set()
    components = 0
    for node in adjacency:
        if node in seen:
            continue
        components += 1
        stack = [node]
        seen.add(node)
        while stack:
            current = stack.pop()
            for neighbour in adjacency[current]:
                if neighbour not in seen:
                    seen.add(neighbour)
                    stack.append(neighbour)
    dangling = [
        f"({node[0]:g},{node[1]:g})" for node in sorted(adjacency) if len(adjacency[node]) < 2
    ]

    return {
        "count": count,
        "zero_length": zero_length,
        "duplicates": duplicates,
        "overlaps": overlaps,
        "crossings": crossings,
        "components": components,
        "nodes": len(adjacency),
        "dangling": dangling,
        "lengths": lengths,
        "min_length_mm": min(lengths.values()) if lengths else 0.0,
        "max_length_mm": max(lengths.values()) if lengths else 0.0,
    }


def room_polygons(rooms: list[dict[str, Any]]) -> list[tuple[str, Polygon]]:
    polygons: list[tuple[str, Polygon]] = []
    for index, room in enumerate(rooms):
        points = [_xy(point) for point in room.get("boundary") or []]
        if len(points) < 3:
            continue
        polygon = Polygon(points)
        if not polygon.is_valid:
            polygon = polygon.buffer(0)
        polygons.append((str(room.get("id") or f"room@{index}"), polygon))
    return polygons


def geometric_wall_roles(
    rooms: list[dict[str, Any]], walls: list[dict[str, Any]]
) -> dict[str, str]:
    """Classify each wall as exterior / interior / stray from the room union."""

    polygons = [polygon for _, polygon in room_polygons(rooms) if not polygon.is_empty]
    union = unary_union(polygons) if polygons else Polygon()
    roles: dict[str, str] = {}
    for index, wall in enumerate(walls):
        wall_id = str(wall.get("id") or f"wall@{index}")
        ax, ay = _xy(wall["start"])
        bx, by = _xy(wall["end"])
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        if length <= 1e-9:
            roles[wall_id] = "zero_length"
            continue
        mid_x, mid_y = (ax + bx) / 2, (ay + by) / 2
        normal_x, normal_y = -dy / length, dx / length
        epsilon = 5.0
        side_a = union.contains(Point(mid_x + normal_x * epsilon, mid_y + normal_y * epsilon))
        side_b = union.contains(Point(mid_x - normal_x * epsilon, mid_y - normal_y * epsilon))
        if side_a and side_b:
            roles[wall_id] = "interior"
        elif side_a != side_b:
            roles[wall_id] = "exterior"
        else:
            roles[wall_id] = "stray"
    return roles


def wall_kind_role(kind: object) -> str | None:
    text = str(kind or "").strip().lower()
    if not text:
        return None
    if text in EXTERIOR_KINDS or any(token in text for token in ("exterior", "external", "outer", "facade", "外墙")):
        return "exterior"
    if text in INTERIOR_KINDS or any(token in text for token in ("interior", "inner", "partition", "internal", "内墙", "隔墙")):
        return "interior"
    return None


def point_segment_distance(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx, dy = bx - ax, by - ay
    length_sq = dx * dx + dy * dy
    if length_sq == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length_sq))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def opening_interval(opening: dict[str, Any], wall: dict[str, Any]) -> dict[str, float]:
    """Project an opening onto its host wall: centre offset, perpendicular error, interval."""

    ax, ay = _xy(wall["start"])
    bx, by = _xy(wall["end"])
    length = math.hypot(bx - ax, by - ay)
    ux, uy = (bx - ax) / length, (by - ay) / length
    px, py = _xy(opening["position"])
    rx, ry = px - ax, py - ay
    centre = rx * ux + ry * uy
    perpendicular = abs(-rx * uy + ry * ux)
    rotation = float(opening.get("rotation_deg") or 0)
    axis = math.radians((-rotation) % 180)
    alignment = abs(math.cos(axis) * ux + math.sin(axis) * uy)
    half = float(opening["width_mm"]) / 2
    return {
        "length": length,
        "centre": centre,
        "perpendicular": perpendicular,
        "alignment": alignment,
        "low": centre - half,
        "high": centre + half,
    }


# ---------------------------------------------------------------------------
# Furniture clearance: footprints vs wall solids and door approach zones
# ---------------------------------------------------------------------------
def is_floor_furniture(asset: dict[str, Any]) -> bool:
    """Mirror preview.is_floor_asset: TV and wall-split AC hang above the floor."""

    category = str(asset.get("category") or "")
    if category in WALL_HUNG_CATEGORIES:
        return False
    return not (category == "ac" and float(asset.get("height_mm") or 0) <= 500)


def asset_footprint_polygon(asset: dict[str, Any]) -> Polygon:
    """Oriented footprint rectangle of a rotated asset, in plan millimetres."""

    cx, cy = _xy(asset["position"])
    half_w = float(asset["width_mm"]) / 2
    half_d = float(asset["depth_mm"]) / 2
    angle = math.radians(float(asset.get("rotation_deg") or 0) % 360)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    corners = [
        (half_w, half_d),
        (-half_w, half_d),
        (-half_w, -half_d),
        (half_w, -half_d),
    ]
    return Polygon([(cx + lx * cos_a - ly * sin_a, cy + lx * sin_a + ly * cos_a) for lx, ly in corners])


def wall_solid_polygon(wall: dict[str, Any]) -> Polygon | None:
    """Extruded wall body: centreline ± width/2, honouring trim_start/trim_end_mm."""

    ax, ay = _xy(wall["start"])
    bx, by = _xy(wall["end"])
    length = math.hypot(bx - ax, by - ay)
    if length <= 1e-9:
        return None
    ux, uy = (bx - ax) / length, (by - ay) / length
    nx, ny = -uy, ux
    half = float(wall.get("width_mm") or 0) / 2
    start_offset = float(wall.get("trim_start_mm") or 0)
    end_offset = length - float(wall.get("trim_end_mm") or 0)
    if end_offset - start_offset <= 1e-6 or half <= 0:
        return None
    corners = []
    for along, across in (
        (start_offset, half),
        (end_offset, half),
        (end_offset, -half),
        (start_offset, -half),
    ):
        corners.append((ax + ux * along + nx * across, ay + uy * along + ny * across))
    return Polygon(corners)


def convex_penetration_depth(first: Polygon, second: Polygon) -> float:
    """Minimum translation needed to separate two convex polygons (SAT, mm)."""

    def axes_of(polygon: Polygon) -> list[tuple[float, float]]:
        coords = list(polygon.exterior.coords)[:-1]
        axes: list[tuple[float, float]] = []
        for index, (x1, y1) in enumerate(coords):
            x2, y2 = coords[(index + 1) % len(coords)]
            ex, ey = x2 - x1, y2 - y1
            length = math.hypot(ex, ey)
            if length > 1e-9:
                axes.append((-ey / length, ex / length))
        return axes

    points_a = list(first.exterior.coords)[:-1]
    points_b = list(second.exterior.coords)[:-1]
    minimum = float("inf")
    for axis_x, axis_y in axes_of(first) + axes_of(second):
        proj_a = [px * axis_x + py * axis_y for px, py in points_a]
        proj_b = [px * axis_x + py * axis_y for px, py in points_b]
        overlap = min(max(proj_a), max(proj_b)) - max(min(proj_a), min(proj_b))
        if overlap <= 0:
            return 0.0
        minimum = min(minimum, overlap)
    return minimum if minimum != float("inf") else 0.0


def door_approach_zone(
    opening: dict[str, Any], wall: dict[str, Any], side: int
) -> Polygon | None:
    """Clear zone on one side of a door: opening width × one leaf depth from the wall face."""

    geometry = opening_interval(opening, wall)
    length = geometry["length"]
    ax, ay = _xy(wall["start"])
    bx, by = _xy(wall["end"])
    ux, uy = (bx - ax) / length, (by - ay) / length
    nx, ny = -uy, ux
    width = float(opening["width_mm"])
    depth = width  # one door-leaf swing / approach square
    half_thickness = float(wall.get("width_mm") or 0) / 2
    low, high = geometry["centre"] - width / 2, geometry["centre"] + width / 2
    inner = side * half_thickness
    outer = side * (half_thickness + depth)
    corners = []
    for along, across in ((low, inner), (high, inner), (high, outer), (low, outer)):
        corners.append((ax + ux * along + nx * across, ay + uy * along + ny * across))
    return Polygon(corners)


def analyze_furniture_clearance(payload: dict[str, Any]) -> dict[str, Any]:
    """Detect floor furniture sunk into wall solids or blocking door approach zones."""

    construction = payload.get("construction") or {}
    render = payload.get("render") or {}
    walls = construction.get("walls") or []
    openings = construction.get("openings") or []
    assets = render.get("assets") or []

    wall_solids: list[tuple[str, Polygon]] = []
    for index, wall in enumerate(walls):
        polygon = wall_solid_polygon(wall)
        if polygon is not None:
            wall_solids.append((str(wall.get("id") or f"wall@{index}"), polygon))

    wall_conflicts: list[dict[str, Any]] = []
    wall_contacts: list[dict[str, Any]] = []
    wall_hung: list[str] = []
    floor_assets: list[tuple[dict[str, Any], Polygon]] = []
    for index, asset in enumerate(assets):
        asset_id = str(asset.get("id") or f"asset@{index}")
        if not is_floor_furniture(asset):
            wall_hung.append(asset_id)
            continue
        footprint = asset_footprint_polygon(asset)
        floor_assets.append((asset, footprint))
        for wall_id, solid in wall_solids:
            intersection = footprint.intersection(solid)
            if intersection.is_empty or intersection.area <= 1.0:
                continue
            depth = convex_penetration_depth(footprint, solid)
            record = {
                "asset": asset_id,
                "category": str(asset.get("category") or ""),
                "wall": wall_id,
                "penetration_mm": round(depth, 1),
                "overlap_area_mm2": round(intersection.area),
            }
            if depth > WALL_PENETRATION_TOLERANCE_MM:
                wall_conflicts.append(record)
            else:
                wall_contacts.append(record)

    door_conflicts: list[dict[str, Any]] = []
    door_minor: list[dict[str, Any]] = []
    walls_by_id = {str(wall.get("id")): wall for wall in walls}
    for opening in openings:
        if opening.get("kind") != "door":
            continue
        opening_id = str(opening.get("id") or "?")
        host_id = str(opening.get("host_wall_id") or "")
        wall = walls_by_id.get(host_id)
        if wall is None:
            continue
        for side in (1, -1):
            zone = door_approach_zone(opening, wall, side)
            if zone is None or not zone.is_valid or zone.area <= 0:
                continue
            for asset, footprint in floor_assets:
                intersection = footprint.intersection(zone)
                if intersection.is_empty or intersection.area <= 1.0:
                    continue
                area = float(intersection.area)
                if area < DOOR_MINOR_AREA_MM2:
                    continue
                record = {
                    "door": opening_id,
                    "host_wall": host_id,
                    "side": side,
                    "asset": str(asset.get("id") or "?"),
                    "category": str(asset.get("category") or ""),
                    "overlap_area_mm2": round(area),
                }
                if area >= DOOR_BLOCK_AREA_MM2:
                    door_conflicts.append(record)
                else:
                    door_minor.append(record)

    return {
        "floor_assets_checked": len(floor_assets),
        "wall_hung_skipped": wall_hung,
        "wall_conflicts": wall_conflicts,
        "wall_contacts_within_tolerance": wall_contacts,
        "door_conflicts": door_conflicts,
        "door_minor_intrusions": door_minor,
    }


def _find_topology_audits(node: Any, path: str = "$", depth: int = 0) -> list[tuple[str, dict[str, Any]]]:
    found: list[tuple[str, dict[str, Any]]] = []
    if depth > 3 or not isinstance(node, dict):
        return found
    for key, value in node.items():
        child_path = f"{path}.{key}"
        if isinstance(value, dict):
            if re.search(r"(topology|audit)", str(key), re.I) and any(
                not isinstance(item, (dict, list)) for item in value.values()
            ):
                found.append((child_path, value))
            else:
                found.extend(_find_topology_audits(value, child_path, depth + 1))
        elif isinstance(value, list) and re.search(r"(topology|audit)", str(key), re.I):
            found.append((child_path, {"issues": value}))
    return found


def audit_topology_fields(
    payload: dict[str, Any], wall_count: int, analysis: dict[str, Any]
) -> list[Check]:
    """Honour an optional topology audit block when the producer exposes one."""

    checks: list[Check] = []
    audits = _find_topology_audits(payload)
    if not audits:
        _add(
            checks,
            "GEOMETRY",
            "topology.audit_fields",
            True,
            "预览未提供 topology audit 字段，采用几何自算结果（重复/重叠/零长度见上）",
        )
        return checks
    construction = payload.get("construction") or {}
    geometric_roles = Counter(
        geometric_wall_roles(construction.get("rooms") or [], construction.get("walls") or []).values()
    )
    opening_total = len(construction.get("openings") or [])
    problems: list[str] = []
    inspected: list[str] = []
    for path, audit in audits:
        inspected.append(path)
        for key, value in audit.items():
            key_text = str(key)
            if isinstance(value, bool):
                if TOPOLOGY_OK_KEY_RE.match(key_text) and not value:
                    problems.append(f"{path}.{key}=false")
            elif isinstance(value, (int, float)):
                if TOPOLOGY_BAD_KEY_RE.search(key_text) and not TOPOLOGY_EXEMPT_KEY_RE.search(key_text) and value > 0:
                    problems.append(f"{path}.{key}={value}")
                if re.search(r"(wall_count|segment_count|walls_total)$", key_text, re.I) and int(value) != wall_count:
                    problems.append(f"{path}.{key}={value} 与 walls={wall_count} 不一致")
                if key_text == "walls_after" and int(value) != wall_count:
                    problems.append(f"{path}.walls_after={value} 与 walls={wall_count} 不一致")
                if key_text == "exterior_walls" and int(value) != geometric_roles.get("exterior", 0):
                    problems.append(f"{path}.exterior_walls={value} 与几何外墙={geometric_roles.get('exterior', 0)} 不一致")
                if key_text == "interior_walls" and int(value) != geometric_roles.get("interior", 0):
                    problems.append(f"{path}.interior_walls={value} 与几何内墙={geometric_roles.get('interior', 0)} 不一致")
            elif isinstance(value, list):
                if (
                    re.search(r"(duplicate|overlap|collinear|conflict|zero_length|issue|error|problem)", key_text, re.I)
                    and not TOPOLOGY_EXEMPT_KEY_RE.search(key_text)
                    and value
                ):
                    problems.append(f"{path}.{key} 非空（{len(value)} 项）")
            elif (
                isinstance(value, str)
                and re.search(r"(status|verdict|result)$", key_text, re.I)
                and value.strip().lower() in {"fail", "failed", "error", "conflict", "unhealthy"}
            ):
                problems.append(f"{path}.{key}={value}")
            elif key_text == "openings" and isinstance(value, dict):
                for list_key in ("conflicts", "missing_host", "outside_render_extent"):
                    if value.get(list_key):
                        problems.append(f"{path}.openings.{list_key} 非空（{len(value[list_key])} 项）")
                if "total" in value and "with_valid_host" in value and value["total"] != value["with_valid_host"]:
                    problems.append(f"{path}.openings 有效宿主 {value['with_valid_host']}/{value['total']}")
                if "total" in value and int(value["total"]) != opening_total:
                    problems.append(f"{path}.openings.total={value['total']} 与 construction.openings={opening_total} 不一致")
            elif key_text == "junction_types" and isinstance(value, dict) and int(value.get("dangling", 0) or 0) > 0:
                problems.append(f"{path}.junction_types.dangling={value.get('dangling')}")
        for wall_key in ("wall_count", "segment_count"):
            if wall_key in audit and isinstance(audit[wall_key], int) and audit[wall_key] != wall_count:
                message = f"{path}.{wall_key}={audit[wall_key]} 与 walls={wall_count} 不一致"
                if message not in problems:
                    problems.append(message)
    computed_bad = len(analysis["zero_length"]) + len(analysis["overlaps"]) + len(analysis["duplicates"])
    detail = f"发现 audit 字段 {', '.join(inspected)}；"
    if problems:
        detail += "报告异常: " + "; ".join(problems)
    else:
        detail += "报告无冲突"
    detail += f"；几何自算冲突项={computed_bad}"
    _add(checks, "GEOMETRY", "topology.audit_fields", not problems, detail)
    return checks


# ---------------------------------------------------------------------------
# Pure audit: catalog
# ---------------------------------------------------------------------------
def audit_catalog(catalog: dict[str, Any]) -> list[Check]:
    checks: list[Check] = []
    materials = catalog.get("materials") or []
    assets = catalog.get("assets") or []
    material_ids = [str(item.get("id")) for item in materials]
    asset_ids = [str(item.get("id")) for item in assets]

    _add(
        checks,
        "CATALOG",
        "catalog.ids_unique",
        bool(materials) and bool(assets) and len(material_ids) == len(set(material_ids)) and len(asset_ids) == len(set(asset_ids)),
        f"materials={len(materials)} assets={len(assets)}",
    )

    field_problems: list[str] = []
    palette_problems: list[str] = []
    max_saturation: tuple[float, str] = (0.0, "-")
    for material in materials:
        material_id = str(material.get("id") or "?")
        color = material.get("base_color")
        if not isinstance(material.get("name"), str) or not material["name"].strip():
            field_problems.append(f"{material_id}: 缺少名称")
        if not isinstance(color, str) or not HEX_COLOR_RE.match(color):
            field_problems.append(f"{material_id}: base_color 非法 {color!r}")
            palette_problems.append(f"{material_id}: {color!r}")
            continue
        verdict, reason = palette_verdict(color)
        _, saturation, _ = hex_hsv(color)
        if saturation > max_saturation[0]:
            max_saturation = (saturation, f"{material_id} {color}")
        if not verdict:
            palette_problems.append(f"{material_id}: {reason}")
        roughness = material.get("roughness")
        if not isinstance(roughness, (int, float)) or not 0.0 <= float(roughness) <= 1.0:
            field_problems.append(f"{material_id}: roughness 非法 {roughness!r}")
        metallic = material.get("metallic")
        if metallic is not None and (not isinstance(metallic, (int, float)) or not 0.0 <= float(metallic) <= 1.0):
            field_problems.append(f"{material_id}: metallic 非法 {metallic!r}")

    _add(
        checks,
        "CATALOG",
        "catalog.material_fields_valid",
        not field_problems,
        "全部材质字段合法" if not field_problems else "; ".join(field_problems[:8]),
    )
    _add(
        checks,
        "CATALOG",
        "catalog.palette_professional",
        bool(materials) and not palette_problems,
        (
            f"最大饱和度 {max_saturation[0]:.3f}（{max_saturation[1]}），阈值 S≤{MAX_SATURATION}"
            if not palette_problems
            else "; ".join(palette_problems[:8])
        ),
    )

    material_set = set(material_ids)
    ref_problems: list[str] = []
    for asset in assets:
        asset_id = str(asset.get("id") or "?")
        default_material = asset.get("material_id")
        if default_material not in material_set:
            ref_problems.append(f"{asset_id}: material_id={default_material!r} 未注册")
        for option in asset.get("finish_options") or []:
            if option not in material_set:
                ref_problems.append(f"{asset_id}: finish_option={option!r} 未注册")
        for dimension in ("width_mm", "depth_mm", "height_mm"):
            value = asset.get(dimension)
            if not isinstance(value, (int, float)) or value < 40:
                ref_problems.append(f"{asset_id}: {dimension}={value!r} 非法")
        if not str(asset.get("category") or "").strip():
            ref_problems.append(f"{asset_id}: 缺少 category")
    _add(
        checks,
        "CATALOG",
        "catalog.asset_refs_valid",
        not ref_problems,
        f"{len(assets)} 条目录资产的材质/饰面/尺寸均合法" if not ref_problems else "; ".join(ref_problems[:8]),
    )
    return checks


# ---------------------------------------------------------------------------
# Pure audit: preview (geometry, openings, assets, cameras, scene)
# ---------------------------------------------------------------------------
def audit_preview(
    payload: dict[str, Any],
    catalog: dict[str, Any] | None = None,
    metrics: dict[str, Any] | None = None,
) -> list[Check]:
    """Audit a serialized ProjectPreview (``model_dump(mode="json")`` or HTTP JSON)."""

    checks: list[Check] = []
    metrics = metrics if metrics is not None else {}
    construction = payload.get("construction") or {}
    render = payload.get("render") or {}
    mep = payload.get("mep") or {}
    rooms = construction.get("rooms") or []
    walls = construction.get("walls") or []
    openings = construction.get("openings") or []
    assets = render.get("assets") or []
    cameras = render.get("camera_views") or []
    width_mm = float(payload.get("width_mm") or 0)
    height_mm = float(payload.get("height_mm") or 0)

    # ---------------- GEOMETRY: walls ----------------
    analysis = analyze_walls(walls)
    kinds = Counter(str(wall.get("kind") or "") for wall in walls)
    roles = geometric_wall_roles(rooms, walls)
    geometric_counts = Counter(roles.values())
    metrics.update(
        {
            "width_mm": width_mm,
            "height_mm": height_mm,
            "rooms": len(rooms),
            "walls": len(walls),
            "wall_kinds": dict(kinds),
            "walls_exterior_geometric": geometric_counts.get("exterior", 0),
            "walls_interior_geometric": geometric_counts.get("interior", 0),
            "walls_stray_geometric": geometric_counts.get("stray", 0),
            "walls_min_length_mm": round(analysis["min_length_mm"], 1),
            "walls_max_length_mm": round(analysis["max_length_mm"], 1),
            "wall_widths_mm": sorted({float(wall.get("width_mm") or 0) for wall in walls}),
            "wall_components": analysis["components"],
            "openings": len(openings),
            "assets": len(assets),
            "cameras": len(cameras),
            "materials_in_render": len(render.get("material_ids") or []),
        }
    )

    _add(checks, "GEOMETRY", "walls.present", len(walls) > 0, f"墙段数={len(walls)}")
    _add(
        checks,
        "GEOMETRY",
        "walls.count_reasonable",
        WALL_COUNT_RANGE[0] <= len(walls) <= WALL_COUNT_RANGE[1],
        f"{len(walls)} 段（合理区间 {WALL_COUNT_RANGE[0]}–{WALL_COUNT_RANGE[1]}）",
    )
    _add(
        checks,
        "GEOMETRY",
        "walls.no_zero_length",
        not analysis["zero_length"],
        "无零长度墙" if not analysis["zero_length"] else f"零长度: {', '.join(analysis['zero_length'])}",
    )
    _add(
        checks,
        "GEOMETRY",
        "walls.no_duplicates",
        not analysis["duplicates"],
        "无重复墙段" if not analysis["duplicates"] else f"重复: {analysis['duplicates']}",
    )
    _add(
        checks,
        "GEOMETRY",
        "walls.no_collinear_overlap",
        not analysis["overlaps"],
        (
            "无共线重叠"
            if not analysis["overlaps"]
            else f"共线重叠 {len(analysis['overlaps'])} 对: {analysis['overlaps'][:6]}"
        ),
    )
    _add(
        checks,
        "GEOMETRY",
        "walls.no_interior_crossing",
        not analysis["crossings"],
        "无墙段内部交叉" if not analysis["crossings"] else f"交叉: {analysis['crossings'][:6]}",
    )
    _add(
        checks,
        "GEOMETRY",
        "walls.connected",
        analysis["components"] == 1 and analysis["nodes"] > 0,
        f"连通分量={analysis['components']} 节点={analysis['nodes']}",
    )
    _add(
        checks,
        "GEOMETRY",
        "walls.no_dangling_endpoints",
        not analysis["dangling"],
        "所有墙端点均与其他墙相接" if not analysis["dangling"] else f"悬空端点: {', '.join(analysis['dangling'][:8])}",
    )

    kind_roles = {str(wall.get("id") or f"wall@{i}"): wall_kind_role(wall.get("kind")) for i, wall in enumerate(walls)}
    recognized = {wall_id: role for wall_id, role in kind_roles.items() if role is not None}
    # "partition" is the historical default for every wall, so real
    # classification only exists once at least one wall is typed exterior.
    classification_present = any(role == "exterior" for role in recognized.values())
    _add(
        checks,
        "GEOMETRY",
        "walls.classification_present",
        classification_present,
        (
            f"已分类 {len(recognized)}/{len(walls)} 段，kind 分布={dict(kinds)}"
            if classification_present
            else f"未区分外墙/内墙：全部 kind={dict(kinds)}；几何应为 外{geometric_counts.get('exterior', 0)}/内{geometric_counts.get('interior', 0)}"
        ),
    )
    if classification_present:
        mismatches = [
            f"{wall_id}: kind→{role}, 几何→{roles.get(wall_id)}"
            for wall_id, role in recognized.items()
            if roles.get(wall_id) != role
        ]
        unknown = [str(wall.get("id")) for wall in walls if wall_kind_role(wall.get("kind")) is None]
        if unknown:
            mismatches.append(f"未识别 kind: {', '.join(unknown[:8])}")
        _add(
            checks,
            "GEOMETRY",
            "walls.classification_matches_geometry",
            not mismatches,
            "外墙/内墙分类与房间并集几何一致" if not mismatches else "; ".join(mismatches[:8]),
        )
    _add(
        checks,
        "GEOMETRY",
        "walls.exterior_interior_counts",
        geometric_counts.get("exterior", 0) >= EXTERIOR_MIN_COUNT
        and geometric_counts.get("interior", 0) >= INTERIOR_MIN_COUNT
        and geometric_counts.get("stray", 0) == 0,
        f"几何外墙={geometric_counts.get('exterior', 0)} 内墙={geometric_counts.get('interior', 0)} 游离={geometric_counts.get('stray', 0)}",
    )
    bad_widths = [
        f"{wall.get('id')}={wall.get('width_mm')}"
        for wall in walls
        if not isinstance(wall.get("width_mm"), (int, float))
        or not WALL_WIDTH_RANGE_MM[0] <= float(wall["width_mm"]) <= WALL_WIDTH_RANGE_MM[1]
    ]
    _add(
        checks,
        "GEOMETRY",
        "walls.widths_reasonable",
        not bad_widths,
        f"墙厚取值={sorted({wall.get('width_mm') for wall in walls})}" if not bad_widths else "; ".join(bad_widths[:8]),
    )
    renderable_count = sum(1 for wall in walls if wall.get("renderable", True))
    _add(
        checks,
        "GEOMETRY",
        "walls.renderable_majority",
        renderable_count >= max(4, len(walls) // 2),
        f"renderable={renderable_count}/{len(walls)}",
    )
    checks.extend(audit_topology_fields(payload, len(walls), analysis))

    # ---------------- GEOMETRY: rooms ----------------
    _add(
        checks,
        "GEOMETRY",
        "rooms.count_reasonable",
        ROOM_COUNT_RANGE[0] <= len(rooms) <= ROOM_COUNT_RANGE[1],
        f"房间数={len(rooms)}（合理区间 {ROOM_COUNT_RANGE[0]}–{ROOM_COUNT_RANGE[1]}）",
    )
    polygons = room_polygons(rooms)
    invalid_rooms: list[str] = []
    for index, room in enumerate(rooms):
        boundary = room.get("boundary") or []
        room_id = str(room.get("id") or f"room@{index}")
        if len(boundary) < 4 or not str(room.get("name") or "").strip() or not str(room.get("type") or "").strip():
            invalid_rooms.append(f"{room_id}: 边界点/名称/类型不完整")
    for room_id, polygon in polygons:
        if polygon.is_empty or polygon.area < ROOM_MIN_AREA_MM2:
            invalid_rooms.append(f"{room_id}: 面积 {polygon.area / 1e6:.2f}㎡ 过小或退化")
    if len(polygons) != len(rooms):
        invalid_rooms.append(f"可解析多边形 {len(polygons)}/{len(rooms)}")
    _add(
        checks,
        "GEOMETRY",
        "rooms.boundary_valid",
        not invalid_rooms,
        "所有房间边界合法且面积>0.2㎡" if not invalid_rooms else "; ".join(invalid_rooms[:8]),
    )
    room_overlaps: list[str] = []
    for i in range(len(polygons)):
        for j in range(i + 1, len(polygons)):
            if polygons[i][1].intersection(polygons[j][1]).area > ROOM_OVERLAP_TOLERANCE_MM2:
                room_overlaps.append(f"{polygons[i][0]}∩{polygons[j][0]}")
    _add(
        checks,
        "GEOMETRY",
        "rooms.no_overlap",
        not room_overlaps,
        "房间无面积重叠" if not room_overlaps else f"重叠: {', '.join(room_overlaps[:8])}",
    )
    room_types = Counter(str(room.get("type") or "") for room in rooms)
    required_types = {"living_room", "kitchen", "bedroom"}
    missing_types = sorted(required_types - set(room_types))
    _add(
        checks,
        "GEOMETRY",
        "rooms.required_types",
        not missing_types,
        f"房间类型分布={dict(room_types)}" if not missing_types else f"缺少: {', '.join(missing_types)}",
    )
    total_room_area = sum(polygon.area for _, polygon in polygons)
    footprint_area = width_mm * height_mm
    coverage = total_room_area / footprint_area if footprint_area > 0 else 0.0
    metrics["rooms_total_area_m2"] = round(total_room_area / 1e6, 2)
    metrics["footprint_area_m2"] = round(footprint_area / 1e6, 2)
    metrics["rooms_coverage_ratio"] = round(coverage, 3)
    _add(
        checks,
        "GEOMETRY",
        "rooms.coverage_reasonable",
        footprint_area > 0 and ROOM_COVERAGE_RANGE[0] <= coverage <= ROOM_COVERAGE_RANGE[1],
        f"房间总面积 {total_room_area / 1e6:.2f}㎡ / 外轮廓 {footprint_area / 1e6:.2f}㎡ = {coverage:.3f}（合理区间 {ROOM_COVERAGE_RANGE[0]}–{ROOM_COVERAGE_RANGE[1]}）",
    )
    render_room_ids = [str(room.get("id")) for room in render.get("rooms") or []]
    construction_room_ids = [str(room.get("id")) for room in rooms]
    _add(
        checks,
        "GEOMETRY",
        "rooms.render_matches_construction",
        render_room_ids == construction_room_ids and bool(construction_room_ids),
        f"construction={len(construction_room_ids)} render={len(render_room_ids)}",
    )

    # ---------------- OPENINGS ----------------
    door_count = sum(1 for opening in openings if opening.get("kind") == "door")
    window_count = sum(1 for opening in openings if opening.get("kind") == "window")
    metrics["doors"] = door_count
    metrics["windows"] = window_count
    _add(
        checks,
        "OPENINGS",
        "openings.count_reasonable",
        OPENING_COUNT_RANGE[0] <= len(openings) <= OPENING_COUNT_RANGE[1] and door_count >= 1 and window_count >= 1,
        f"门窗合计={len(openings)}（门={door_count} 窗={window_count}，合理区间 {OPENING_COUNT_RANGE[0]}–{OPENING_COUNT_RANGE[1]}）",
    )
    walls_by_id = {str(wall.get("id")): wall for wall in walls}
    dimension_problems: list[str] = []
    host_problems: list[str] = []
    placement_problems: list[str] = []
    status_problems: list[str] = []
    intervals: dict[str, list[tuple[str, float, float]]] = defaultdict(list)
    for opening in openings:
        opening_id = str(opening.get("id") or "?")
        if opening.get("kind") not in {"door", "window"}:
            dimension_problems.append(f"{opening_id}: kind={opening.get('kind')!r}")
        if not isinstance(opening.get("width_mm"), (int, float)) or float(opening["width_mm"]) <= 0:
            dimension_problems.append(f"{opening_id}: width_mm={opening.get('width_mm')!r}")
            continue
        if not isinstance(opening.get("height_mm"), (int, float)) or float(opening.get("height_mm") or 0) < 300:
            dimension_problems.append(f"{opening_id}: height_mm={opening.get('height_mm')!r}")
        host_id = opening.get("host_wall_id")
        if not host_id or str(host_id) not in walls_by_id:
            host_problems.append(f"{opening_id}: host_wall_id={host_id!r} 不存在")
            continue
        wall = walls_by_id[str(host_id)]
        geometry = opening_interval(opening, wall)
        low, high, length = geometry["low"], geometry["high"], geometry["length"]
        if geometry["perpendicular"] > 2.0:
            placement_problems.append(f"{opening_id}: 偏离宿主墙 {geometry['perpendicular']:.1f}mm")
        if geometry["alignment"] < 0.98:
            placement_problems.append(f"{opening_id}: 轴线与宿主墙夹角过大 alignment={geometry['alignment']:.3f}")
        if low < -0.5 or high > length + 0.5:
            placement_problems.append(
                f"{opening_id}: 洞口 [{low:.0f},{high:.0f}] 超出宿主墙 {host_id} [0,{length:.0f}]"
            )
        elif min(low, length - high) < 0.0:
            placement_problems.append(f"{opening_id}: 洞口距墙端为负 margin={min(low, length - high):.1f}mm")
        intervals[str(host_id)].append((opening_id, low, high))
        status = str(opening.get("validation_status") or "pass")
        if status in {"fail", "unresolved"}:
            status_problems.append(f"{opening_id}: validation_status={status} issues={opening.get('validation_issues')}")
        if status == "fail" and opening.get("eligible_for_blender", True):
            status_problems.append(f"{opening_id}: 校验失败却 eligible_for_blender=true")
    _add(
        checks,
        "OPENINGS",
        "openings.dimensions_valid",
        not dimension_problems,
        "门窗尺寸/类型合法" if not dimension_problems else "; ".join(dimension_problems[:8]),
    )
    _add(
        checks,
        "OPENINGS",
        "openings.host_wall_valid",
        not host_problems and bool(openings),
        f"{len(openings)} 个洞口均绑定到存在的宿主墙" if not host_problems else "; ".join(host_problems[:8]),
    )
    _add(
        checks,
        "OPENINGS",
        "openings.on_host_wall",
        not placement_problems,
        "洞口均落在宿主墙段内且轴线对齐" if not placement_problems else "; ".join(placement_problems[:8]),
    )
    conflicts: list[dict[str, Any]] = []
    for host_id, items in intervals.items():
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                first_id, first_low, first_high = items[i]
                second_id, second_low, second_high = items[j]
                clear_gap = max(first_low, second_low) - min(first_high, second_high)
                if clear_gap < OPENING_MIN_CLEARANCE_MM - 0.5:
                    conflicts.append(
                        {
                            "host": host_id,
                            "a": first_id,
                            "b": second_id,
                            "gap_mm": round(clear_gap, 1),
                        }
                    )
    metrics["opening_conflicts"] = conflicts
    _add(
        checks,
        "OPENINGS",
        "openings.no_host_conflict",
        not conflicts,
        (
            "同宿主墙洞口净距均 ≥100mm"
            if not conflicts
            else "; ".join(
                f"{c['a']} vs {c['b']} @ {c['host']}: 净距 {c['gap_mm']}mm < {OPENING_MIN_CLEARANCE_MM:.0f}mm"
                for c in conflicts[:6]
            )
        ),
    )
    if conflicts:
        flagged = {
            str(opening.get("id"))
            for opening in openings
            if str(opening.get("validation_status") or "pass") == "fail"
        }
        unflagged = [c for c in conflicts if c["a"] not in flagged and c["b"] not in flagged]
        status_problems.append(
            f"{len(unflagged)} 处洞口净距冲突未被校验标记（validation_status 仍为 pass）"
        )
    _add(
        checks,
        "OPENINGS",
        "openings.validation_status",
        not status_problems,
        "洞口校验状态与几何一致" if not status_problems else "; ".join(status_problems[:8]),
    )

    # ---------------- ASSETS / MATERIALS ----------------
    catalog_materials: dict[str, dict[str, Any]] = {}
    catalog_assets: dict[str, dict[str, Any]] = {}
    if catalog is None:
        _add(checks, "ASSETS", "assets.catalog_available", False, "未提供资产目录，无法校验 catalog_id/材质")
    else:
        catalog_materials = {str(item.get("id")): item for item in catalog.get("materials") or []}
        catalog_assets = {str(item.get("id")): item for item in catalog.get("assets") or []}
        material_ids_render = [str(item) for item in render.get("material_ids") or []]
        _add(
            checks,
            "ASSETS",
            "assets.render_materials_registered",
            len(material_ids_render) == len(set(material_ids_render))
            and set(material_ids_render) == set(catalog_materials)
            and bool(material_ids_render),
            f"render.material_ids={len(material_ids_render)} catalog.materials={len(catalog_materials)}",
        )

    _add(
        checks,
        "ASSETS",
        "assets.count_reasonable",
        ASSET_COUNT_RANGE[0] <= len(assets) <= ASSET_COUNT_RANGE[1],
        f"软装资产={len(assets)}（合理区间 {ASSET_COUNT_RANGE[0]}–{ASSET_COUNT_RANGE[1]}）",
    )
    asset_ids = [str(asset.get("id")) for asset in assets]
    _add(
        checks,
        "ASSETS",
        "assets.ids_unique",
        len(asset_ids) == len(set(asset_ids)) and all(asset_ids),
        f"{len(asset_ids)} 个资产 id 唯一" if len(asset_ids) == len(set(asset_ids)) else "存在重复/空 id",
    )
    ref_problems: list[str] = []
    material_problems: list[str] = []
    dimension_problems = []
    footprint_problems: list[str] = []
    used_materials: Counter[str] = Counter()
    if catalog is not None:
        for index, asset in enumerate(assets):
            asset_id = str(asset.get("id") or f"asset@{index}")
            catalog_id = str(asset.get("catalog_id") or "")
            material_id = str(asset.get("material_id") or "")
            definition = catalog_assets.get(catalog_id)
            if definition is None:
                ref_problems.append(f"{asset_id}: catalog_id={catalog_id!r} 不在目录中")
            else:
                if str(asset.get("category") or "") != str(definition.get("category") or ""):
                    ref_problems.append(
                        f"{asset_id}: category={asset.get('category')!r} 与目录 {definition.get('category')!r} 不一致"
                    )
                allowed = {str(definition.get("material_id"))} | {
                    str(option) for option in definition.get("finish_options") or []
                }
                if material_id not in allowed:
                    ref_problems.append(f"{asset_id}: material_id={material_id!r} 不在 {catalog_id} 允许饰面 {sorted(allowed)}")
            used_materials[material_id] += 1
            if material_id in catalog_materials:
                verdict, reason = palette_verdict(str(catalog_materials[material_id].get("base_color")))
                if not verdict:
                    material_problems.append(f"{asset_id}: {material_id} {reason}")
            elif HEX_COLOR_RE.match(material_id):
                verdict, reason = palette_verdict(material_id)
                if not verdict:
                    material_problems.append(f"{asset_id}: 自定义色 {reason}")
            else:
                material_problems.append(f"{asset_id}: material_id={material_id!r} 未注册")
            for dimension in ("width_mm", "depth_mm", "height_mm"):
                value = asset.get(dimension)
                if not isinstance(value, (int, float)) or not 40 <= float(value) <= 6000:
                    dimension_problems.append(f"{asset_id}: {dimension}={value!r}")
            position = asset.get("position") or {}
            px = float(position.get("x_mm", -1))
            py = float(position.get("y_mm", -1))
            if not (-0.5 <= px <= width_mm + 0.5 and -0.5 <= py <= height_mm + 0.5):
                footprint_problems.append(f"{asset_id}: ({px:.0f},{py:.0f}) 超出 {width_mm:.0f}×{height_mm:.0f}")
            rotation = float(asset.get("rotation_deg") or 0)
            if abs(rotation / 90.0 - round(rotation / 90.0)) > 1e-6:
                dimension_problems.append(f"{asset_id}: rotation_deg={rotation} 非 90° 倍数")
        _add(
            checks,
            "ASSETS",
            "assets.catalog_refs_valid",
            not ref_problems,
            f"{len(assets)} 件资产的 catalog_id/category/material_id 均合法" if not ref_problems else "; ".join(ref_problems[:8]),
        )
    _add(
        checks,
        "ASSETS",
        "assets.materials_professional",
        not material_problems,
        (
            f"实际使用 {len(used_materials)} 种材质，均无高饱和卡通色"
            if not material_problems
            else "; ".join(material_problems[:8])
        ),
    )
    _add(
        checks,
        "ASSETS",
        "assets.dimensions_reasonable",
        not dimension_problems and bool(assets),
        "资产尺寸/朝向合法" if not dimension_problems else "; ".join(dimension_problems[:8]),
    )
    _add(
        checks,
        "ASSETS",
        "assets.within_footprint",
        not footprint_problems,
        "资产中心均在户型轮廓内" if not footprint_problems else "; ".join(footprint_problems[:8]),
    )
    furnished_rooms = {str(asset.get("room_name") or "") for asset in assets}
    furnished_rooms |= {str(asset.get("room_name") or "").replace("客厅", "客餐厅") for asset in assets}
    unfurnished: list[str] = []
    for room in rooms:
        room_type = str(room.get("type") or "")
        room_name = str(room.get("name") or "")
        if (
            room_type in {"living_room", "bedroom", "kitchen", "bathroom"}
            and room_name not in furnished_rooms
            and not any(name and (name in room_name or room_name in name) for name in furnished_rooms)
        ):
            unfurnished.append(f"{room_name}({room_type})")
    _add(
        checks,
        "ASSETS",
        "assets.rooms_furnished",
        not unfurnished,
        "客厅/卧室/厨房/卫生间均有软装" if not unfurnished else f"未配置软装: {', '.join(unfurnished)}",
    )

    # ---------------- FURNITURE CLEARANCE ----------------
    clearance = analyze_furniture_clearance(payload)
    metrics["furniture_floor_assets_checked"] = clearance["floor_assets_checked"]
    metrics["furniture_wall_hung_skipped"] = clearance["wall_hung_skipped"]
    metrics["furniture_wall_conflicts"] = clearance["wall_conflicts"]
    metrics["furniture_door_conflicts"] = clearance["door_conflicts"]
    metrics["furniture_door_minor"] = clearance["door_minor_intrusions"]
    wall_conflicts = clearance["wall_conflicts"]
    _add(
        checks,
        "FURNITURE",
        "furniture.no_wall_penetration",
        not wall_conflicts,
        (
            f"{clearance['floor_assets_checked']} 件落地家具均未嵌入墙体实体（容差 {WALL_PENETRATION_TOLERANCE_MM:.0f}mm；壁挂 {len(clearance['wall_hung_skipped'])} 件不计）"
            if not wall_conflicts
            else "; ".join(
                f"{item['asset']}({item['category']}) 嵌入 {item['wall']} 深 {item['penetration_mm']:.0f}mm / {item['overlap_area_mm2']}mm²"
                for item in wall_conflicts[:8]
            )
        ),
    )
    door_conflicts = clearance["door_conflicts"]
    _add(
        checks,
        "FURNITURE",
        "furniture.no_door_blocking",
        not door_conflicts,
        (
            "所有门洞两侧净空区（洞宽×一个门扇宽）无落地家具阻挡"
            if not door_conflicts
            else "; ".join(
                f"{item['door']} 被 {item['asset']}({item['category']}) 阻挡 {item['overlap_area_mm2']}mm²（≥{DOOR_BLOCK_AREA_MM2:.0f}）"
                for item in door_conflicts[:8]
            )
        ),
    )
    minor = clearance["door_minor_intrusions"]
    _add(
        checks,
        "FURNITURE",
        "furniture.door_clearance_minor",
        not minor,
        (
            "门洞净空区无轻微侵入"
            if not minor
            else "; ".join(
                f"{item['door']} 净空区被 {item['asset']}({item['category']}) 轻微侵入 {item['overlap_area_mm2']}mm²（<{DOOR_BLOCK_AREA_MM2:.0f}，提示级）"
                for item in minor[:8]
            )
        ),
        warn=True,
    )

    # ---------------- CAMERAS ----------------
    overviews: list[dict[str, Any]] = []
    humans: list[dict[str, Any]] = []
    for camera in cameras:
        camera_id = str(camera.get("id") or "")
        label = str(camera.get("label") or "")
        if "overview" in camera_id.lower() or "鸟瞰" in label or "overview" in label.lower():
            overviews.append(camera)
        elif "人眼" in label or camera_id.startswith("camera_human"):
            humans.append(camera)
    _add(
        checks,
        "CAMERAS",
        "cameras.count_reasonable",
        CAMERA_COUNT_RANGE[0] <= len(cameras) <= CAMERA_COUNT_RANGE[1]
        and len(humans) >= MIN_HUMAN_CAMERAS
        and len(overviews) >= 1,
        f"相机={len(cameras)}（人眼={len(humans)} 鸟瞰={len(overviews)}，要求总数 {CAMERA_COUNT_RANGE[0]}–{CAMERA_COUNT_RANGE[1]}、人眼≥{MIN_HUMAN_CAMERAS}、鸟瞰≥1）",
    )
    basic_problems: list[str] = []
    camera_ids = [str(camera.get("id") or "") for camera in cameras]
    if len(camera_ids) != len(set(camera_ids)) or not all(camera_ids):
        basic_problems.append("相机 id 重复或为空")
    for camera in cameras:
        camera_id = str(camera.get("id") or "?")
        lens = camera.get("lens_mm")
        if not isinstance(lens, (int, float)) or not 16 <= float(lens) <= 85:
            basic_problems.append(f"{camera_id}: lens_mm={lens!r} 越界")
        if not str(camera.get("label") or "").strip():
            basic_problems.append(f"{camera_id}: 缺少 label")
        position = camera.get("position") or {}
        target = camera.get("target") or {}
        if all(key in position for key in ("x_mm", "y_mm", "z_mm")) and all(key in target for key in ("x_mm", "y_mm", "z_mm")):
            distance = math.sqrt(
                (float(position["x_mm"]) - float(target["x_mm"])) ** 2
                + (float(position["y_mm"]) - float(target["y_mm"])) ** 2
                + (float(position["z_mm"]) - float(target["z_mm"])) ** 2
            )
            if distance < 500:
                basic_problems.append(f"{camera_id}: 相机与目标距离仅 {distance:.0f}mm")
        else:
            basic_problems.append(f"{camera_id}: position/target 缺坐标")
    _add(
        checks,
        "CAMERAS",
        "cameras.lens_and_target_valid",
        not basic_problems,
        "镜头焦段 16–85mm、目标有效" if not basic_problems else "; ".join(basic_problems[:8]),
    )

    room_polys = [polygon for _, polygon in polygons if not polygon.is_empty]
    union = unary_union(room_polys) if room_polys else Polygon()
    inside_problems: list[str] = []
    height_problems: list[str] = []
    clearance_problems: list[str] = []
    sightline_problems: list[str] = []
    anchor_problems: list[str] = []
    camera_metrics: list[dict[str, Any]] = []
    for camera in humans:
        camera_id = str(camera.get("id") or "?")
        label = str(camera.get("label") or "")
        position = camera.get("position") or {}
        target = camera.get("target") or {}
        plan_x, eye_y, plan_y = float(position.get("x_mm", 0)), float(position.get("y_mm", 0)), float(position.get("z_mm", 0))
        target_x, target_z = float(target.get("x_mm", 0)), float(target.get("z_mm", 0))
        camera_metrics.append(
            {
                "id": camera_id,
                "label": label,
                "plan": [round(plan_x), round(plan_y)],
                "eye_height_mm": round(eye_y),
                "target_plan": [round(target_x), round(target_z)],
            }
        )
        if not union.contains(Point(plan_x, plan_y)):
            inside_problems.append(f"{camera_id}({label}): 机位 ({plan_x:.0f},{plan_y:.0f}) 不在任何房间内")
        if not CAMERA_EYE_HEIGHT_MM[0] <= eye_y <= CAMERA_EYE_HEIGHT_MM[1]:
            height_problems.append(f"{camera_id}: 人眼高度 {eye_y:.0f}mm 超出 {CAMERA_EYE_HEIGHT_MM[0]:.0f}–{CAMERA_EYE_HEIGHT_MM[1]:.0f}mm")
        nearest_wall = None
        for wall in walls:
            ax, ay = _xy(wall["start"])
            bx, by = _xy(wall["end"])
            distance = point_segment_distance(plan_x, plan_y, ax, ay, bx, by)
            if nearest_wall is None or distance < nearest_wall[0]:
                nearest_wall = (distance, str(wall.get("id")))
        if nearest_wall is not None and nearest_wall[0] < CAMERA_MIN_WALL_CLEARANCE_MM:
            clearance_problems.append(
                f"{camera_id}: 距墙 {nearest_wall[1]} 仅 {nearest_wall[0]:.0f}mm < {CAMERA_MIN_WALL_CLEARANCE_MM:.0f}mm"
            )
        # Sightline: the segment camera→target must not run through a wall.
        sight = LineString([(plan_x, plan_y), (target_x, target_z)])
        blocked: list[str] = []
        for wall in walls:
            ax, ay = _xy(wall["start"])
            bx, by = _xy(wall["end"])
            intersection = sight.intersection(LineString([(ax, ay), (bx, by)]))
            if intersection.is_empty:
                continue
            pieces = list(intersection.geoms) if hasattr(intersection, "geoms") else [intersection]
            for piece in pieces:
                if piece.geom_type == "Point":
                    samples = [piece]
                elif piece.geom_type == "LineString":
                    samples = [Point(piece.coords[0]), Point(piece.coords[-1])]
                else:
                    continue
                if all(
                    Point(plan_x, plan_y).distance(sample) > SIGHTLINE_ENDPOINT_TOLERANCE_MM
                    and Point(target_x, target_z).distance(sample) > SIGHTLINE_ENDPOINT_TOLERANCE_MM
                    for sample in samples
                ):
                    blocked.append(str(wall.get("id")))
                    break
        if blocked:
            sightline_problems.append(f"{camera_id}({label}): 视线穿过墙 {', '.join(sorted(set(blocked)))}")
        # Semantic anchor: the nearest asset to the target must match the label.
        nearest_asset = None
        nearest_distance = float("inf")
        for asset in assets:
            asset_x, asset_y = _xy(asset["position"])
            distance = math.hypot(asset_x - target_x, asset_y - target_z)
            if distance < nearest_distance:
                nearest_distance = distance
                nearest_asset = asset
        if nearest_asset is None or nearest_distance > CAMERA_TARGET_ANCHOR_TOLERANCE_MM:
            anchor_problems.append(f"{camera_id}({label}): 目标未落在软装上（最近 {nearest_distance:.0f}mm）")
            continue
        asset_category = str(nearest_asset.get("category") or "")
        asset_catalog = str(nearest_asset.get("catalog_id") or "")
        asset_label = str(nearest_asset.get("label") or "")
        asset_room = str(nearest_asset.get("room_name") or "")
        if "餐" in label and not (asset_category == "table" and ("dining" in asset_catalog.lower() or "餐" in asset_label)):
            anchor_problems.append(
                f"{camera_id}({label}): 实际锚定 {nearest_asset.get('id')}（{asset_label} / {asset_catalog}），并非餐桌"
            )
        elif "卧" in label and asset_category != "bed":
            anchor_problems.append(
                f"{camera_id}({label}): 实际锚定 {nearest_asset.get('id')}（{asset_label} / {asset_category}），并非床"
            )
        elif "客" in label and not (
            asset_category in {"sofa", "table", "chair", "tv", "tv_cabinet"} and any(token in asset_room for token in ("客厅", "客餐", "起居"))
        ):
            anchor_problems.append(
                f"{camera_id}({label}): 实际锚定 {nearest_asset.get('id')}（{asset_label} / {asset_room}），并非客厅家具"
            )
    metrics["camera_views"] = camera_metrics
    _add(
        checks,
        "CAMERAS",
        "cameras.human_inside_rooms",
        not inside_problems and bool(humans),
        f"{len(humans)} 个人眼机位均在房间内" if not inside_problems else "; ".join(inside_problems[:8]),
    )
    _add(
        checks,
        "CAMERAS",
        "cameras.human_eye_height",
        not height_problems,
        "人眼高度均在 1400–1800mm" if not height_problems else "; ".join(height_problems[:8]),
    )
    _add(
        checks,
        "CAMERAS",
        "cameras.human_clear_of_walls",
        not clearance_problems,
        f"人眼机位距最近墙均 ≥{CAMERA_MIN_WALL_CLEARANCE_MM:.0f}mm" if not clearance_problems else "; ".join(clearance_problems[:8]),
    )
    _add(
        checks,
        "CAMERAS",
        "cameras.human_sightline_clear",
        not sightline_problems,
        "人眼机位到目标的视线不穿墙" if not sightline_problems else "; ".join(sightline_problems[:8]),
    )
    _add(
        checks,
        "CAMERAS",
        "cameras.anchors_match_labels",
        not anchor_problems,
        "人眼机位命名与其锚定软装一致" if not anchor_problems else "; ".join(anchor_problems[:8]),
    )

    # ---------------- SCENE ----------------
    wall_height = render.get("wall_height_mm")
    metrics["wall_height_mm"] = wall_height
    _add(
        checks,
        "SCENE",
        "scene.wall_height_valid",
        isinstance(wall_height, (int, float)) and 2100 <= float(wall_height) <= 4500,
        f"墙高={wall_height}mm",
    )
    _add(
        checks,
        "SCENE",
        "scene.floor_slab_present",
        len(render.get("floor_slabs") or []) >= 1,
        f"楼板={len(render.get('floor_slabs') or [])}",
    )
    mep_points = mep.get("points") or []
    mep_routes = mep.get("routes") or []
    _add(
        checks,
        "SCENE",
        "scene.mep_present",
        len(mep_points) > 0 and len(mep_routes) > 0,
        f"MEP 点位={len(mep_points)} 路由={len(mep_routes)}",
    )
    return checks


# ---------------------------------------------------------------------------
# Pure audit: web shell
# ---------------------------------------------------------------------------
def missing_dom_ids(html: str, required: tuple[str, ...] | list[str]) -> list[str]:
    return [identifier for identifier in required if not re.search(r'\bid=["\']' + re.escape(identifier) + r'["\']', html)]


def extract_referenced_assets(html: str) -> list[str]:
    references: set[str] = set()
    for match in re.finditer(r'(?:src|href)\s*=\s*["\'](/[^"\'#?\s]*)["\']', html):
        path = match.group(1)
        if path.startswith("//"):
            continue
        references.add(path)
    return sorted(references)


def extract_css_references(css_text: str, css_path: str) -> list[str]:
    references: set[str] = set()
    base_dir = posixpath.dirname(css_path)
    for pattern in (r'@import\s+(?:url\(\s*)?["\']([^"\']+)["\']', r'url\(\s*["\']?([^"\')]+)["\']?\s*\)'):
        for match in re.finditer(pattern, css_text):
            raw = match.group(1).strip()
            if raw.startswith(("data:", "http:", "https:", "//", "#")):
                continue
            cleaned = raw.split("#")[0].split("?")[0]
            if cleaned.startswith("/"):
                references.add(posixpath.normpath(cleaned))
            else:
                references.add(posixpath.normpath(posixpath.join(base_dir, cleaned)))
    return sorted(references)


def audit_pages(
    index_html: str,
    plugins_html: str | None = None,
    fetched_assets: dict[str, int] | None = None,
) -> list[Check]:
    checks: list[Check] = []
    missing = missing_dom_ids(index_html, REQUIRED_INDEX_IDS)
    _add(
        checks,
        "PAGES",
        "pages.index_dom_ids",
        not missing,
        f"主页面关键 DOM id {len(REQUIRED_INDEX_IDS) - len(missing)}/{len(REQUIRED_INDEX_IDS)} 存在" if not missing else f"缺少: {', '.join(missing)}",
    )
    if plugins_html is not None:
        missing_plugins = missing_dom_ids(plugins_html, REQUIRED_PLUGIN_IDS)
        _add(
            checks,
            "PAGES",
            "pages.plugins_dom_ids",
            not missing_plugins,
            f"插件页关键 DOM id {len(REQUIRED_PLUGIN_IDS) - len(missing_plugins)}/{len(REQUIRED_PLUGIN_IDS)} 存在" if not missing_plugins else f"缺少: {', '.join(missing_plugins)}",
        )
    if fetched_assets is not None:
        bad = [f"{path}→{status}" for path, status in sorted(fetched_assets.items()) if status != 200]
        _add(
            checks,
            "PAGES",
            "pages.referenced_assets",
            bool(fetched_assets) and not bad,
            f"{len(fetched_assets)} 个本地静态资源全部 200" if not bad else f"非 200: {', '.join(bad[:10])}",
        )
    return checks


# ---------------------------------------------------------------------------
# HTTP driver (GET only)
# ---------------------------------------------------------------------------
def _get(client: httpx.Client, path: str) -> tuple[httpx.Response | None, str | None]:
    try:
        return client.get(path), None
    except httpx.HTTPError as exc:  # network / timeout / protocol error
        return None, f"{type(exc).__name__}: {exc}"


def _json_body(response: httpx.Response | None, error: str | None) -> tuple[Any, str | None]:
    if response is None:
        return None, error or "no response"
    if response.status_code != 200:
        return None, f"HTTP {response.status_code}: {response.text[:160]}"
    try:
        return response.json(), None
    except ValueError as exc:
        return None, f"非 JSON 响应: {exc}"


def run_smoke(
    base_url: str,
    project_id: str | None = None,
    timeout: float = 20.0,
) -> tuple[list[Check], dict[str, Any]]:
    """Run every read-only check; returns (checks, evidence)."""

    checks: list[Check] = []
    metrics: dict[str, Any] = {}
    evidence: dict[str, Any] = {
        "base_url": base_url,
        "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "requests": [],
    }
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json, text/html;q=0.9,*/*;q=0.8"}
    with httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout, follow_redirects=False, headers=headers) as client:

        def record(path: str) -> None:
            evidence["requests"].append(path)

        # ---- /health ----
        record("/health")
        response, error = _get(client, "/health")
        body, parse_error = _json_body(response, error)
        if isinstance(body, dict) and parse_error is None:
            ok = (
                body.get("status") == "ok"
                and body.get("service") == "residential-design"
                and body.get("database") == "ok"
            )
            _add(checks, "API", "api.health", ok, f"HTTP 200 status={body.get('status')} database={body.get('database')}")
        else:
            _add(checks, "API", "api.health", False, f"/health 失败: {parse_error}")

        # ---- /v1/system/agent ----
        record("/v1/system/agent")
        response, error = _get(client, "/v1/system/agent")
        body, parse_error = _json_body(response, error)
        if isinstance(body, dict) and parse_error is None:
            mode = str(body.get("mode") or "")
            problems: list[str] = []
            if mode not in {"mock", "external"}:
                problems.append(f"未知 mode={mode!r}")
            if body.get("credentials_available") is not True:
                problems.append("credentials_available 非 true")
            if not str(body.get("source") or "").strip():
                problems.append("缺少 source")
            if mode == "external":
                for key in ("base_url", "app_id", "agent_label"):
                    if not str(body.get(key) or "").strip():
                        problems.append(f"缺少 {key}")
            serialized = json.dumps(body, ensure_ascii=False).lower()
            for secret_key in ("api_key", "apikey", "access_token", "secret_key", "password"):
                if secret_key in serialized:
                    problems.append(f"响应疑似泄露字段 {secret_key}")
            if re.search(r"(sk-[a-z0-9]{8,}|bearer\s+[a-z0-9._-]{8,})", serialized):
                problems.append("响应疑似包含明文凭据")
            _add(
                checks,
                "API",
                "api.agent_info",
                not problems,
                f"HTTP 200 mode={mode} source={body.get('source')} credentials_available={body.get('credentials_available')}"
                + ("" if not problems else "；" + "; ".join(problems)),
            )
            metrics["agent_mode"] = mode
            evidence["agent"] = {key: body.get(key) for key in ("mode", "source", "agent_label", "credentials_available", "vision_enabled")}
        else:
            _add(checks, "API", "api.agent_info", False, f"/v1/system/agent 失败: {parse_error}")

        # ---- /v1/projects ----
        record("/v1/projects")
        response, error = _get(client, "/v1/projects")
        body, parse_error = _json_body(response, error)
        selected_project: str | None = project_id
        if isinstance(body, list) and parse_error is None:
            listed_ids = [str(item.get("project_id")) for item in body if isinstance(item, dict)]
            problems = []
            if not listed_ids:
                problems.append("项目列表为空")
            if project_id and project_id not in listed_ids:
                problems.append(f"指定项目 {project_id} 不在列表中")
            if not project_id and listed_ids:
                selected_project = listed_ids[0]
            _add(
                checks,
                "API",
                "api.projects_list",
                not problems,
                f"HTTP 200 项目数={len(listed_ids)} 选中={selected_project}"
                + ("" if not problems else "；" + "; ".join(problems)),
            )
            evidence["projects"] = [
                {key: item.get(key) for key in ("project_id", "name", "latest_spec_version", "status", "outcome")}
                for item in body
                if isinstance(item, dict)
            ]
        else:
            _add(checks, "API", "api.projects_list", False, f"/v1/projects 失败: {parse_error}")

        # ---- /v1/catalog/assets ----
        record("/v1/catalog/assets")
        response, error = _get(client, "/v1/catalog/assets")
        catalog, parse_error = _json_body(response, error)
        if isinstance(catalog, dict) and parse_error is None and isinstance(catalog.get("materials"), list) and isinstance(catalog.get("assets"), list):
            _add(
                checks,
                "API",
                "api.catalog",
                True,
                f"HTTP 200 materials={len(catalog['materials'])} assets={len(catalog['assets'])}",
            )
            checks.extend(audit_catalog(catalog))
            metrics["catalog_materials"] = len(catalog["materials"])
            metrics["catalog_assets"] = len(catalog["assets"])
        else:
            catalog = None
            _add(checks, "API", "api.catalog", False, f"/v1/catalog/assets 失败: {parse_error or '结构不合法'}")

        # ---- /v1/projects/{id}/preview ----
        if selected_project:
            preview_path = f"/v1/projects/{selected_project}/preview"
            record(preview_path)
            response, error = _get(client, preview_path)
            preview, parse_error = _json_body(response, error)
            if isinstance(preview, dict) and parse_error is None:
                _add(
                    checks,
                    "API",
                    "api.project_preview",
                    True,
                    f"HTTP 200 spec_version={preview.get('spec_version')} 户型={preview.get('width_mm')}×{preview.get('height_mm')}mm",
                )
                evidence["preview"] = preview
                evidence["project_id"] = selected_project
                checks.extend(audit_preview(preview, catalog, metrics))
            else:
                _add(checks, "API", "api.project_preview", False, f"{preview_path} 失败: {parse_error}")
        else:
            _add(checks, "API", "api.project_preview", False, "没有可用项目，无法检查 /preview")

        # ---- web shell ----
        record("/")
        response, error = _get(client, "/")
        index_html = ""
        if response is not None and response.status_code == 200:
            index_html = response.text
            content_type = response.headers.get("content-type", "")
            _add(checks, "PAGES", "pages.index_http", "text/html" in content_type and len(index_html) > 0, f"HTTP 200 content-type={content_type.split(';')[0]} bytes={len(response.content)}")
        else:
            detail = error or (f"HTTP {response.status_code}" if response is not None else "无响应")
            _add(checks, "PAGES", "pages.index_http", False, f"/ 失败: {detail}")

        record("/plugins")
        response, error = _get(client, "/plugins")
        plugins_html: str | None = None
        if response is not None and response.status_code == 200:
            plugins_html = response.text
            content_type = response.headers.get("content-type", "")
            _add(checks, "PAGES", "pages.plugins_http", "text/html" in content_type and len(plugins_html) > 0, f"HTTP 200 content-type={content_type.split(';')[0]} bytes={len(response.content)}")
        else:
            detail = error or (f"HTTP {response.status_code}" if response is not None else "无响应")
            _add(checks, "PAGES", "pages.plugins_http", False, f"/plugins 失败: {detail}")

        record("/sw.js")
        response, error = _get(client, "/sw.js")
        if response is not None and response.status_code == 200 and "javascript" in response.headers.get("content-type", ""):
            _add(checks, "PAGES", "pages.service_worker_http", True, f"HTTP 200 content-type={response.headers.get('content-type', '').split(';')[0]} bytes={len(response.content)}")
        else:
            detail = error or (f"HTTP {response.status_code}" if response is not None else "无响应")
            _add(checks, "PAGES", "pages.service_worker_http", False, f"/sw.js 失败: {detail}")

        paths: set[str] = set(REQUIRED_STATIC_PATHS)
        paths.update(extract_referenced_assets(index_html))
        if plugins_html:
            paths.update(extract_referenced_assets(plugins_html))
        if "/assets/styles.css" not in paths:
            paths.add("/assets/styles.css")
        # Follow @import / url() inside the main stylesheet (e.g. design-system.css).
        record("/assets/styles.css")
        response, error = _get(client, "/assets/styles.css")
        if response is not None and response.status_code == 200:
            paths.update(extract_css_references(response.text, "/assets/styles.css"))
        paths = {path for path in paths if path.startswith("/") and not path.startswith("//")}
        fetched_assets: dict[str, int] = {}
        for path in sorted(paths):
            record(path)
            response, error = _get(client, path)
            fetched_assets[path] = response.status_code if response is not None else 0
        evidence["fetched_assets"] = fetched_assets
        checks.extend(audit_pages(index_html, plugins_html, fetched_assets))

    evidence["finished_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    evidence["metrics"] = metrics
    return checks, evidence


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _configure_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


def print_report(
    checks: list[Check],
    metrics: dict[str, Any],
    *,
    base_url: str,
    project_id: str | None,
    stream: Any = None,
) -> dict[str, Any]:
    out = stream or sys.stdout
    summary = summarize(checks)
    print("Residential Design — QA Smoke（只读 GET）", file=out)
    print(f"base_url={base_url}  project_id={project_id or '(auto)'}", file=out)
    current_section = None
    for check in checks:
        if check.section != current_section:
            current_section = check.section
            print(f"\n[{current_section}]", file=out)
        print(f"  {check.status:<4} {check.name:<38} {check.detail}", file=out)
    print("\n--- metrics ---", file=out)
    for key in (
        "rooms",
        "walls",
        "wall_kinds",
        "walls_exterior_geometric",
        "walls_interior_geometric",
        "walls_min_length_mm",
        "walls_max_length_mm",
        "wall_widths_mm",
        "wall_components",
        "openings",
        "doors",
        "windows",
        "assets",
        "furniture_floor_assets_checked",
        "furniture_wall_hung_skipped",
        "cameras",
        "catalog_materials",
        "materials_in_render",
        "rooms_total_area_m2",
        "footprint_area_m2",
        "rooms_coverage_ratio",
        "wall_height_mm",
        "agent_mode",
    ):
        if key in metrics:
            print(f"  {key}: {metrics[key]}", file=out)
    if metrics.get("camera_views"):
        for camera in metrics["camera_views"]:
            print(f"  camera {camera['id']} 「{camera['label']}」 机位={camera['plan']} 视高={camera['eye_height_mm']}mm 目标={camera['target_plan']}", file=out)
    print("\n--- summary ---", file=out)
    verdict = "PASS" if summary["ok"] else "FAIL"
    print(
        f"{verdict}: {summary['passed']} passed, {summary['failed']} failed, {summary['warned']} warned, {summary['total']} total",
        file=out,
    )
    if summary["failed_checks"]:
        print("failed checks: " + ", ".join(summary["failed_checks"]), file=out)
    return summary


def main(argv: list[str] | None = None) -> int:
    _configure_stdout()
    parser = argparse.ArgumentParser(description="Read-only HTTP release smoke for Residential Design.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"服务地址（默认 {DEFAULT_BASE_URL}）")
    parser.add_argument("--project-id", default=None, help="项目 id；省略时取 /v1/projects 的第一个项目")
    parser.add_argument("--timeout", type=float, default=20.0, help="单请求超时秒数（默认 20）")
    parser.add_argument("--json-out", type=Path, default=None, help="把检查结果/指标写入 JSON 文件")
    parser.add_argument("--save-preview", type=Path, default=None, help="把 /preview 原始 JSON 另存为证据文件")
    args = parser.parse_args(argv)

    checks, evidence = run_smoke(args.base_url, args.project_id, args.timeout)
    preview = evidence.pop("preview", None)
    summary = print_report(checks, evidence.get("metrics", {}), base_url=args.base_url, project_id=evidence.get("project_id", args.project_id))

    if args.save_preview is not None and preview is not None:
        args.save_preview.parent.mkdir(parents=True, exist_ok=True)
        args.save_preview.write_text(json.dumps(preview, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        report = {
            "base_url": args.base_url,
            "project_id": evidence.get("project_id", args.project_id),
            "started_at": evidence.get("started_at"),
            "finished_at": evidence.get("finished_at"),
            "summary": summary,
            "metrics": evidence.get("metrics", {}),
            "agent": evidence.get("agent"),
            "projects": evidence.get("projects"),
            "fetched_assets": evidence.get("fetched_assets"),
            "requests": evidence.get("requests"),
            "checks": [asdict(check) for check in checks],
        }
        args.json_out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
