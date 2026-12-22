#!/usr/bin/env python
"""Offline clipping / clearance audit for Residential Design v0.4.0 previews.

The audit is pure geometry on the preview payload: it never starts a browser or
Blender.  It can either generate the representative 90 / 128 / 160 m² projects
through :func:`residential_design.preview.build_preview` or read a saved
preview JSON (``ProjectPreview.model_dump(mode="json")``).

What is checked (every item produces a record with room, objects, type,
penetration_mm / overlap_area_mm2, severity, owner and a suggestion):

* wall ↔ wall solids (trim-aware) and wall ↔ opening topology;
* floor furniture (incl. procedural parts that protrude beyond the catalog
  box: dining chairs, worktop overhang, WC tank lid, sofa/bed throw drapes)
  against trimmed wall solids and door approach zones;
* furniture ↔ furniture oriented-polygon overlap with vertical-range gating;
* wall-mounted TV / split AC: body vs wall, bracket/backplate flush anchor,
  vs openings, curtains and floor furniture;
* dropped-ceiling zones vs walls, vs each other, vs the room outline;
* light fixtures (downlight / pendant GLB envelope) vs ceiling, walls and the
  furniture below;
* soft decorations derived by the workbench rules — rugs, oak side table with
  haworthia pot beside each sofa, linen curtains on every window.  Rugs under
  furniture and inside door approach zones, the pot resting on the side table,
  the TV bracket anchor and the recessed downlight trim are *design overlaps*
  and go to the whitelist instead of the violation list.

Owner field: ``preview`` = geometry emitted by preview.py (fixable there),
``workbench.js`` / ``blender_worker.py`` = renderer-side rule that the
preview payload cannot change.

Usage::

    python scripts/audit_clipping.py --out docs/qa/clipping-v0.4.0
    python scripts/audit_clipping.py --preview saved_preview.json --json out.json --md out.md
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shapely.geometry import Point, Polygon

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

SCHEMA = "clipping-audit/v1"
VERSION = "0.4.0"
SEVERITIES = ("S1", "S2", "S3")
WHITELIST_REGISTRY_PATH = ROOT / "docs" / "qa" / "clipping-whitelist-v0.4.0.json"


def load_whitelist_registry(path: str | Path | None = None) -> dict[str, Any]:
    """Load the external, reviewable whitelist registry (owner / reason / expires_at)."""
    registry_path = Path(path) if path is not None else WHITELIST_REGISTRY_PATH
    if not registry_path.exists():
        return {"schema": "clipping-whitelist/v1", "version": "", "expires_at": "", "entries": []}
    return json.loads(registry_path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Renderer-side constants mirrored from src/residential_design/web/workbench.js
# (addCatalogAsset / addDecorations / addSideTableVignette / addCurtains /
#  addLightFixture / addCeiling).  Keep in sync with that file.
# ---------------------------------------------------------------------------
WB_DINING_CHAIR_INNER_MM = 80.0  # seat front beyond table depth/2
WB_DINING_CHAIR_OUTER_MM = 542.5  # backrest outer face beyond table depth/2
WB_DINING_CHAIR_Z_MM = 300.0  # chair centre beyond table depth/2
WB_WORKTOP_OVERHANG_RATIO = 0.01  # worktop depth = depth × 1.02
WB_WC_TANK_Z_RATIO = 0.40  # tank centre along local +z
WB_WC_TANK_LID_DEPTH_MM = 230.0  # tank lid depth (overhangs nominal back)
WB_SOFA_THROW_LOCAL_X_MM = 12.0  # drape box centre beyond width/2
WB_SOFA_THROW_THICKNESS_MM = 36.0
WB_SOFA_THROW_DEPTH_RATIO = 0.5
WB_SOFA_THROW_Z_MM = -60.0
WB_BED_THROW_X_RATIO = 0.512
WB_BED_THROW_THICKNESS_MM = 26.0
WB_BED_THROW_Z_RATIO = -0.30
WB_BED_THROW_DEPTH_RATIO = 0.24
WB_TV_CENTER_Y_MM = 1150.0
WB_AC_CENTER_Y_MM = 2050.0
WB_SIDE_TABLE_W_MM = 550.0
WB_SIDE_TABLE_D_MM = 450.0
WB_SIDE_TABLE_TOP_MM = 550.7
WB_SIDE_TABLE_SIDE_MM = 420.0  # + sofa width/2 along sofa local +x
WB_SIDE_TABLE_FRONT_MM = 20.0  # depth/2 − 20 along sofa local +z
WB_SIDE_TABLE_YAW_DEG = -8.0
WB_PLANT_HEIGHT_MM = 340.0
WB_PLANT_POT_RADIUS_MM = 86.0
WB_PLANT_MODEL_PLAN_MM = (214.0, 236.0)  # potted_plant_04 fitted to 340 mm height
WB_PLANT_OFFSET_MM = (35.0, -30.0)
WB_PLANT_YAW_DEG = 28.0
WB_RUG_BORDER_MM = 24.0
WB_RUG_FIELD_MM = 34.0
WB_CURTAIN_ROD_RADIUS_MM = 14.0
WB_CURTAIN_ROD_EXTRA_MM = 440.0
WB_CURTAIN_FINIAL_RADIUS_MM = 26.0
WB_CURTAIN_FINIAL_EXTRA_MM = 440.0
WB_CURTAIN_PANEL_FRAC = 0.27
WB_CURTAIN_PANEL_SHIFT_MM = 20.0
WB_CURTAIN_PANEL_AMP_MM = 52.0
WB_CURTAIN_SHEER_FRAC = 0.92
WB_CURTAIN_SHEER_SHIFT_MM = 35.0
WB_CURTAIN_SHEER_AMP_MM = 18.0
WB_CURTAIN_ROD_ABOVE_TOP_MM = 85.0
WB_CURTAIN_PANEL_BOTTOM_MM = 25.0
WB_CURTAIN_DEFAULT_SILL_MM = 900.0
WB_CURTAIN_INSIDE_MM = 130.0  # legacy fixed offset (pre-v0.4.0 curtain pass)
# Workbench/blender curtain offset from the wall centreline: host wall half
# thickness + 72 mm (pleat amplitude 52 mm + 20 mm air gap) -> 192 mm on a
# 240 mm exterior wall, 132 mm on a 120 mm partition.
WB_CURTAIN_INSIDE_EXTRA_MM = 72.0
WB_CURTAIN_SIDE_CLEARANCE_MM = 20.0
WB_CURTAIN_DEFAULT_WALL_MM = 240.0
# Recommended normal distance beyond the inner wall face for a curtain
# (pleat amplitude 52 mm + rod 14 mm + hanging gap).  Only used by the
# ``--curtain-rule clear`` what-if mode.
WB_CURTAIN_FACE_CLEARANCE_MM = 80.0
WB_DOWNLIGHT_RADIUS_MM = 52.0
WB_PENDANT_RADIUS_MM = 85.0
WB_TRIM_PAD_BOTTOM_MM = 28.0
WB_TRIM_PAD_TOP_MM = 30.0
WB_TRIM_HEIGHT_MM = 18.0
WB_TRIM_Y_OFFSET_MM = 22.0
WB_LENS_HEIGHT_MM = 28.0
WB_PENDANT_MODEL_HEIGHT_MM = 820.0
WB_PENDANT_MODEL_PLAN_RADIUS_MM = 186.0  # modern_ceiling_lamp_01 fitted to 820 mm height
WB_RECESSED_TRIM_TOLERANCE_MM = 10.0

# Audit tolerances (stricter than scripts/qa_smoke.py on purpose).
AREA_EPS_MM2 = 1.0
DEPTH_EPS_MM = 0.5
FURNITURE_OVERLAP_FLAG_MM2 = 50.0
DOOR_OVERLAP_FLAG_MM2 = 50.0
RUG_SOFT_FLAG_MM2 = 100.0
WINDOW_REVEAL_CLEARANCE_MM = (
    100.0  # taller-than-sill furniture within 100 mm of a window wall blocks it
)
WALL_MOUNTED_REVEAL_CLEARANCE_MM = (
    300.0  # wall-hung TV / AC within 300 mm in front of an opening covers it
)


# ---------------------------------------------------------------------------
# Small geometry helpers
# ---------------------------------------------------------------------------
def _xy(point: dict[str, Any]) -> tuple[float, float]:
    return float(point["x_mm"]), float(point["y_mm"])


def _poly(points: list[tuple[float, float]]) -> Polygon:
    polygon = Polygon(points)
    if not polygon.is_valid:
        polygon = polygon.buffer(0)
    return polygon


def _rect_poly(
    cx: float, cy: float, w: float, d: float, angle_deg: float = 0.0, *, wb: bool = False
) -> Polygon:
    """Oriented rectangle. ``wb=True`` uses the workbench rotatePlan convention."""
    half_w, half_d = w / 2.0, d / 2.0
    angle = math.radians(angle_deg % 360)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    points: list[tuple[float, float]] = []
    for lx, lz in ((-half_w, -half_d), (half_w, -half_d), (half_w, half_d), (-half_w, half_d)):
        if wb:
            points.append((cx + lx * cos_a + lz * sin_a, cy - lx * sin_a + lz * cos_a))
        else:
            points.append((cx + lx * cos_a - lz * sin_a, cy + lx * sin_a + lz * cos_a))
    return _poly(points)


def _circle_poly(cx: float, cy: float, radius: float, segments: int = 32) -> Polygon:
    return _poly(
        [
            (
                cx + radius * math.cos(2 * math.pi * index / segments),
                cy + radius * math.sin(2 * math.pi * index / segments),
            )
            for index in range(segments)
        ]
    )


def _wb_to_world(
    origin_x: float, origin_y: float, frame_yaw_deg: float, local_x: float, local_z: float
) -> tuple[float, float]:
    """Map a local workbench (x, z) offset to preview plan mm (rotatePlan + origin)."""
    angle = math.radians(frame_yaw_deg % 360)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    return (
        origin_x + local_x * cos_a + local_z * sin_a,
        origin_y - local_x * sin_a + local_z * cos_a,
    )


def _wb_local_rect(
    origin_x: float,
    origin_y: float,
    frame_yaw_deg: float,
    local_cx: float,
    local_cz: float,
    width: float,
    depth: float,
    local_yaw_deg: float = 0.0,
) -> Polygon:
    """Rectangle authored in a workbench group's local frame, mapped to plan mm."""
    half_w, half_d = width / 2.0, depth / 2.0
    angle = math.radians(local_yaw_deg % 360)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    points: list[tuple[float, float]] = []
    for x, z in ((-half_w, -half_d), (half_w, -half_d), (half_w, half_d), (-half_w, half_d)):
        lx = local_cx + x * cos_a + z * sin_a
        lz = local_cz - x * sin_a + z * cos_a
        points.append(_wb_to_world(origin_x, origin_y, frame_yaw_deg, lx, lz))
    return _poly(points)


def _convex_penetration_depth(first: Polygon, second: Polygon) -> float:
    """Minimum translation needed to separate two convex polygons (SAT, mm)."""
    axes: list[tuple[float, float]] = []
    for polygon in (first, second):
        coords = list(polygon.exterior.coords)[:-1]
        for index, (x1, y1) in enumerate(coords):
            x2, y2 = coords[(index + 1) % len(coords)]
            ex, ey = x2 - x1, y2 - y1
            length = math.hypot(ex, ey)
            if length > 1e-9:
                axes.append((-ey / length, ex / length))
    points_a = list(first.exterior.coords)[:-1]
    points_b = list(second.exterior.coords)[:-1]
    minimum = float("inf")
    for axis_x, axis_y in axes:
        proj_a = [px * axis_x + py * axis_y for px, py in points_a]
        proj_b = [px * axis_x + py * axis_y for px, py in points_b]
        overlap = min(max(proj_a), max(proj_b)) - max(min(proj_a), min(proj_b))
        if overlap <= 0:
            return 0.0
        minimum = min(minimum, overlap)
    return minimum if minimum != float("inf") else 0.0


def _overlap(first: Polygon, second: Polygon) -> tuple[float, float]:
    """Return (intersection area mm², SAT penetration depth mm)."""
    if not first.intersects(second):
        return 0.0, 0.0
    intersection = first.intersection(second)
    if intersection.is_empty:
        return 0.0, 0.0
    area = float(intersection.area)
    if area <= 1e-9:
        return 0.0, 0.0
    return area, _convex_penetration_depth(first, second)


def _z_overlap(z0_a: float, z1_a: float, z0_b: float, z1_b: float) -> float:
    return min(z1_a, z1_b) - max(z0_a, z0_b)


# ---------------------------------------------------------------------------
# Part model
# ---------------------------------------------------------------------------
@dataclass
class Part:
    id: str
    label: str
    kind: str  # furniture | chair | overhang | worktop | wc_tank | wall_mounted | rug | side_table | plant | curtain_* | fixture_* | pendant_model
    polygon: Polygon
    z0: float
    z1: float
    asset_id: str | None = None
    room: str | None = None
    owner: str = "preview"
    blocking: bool = False
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def is_soft(self) -> bool:
        return self.kind == "rug"


def _is_floor_asset(asset: dict[str, Any]) -> bool:
    category = str(asset.get("category") or "")
    if category == "tv":
        return False
    return not (category == "ac" and float(asset.get("height_mm") or 0) <= 500)


def _asset_parts(asset: dict[str, Any]) -> list[Part]:
    """Nominal body plus the procedural parts that stick out beyond it."""
    parts: list[Part] = []
    aid = str(asset["id"])
    label = str(asset.get("label") or aid)
    category = str(asset.get("category") or "")
    catalog_id = str(asset.get("catalog_id") or "")
    cx, cy = _xy(asset["position"])
    w, d, h = float(asset["width_mm"]), float(asset["depth_mm"]), float(asset["height_mm"])
    rot = float(asset.get("rotation_deg") or 0)
    room = asset.get("room_name")
    parts.append(
        Part(
            id=aid,
            label=label,
            kind="furniture",
            polygon=_rect_poly(cx, cy, w, d, rot),
            z0=0.0,
            z1=h,
            asset_id=aid,
            room=room,
            blocking=True,
        )
    )
    if category == "table" and "dining" in catalog_id:
        chair_w = max(440.0, min(500.0, w * 0.20))
        chair_depth = WB_DINING_CHAIR_OUTER_MM - WB_DINING_CHAIR_INNER_MM
        chair_center = (WB_DINING_CHAIR_INNER_MM + WB_DINING_CHAIR_OUTER_MM) / 2.0
        number = 0
        for index in (-1, 0, 1):
            along = index * w * 0.30
            for side in (-1, 1):
                number += 1
                polygon = _wb_local_rect(
                    cx, cy, rot, along, side * (d / 2.0 + chair_center), chair_w, chair_depth
                )
                parts.append(
                    Part(
                        id=f"{aid}:chair{number}",
                        label=f"{label} 餐椅{number}",
                        kind="chair",
                        polygon=polygon,
                        z0=0.0,
                        z1=900.0,
                        asset_id=aid,
                        room=room,
                        blocking=True,
                    )
                )
    elif category == "sofa":
        leg_h = 130.0 if h >= 700.0 else 100.0
        base_h = min(160.0, h * 0.21)
        seat_h = min(160.0, h * 0.20)
        arm_top = min(h * 0.74, leg_h + base_h + seat_h + 135.0)
        polygon = _wb_local_rect(
            cx,
            cy,
            rot,
            w / 2.0 + WB_SOFA_THROW_LOCAL_X_MM,
            WB_SOFA_THROW_Z_MM,
            WB_SOFA_THROW_THICKNESS_MM,
            d * WB_SOFA_THROW_DEPTH_RATIO,
        )
        parts.append(
            Part(
                id=f"{aid}:throw_drape",
                label=f"{label} 扶手搭毯",
                kind="overhang",
                polygon=polygon,
                z0=arm_top - 350.0,
                z1=arm_top - 350.0 + 360.0,
                asset_id=aid,
                room=room,
            )
        )
    elif category == "bed":
        for sign in (-1, 1):
            polygon = _wb_local_rect(
                cx,
                cy,
                rot,
                sign * w * WB_BED_THROW_X_RATIO,
                d * WB_BED_THROW_Z_RATIO,
                WB_BED_THROW_THICKNESS_MM,
                d * WB_BED_THROW_DEPTH_RATIO,
            )
            parts.append(
                Part(
                    id=f"{aid}:throw_drape_{'L' if sign < 0 else 'R'}",
                    label=f"{label} 床尾搭毯",
                    kind="overhang",
                    polygon=polygon,
                    z0=440.0,
                    z1=680.0,
                    asset_id=aid,
                    room=room,
                )
            )
    if category == "cabinet" and (
        catalog_id.startswith("kitchen_base") or catalog_id.startswith("bath_vanity")
    ):
        parts.append(
            Part(
                id=f"{aid}:worktop",
                label=f"{label} 台面",
                kind="worktop",
                polygon=_wb_local_rect(
                    cx, cy, rot, 0.0, 0.0, w, d * (1.0 + 2.0 * WB_WORKTOP_OVERHANG_RATIO)
                ),
                z0=h - 40.0,
                z1=h,
                asset_id=aid,
                room=room,
                blocking=True,
            )
        )
    if category == "toilet":
        parts.append(
            Part(
                id=f"{aid}:tank",
                label=f"{label} 水箱",
                kind="wc_tank",
                polygon=_wb_local_rect(
                    cx, cy, rot, 0.0, d * WB_WC_TANK_Z_RATIO, w * 0.99, WB_WC_TANK_LID_DEPTH_MM
                ),
                z0=h * 0.985 - 15.0,
                z1=h * 0.985 + 15.0,
                asset_id=aid,
                room=room,
                blocking=True,
            )
        )
    return parts


def _wall_mounted_parts(asset: dict[str, Any]) -> list[Part]:
    """TV / wall-split AC geometry exactly as the workbench builds it."""
    parts: list[Part] = []
    aid = str(asset["id"])
    label = str(asset.get("label") or aid)
    category = str(asset.get("category") or "")
    cx, cy = _xy(asset["position"])
    w, d, h = float(asset["width_mm"]), float(asset["depth_mm"]), float(asset["height_mm"])
    rot = float(asset.get("rotation_deg") or 0)
    room = asset.get("room_name")
    if category == "tv":
        parts.append(
            Part(
                id=f"{aid}:body",
                label=f"{label} 机身",
                kind="wall_mounted",
                polygon=_wb_local_rect(cx, cy, rot, 0.0, 4.0, w + 12.0, 34.0),
                z0=WB_TV_CENTER_Y_MM - (h + 12.0) / 2.0,
                z1=WB_TV_CENTER_Y_MM + (h + 12.0) / 2.0,
                asset_id=aid,
                room=room,
                meta={"wall_anchor": False},
            )
        )
        parts.append(
            Part(
                id=f"{aid}:bracket",
                label=f"{label} 壁挂支架",
                kind="wall_mounted",
                polygon=_wb_local_rect(cx, cy, rot, 0.0, 40.0, w * 0.32, 45.0),
                z0=WB_TV_CENTER_Y_MM - h * 0.16,
                z1=WB_TV_CENTER_Y_MM + h * 0.16,
                asset_id=aid,
                room=room,
                meta={"wall_anchor": True},
            )
        )
    elif category == "ac" and h <= 500:
        parts.append(
            Part(
                id=f"{aid}:backplate",
                label=f"{label} 背板",
                kind="wall_mounted",
                polygon=_wb_local_rect(cx, cy, rot, 0.0, d * 0.34, w * 0.82, 30.0),
                z0=WB_AC_CENTER_Y_MM - h * 0.78 / 2.0,
                z1=WB_AC_CENTER_Y_MM + h * 0.78 / 2.0,
                asset_id=aid,
                room=room,
                meta={"wall_anchor": True},
            )
        )
        parts.append(
            Part(
                id=f"{aid}:body",
                label=f"{label} 室内机",
                kind="wall_mounted",
                polygon=_wb_local_rect(cx, cy, rot, 0.0, -d * 0.06, w, d * 0.82),
                z0=WB_AC_CENTER_Y_MM - h / 2.0,
                z1=WB_AC_CENTER_Y_MM + h / 2.0,
                asset_id=aid,
                room=room,
                meta={"wall_anchor": False},
            )
        )
        front_center = (-0.535 * d - 6.0 + (-0.07 * d)) / 2.0
        front_depth = (-0.07 * d) - (-0.535 * d - 6.0)
        parts.append(
            Part(
                id=f"{aid}:front",
                label=f"{label} 前面板",
                kind="wall_mounted",
                polygon=_wb_local_rect(cx, cy, rot, 0.0, front_center, w * 0.975, front_depth),
                z0=WB_AC_CENTER_Y_MM + h * 0.06 - h * 0.78 / 2.0,
                z1=WB_AC_CENTER_Y_MM + h * 0.06 + h * 0.78 / 2.0,
                asset_id=aid,
                room=room,
                meta={"wall_anchor": False},
            )
        )
    return parts


# ---------------------------------------------------------------------------
# Report collector
# ---------------------------------------------------------------------------
class Report:
    def __init__(self, title: str = "", whitelist_registry: dict[str, Any] | None = None) -> None:
        self.title = title
        self.violations: list[dict[str, Any]] = []
        self.whitelisted: list[dict[str, Any]] = []
        self._seen: set[tuple[Any, ...]] = set()
        registry = (
            whitelist_registry if whitelist_registry is not None else load_whitelist_registry()
        )
        self.registry_version = str(registry.get("version") or "")
        self.registry_entries: dict[str, dict[str, Any]] = {
            str(entry.get("category")): entry for entry in registry.get("entries") or []
        }

    def violation(
        self,
        *,
        room: str,
        objects: list[str],
        vtype: str,
        severity: str,
        owner: str,
        penetration_mm: float | None = None,
        overlap_area_mm2: float | None = None,
        suggestion: str = "",
        evidence: dict[str, Any] | None = None,
    ) -> None:
        key = (
            room,
            tuple(objects),
            vtype,
            severity,
            round(penetration_mm or 0.0, 1),
            round(overlap_area_mm2 or 0.0),
        )
        if key in self._seen:
            return
        self._seen.add(key)
        self.violations.append(
            {
                "room": room,
                "objects": list(objects),
                "type": vtype,
                "severity": severity,
                "penetration_mm": None
                if penetration_mm is None
                else round(float(penetration_mm), 2),
                "overlap_area_mm2": None
                if overlap_area_mm2 is None
                else round(float(overlap_area_mm2), 1),
                "owner": owner,
                "suggestion": suggestion,
                "evidence": evidence or {},
            }
        )

    def whitelist(
        self,
        *,
        room: str,
        objects: list[str],
        category: str,
        detail: str,
        area_mm2: float | None = None,
    ) -> None:
        key = ("wl", room, tuple(objects), category)
        if key in self._seen:
            return
        self._seen.add(key)
        entry = self.registry_entries.get(category)
        self.whitelisted.append(
            {
                "room": room,
                "objects": list(objects),
                "type": "design_overlap",
                "category": category,
                "overlap_area_mm2": None if area_mm2 is None else round(float(area_mm2), 1),
                "detail": detail,
                "owner": str((entry or {}).get("owner") or "UNREGISTERED"),
                "reason": str((entry or {}).get("reason") or ""),
                "expires_at": str((entry or {}).get("expires_at") or ""),
                "registered": entry is not None,
            }
        )


# ---------------------------------------------------------------------------
# Audit context
# ---------------------------------------------------------------------------
class AuditContext:
    def __init__(
        self, payload: dict[str, Any], *, curtain_rule: str = "workbench", title: str = ""
    ) -> None:
        self.payload = payload
        self.report = Report(title, load_whitelist_registry())
        self.curtain_rule = curtain_rule
        construction = payload.get("construction") or {}
        render = payload.get("render") or {}
        self.walls: list[dict[str, Any]] = list(construction.get("walls") or [])
        self.openings: list[dict[str, Any]] = list(construction.get("openings") or [])
        self.rooms: list[dict[str, Any]] = list(
            construction.get("rooms") or render.get("rooms") or []
        )
        self.assets: list[dict[str, Any]] = list(render.get("assets") or [])
        self.ceiling_zones: list[dict[str, Any]] = list(render.get("ceiling_zones") or [])
        self.fixtures: list[dict[str, Any]] = list(render.get("light_fixtures") or [])
        self.wall_height = float(render.get("wall_height_mm") or 2800)
        self.width_mm = float(payload.get("width_mm") or 0)
        self.height_mm = float(payload.get("height_mm") or 0)
        self.walls_by_id = {str(wall.get("id")): wall for wall in self.walls}
        self.room_polygons: dict[str, Polygon] = {
            str(room.get("name")): _poly([_xy(point) for point in room.get("boundary") or []])
            for room in self.rooms
        }
        self.room_order = [str(room.get("name")) for room in self.rooms]
        self.wall_polys: list[tuple[str, Polygon]] = []
        for wall in self.walls:
            polygon = self._wall_polygon(wall)
            if polygon is not None and polygon.area > 0:
                self.wall_polys.append((str(wall.get("id")), polygon))
        self.door_zones: list[dict[str, Any]] = []
        self.opening_polys: dict[str, Polygon] = {}
        self.opening_z: dict[str, tuple[float, float]] = {}
        for opening in self.openings:
            host = self.walls_by_id.get(str(opening.get("host_wall_id") or ""))
            if host is None:
                continue
            self.opening_polys[str(opening.get("id"))] = self._opening_volume_polygon(opening, host)
            self.opening_z[str(opening.get("id"))] = self._opening_z(opening)
            if opening.get("kind") == "door":
                for side in (1, -1):
                    zone = self._door_zone(opening, host, side)
                    if zone is not None:
                        self.door_zones.append(
                            {"id": str(opening.get("id")), "side": side, "polygon": zone}
                        )

    # -- primitive geometry -------------------------------------------------
    @staticmethod
    def _wall_polygon(wall: dict[str, Any]) -> Polygon | None:
        if wall.get("renderable") is False:
            return None
        ax, ay = _xy(wall["start"])
        bx, by = _xy(wall["end"])
        length = math.hypot(bx - ax, by - ay)
        if length <= 1e-9:
            return None
        ux, uy = (bx - ax) / length, (by - ay) / length
        nx, ny = -uy, ux
        half = float(wall.get("width_mm") or 0) / 2.0
        start_offset = float(wall.get("trim_start_mm") or 0)
        end_offset = length - float(wall.get("trim_end_mm") or 0)
        if end_offset - start_offset <= 1e-6 or half <= 0:
            return None
        corners = [
            (ax + ux * along + nx * across, ay + uy * along + ny * across)
            for along, across in (
                (start_offset, half),
                (end_offset, half),
                (end_offset, -half),
                (start_offset, -half),
            )
        ]
        return _poly(corners)

    @staticmethod
    def _opening_interval(opening: dict[str, Any], wall: dict[str, Any]) -> dict[str, float]:
        ax, ay = _xy(wall["start"])
        bx, by = _xy(wall["end"])
        length = math.hypot(bx - ax, by - ay)
        ux, uy = (bx - ax) / length, (by - ay) / length
        px, py = _xy(opening["position"])
        centre = (px - ax) * ux + (py - ay) * uy
        half = float(opening["width_mm"]) / 2.0
        return {
            "ax": ax,
            "ay": ay,
            "ux": ux,
            "uy": uy,
            "length": length,
            "centre": centre,
            "low": centre - half,
            "high": centre + half,
        }

    def _opening_volume_polygon(self, opening: dict[str, Any], wall: dict[str, Any]) -> Polygon:
        geometry = self._opening_interval(opening, wall)
        nx, ny = -geometry["uy"], geometry["ux"]
        half = float(wall.get("width_mm") or 0) / 2.0
        corners = [
            (
                geometry["ax"] + geometry["ux"] * along + nx * across,
                geometry["ay"] + geometry["uy"] * along + ny * across,
            )
            for along, across in (
                (geometry["low"], half),
                (geometry["high"], half),
                (geometry["high"], -half),
                (geometry["low"], -half),
            )
        ]
        return _poly(corners)

    def opening_prism(self, opening: dict[str, Any], extra_across_mm: float) -> Polygon | None:
        """Opening interval extruded through the wall plus ``extra_across_mm`` on both faces."""
        host = self.walls_by_id.get(str(opening.get("host_wall_id") or ""))
        if host is None:
            return None
        geometry = self._opening_interval(opening, host)
        nx, ny = -geometry["uy"], geometry["ux"]
        half = float(host.get("width_mm") or 0) / 2.0 + extra_across_mm
        corners = [
            (
                geometry["ax"] + geometry["ux"] * along + nx * across,
                geometry["ay"] + geometry["uy"] * along + ny * across,
            )
            for along, across in (
                (geometry["low"], half),
                (geometry["high"], half),
                (geometry["high"], -half),
                (geometry["low"], -half),
            )
        ]
        return _poly(corners)

    @staticmethod
    def _opening_z(opening: dict[str, Any]) -> tuple[float, float]:
        if opening.get("kind") == "door":
            return 0.0, float(opening.get("height_mm") or 2100)
        sill = opening.get("sill_height_mm")
        sill_mm = WB_CURTAIN_DEFAULT_SILL_MM if sill is None else float(sill)
        return sill_mm, sill_mm + float(opening.get("height_mm") or 1420)

    def _door_zone(
        self, opening: dict[str, Any], wall: dict[str, Any], side: int
    ) -> Polygon | None:
        geometry = self._opening_interval(opening, wall)
        nx, ny = -geometry["uy"], geometry["ux"]
        width = float(opening["width_mm"])
        half = float(wall.get("width_mm") or 0) / 2.0
        inner = side * half
        outer = side * (half + width)
        corners = [
            (
                geometry["ax"] + geometry["ux"] * along + nx * across,
                geometry["ay"] + geometry["uy"] * along + ny * across,
            )
            for along, across in (
                (geometry["low"], inner),
                (geometry["high"], inner),
                (geometry["high"], outer),
                (geometry["low"], outer),
            )
        ]
        polygon = _poly(corners)
        return polygon if polygon.is_valid and polygon.area > 0 else None

    def room_clear_faces(self, room: dict[str, Any]) -> tuple[float, float, float, float]:
        xs = [float(point["x_mm"]) for point in room["boundary"]]
        ys = [float(point["y_mm"]) for point in room["boundary"]]
        min_x, max_x, min_y, max_y = min(xs), max(xs), min(ys), max(ys)
        left = right = bottom = top = 0.0
        for wall in self.walls:
            if wall.get("renderable") is False:
                continue
            half = float(wall.get("width_mm") or 0) / 2.0
            ax, ay = _xy(wall["start"])
            bx, by = _xy(wall["end"])
            if ax == bx:
                low, high = sorted((ay, by))
                if min(high, max_y) - max(low, min_y) > 1:
                    if abs(ax - min_x) <= 1:
                        left = max(left, half)
                    if abs(ax - max_x) <= 1:
                        right = max(right, half)
            elif ay == by:
                low, high = sorted((ax, bx))
                if min(high, max_x) - max(low, min_x) > 1:
                    if abs(ay - min_y) <= 1:
                        bottom = max(bottom, half)
                    if abs(ay - max_y) <= 1:
                        top = max(top, half)
        return (min_x + left, max_x - right, min_y + bottom, max_y - top)

    def room_at(self, x: float, y: float) -> str:
        point = Point(x, y)
        for name in self.room_order:
            polygon = self.room_polygons[name]
            if polygon.covers(point):
                return name
        best_name = "全屋"
        best_distance = float("inf")
        for name in self.room_order:
            distance = self.room_polygons[name].distance(point)
            if distance < best_distance:
                best_distance = distance
                best_name = name
        return best_name

    def room_for_polygon(self, polygon: Polygon) -> str:
        centroid = polygon.centroid
        return self.room_at(centroid.x, centroid.y)

    def room_for_asset(self, asset: dict[str, Any]) -> str:
        name = asset.get("room_name")
        if name and str(name) in self.room_polygons:
            return str(name)
        cx, cy = _xy(asset["position"])
        return self.room_at(cx, cy)

    def area_outside_rooms(self, polygon: Polygon) -> float:
        if not self.room_polygons:
            return 0.0
        covered = 0.0
        for room_polygon in self.room_polygons.values():
            if polygon.intersects(room_polygon):
                covered += float(polygon.intersection(room_polygon).area)
        return max(0.0, float(polygon.area) - covered)


# ---------------------------------------------------------------------------
# Individual checks
# ---------------------------------------------------------------------------
def _wall_severity(depth: float) -> str:
    if depth >= 10.0:
        return "S1"
    if depth > 1.0:
        return "S2"
    return "S3"


def _furniture_severity(area: float, depth: float) -> str:
    if area >= 2500.0 or depth >= 10.0:
        return "S1"
    if area >= 100.0 or depth > 1.0:
        return "S2"
    return "S3"


def _door_severity(area: float, depth: float) -> str:
    if area >= 20000.0 or depth >= 50.0:
        return "S1"
    return "S2"


def _check_walls_and_openings(ctx: AuditContext) -> None:
    report = ctx.report
    # zero-length / degenerate renderable walls
    for wall in ctx.walls:
        if wall.get("renderable") is False:
            continue
        ax, ay = _xy(wall["start"])
        bx, by = _xy(wall["end"])
        if math.hypot(bx - ax, by - ay) <= 1.0:
            report.violation(
                room="全屋",
                objects=[str(wall.get("id"))],
                vtype="wall_zero_length",
                severity="S1",
                owner="preview",
                penetration_mm=None,
                overlap_area_mm2=0.0,
                suggestion="删除或合并零长度墙段后重新归一化墙拓扑。",
            )
    for index, (first_id, first) in enumerate(ctx.wall_polys):
        for second_id, second in ctx.wall_polys[index + 1 :]:
            area, depth = _overlap(first, second)
            if area > AREA_EPS_MM2 and depth > DEPTH_EPS_MM:
                intersection = first.intersection(second)
                report.violation(
                    room=ctx.room_for_polygon(intersection),
                    objects=[first_id, second_id],
                    vtype="wall_wall_overlap",
                    severity="S1",
                    owner="preview",
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion="按节点类型修剪 trim_start/trim_end，使墙体实体两两不相交。",
                )
    # openings
    projected: list[tuple[str, str, float, float]] = []
    for opening in ctx.openings:
        oid = str(opening.get("id"))
        host_id = str(opening.get("host_wall_id") or "")
        host = ctx.walls_by_id.get(host_id)
        if host is None:
            report.violation(
                room="全屋",
                objects=[oid],
                vtype="opening_missing_host",
                severity="S1",
                owner="preview",
                suggestion="将洞口吸附到宿主墙中心线并写入 host_wall_id。",
            )
            continue
        geometry = ctx._opening_interval(opening, host)
        if (
            geometry["low"] < float(host.get("trim_start_mm") or 0) - 1.0
            or geometry["high"] > geometry["length"] - float(host.get("trim_end_mm") or 0) + 1.0
        ):
            report.violation(
                room=ctx.room_at(*_xy(opening["position"])),
                objects=[oid, host_id],
                vtype="opening_outside_wall_extent",
                severity="S1",
                owner="preview",
                penetration_mm=None,
                overlap_area_mm2=0.0,
                suggestion="洞口超出宿主墙修剪后的渲染范围，向墙中段平移或缩短洞口。",
            )
        projected.append((oid, host_id, geometry["centre"], float(opening["width_mm"])))
        _, z1 = ctx._opening_z(opening)
        if z1 > ctx.wall_height + 1.0:
            report.violation(
                room=ctx.room_at(*_xy(opening["position"])),
                objects=[oid],
                vtype="opening_exceeds_wall_height",
                severity="S2",
                owner="preview",
                penetration_mm=z1 - ctx.wall_height,
                overlap_area_mm2=None,
                suggestion="洞口顶标高超过墙高，降低窗/门高度或提高层高。",
            )
    for index, (first_id, host_id, first_centre, first_width) in enumerate(projected):
        for second_id, other_host, second_centre, second_width in projected[index + 1 :]:
            if host_id != other_host:
                continue
            gap = abs(first_centre - second_centre) - (first_width + second_width) / 2.0
            if gap < -1.0:
                report.violation(
                    room=ctx.room_for_polygon(
                        ctx.opening_polys.get(first_id, ctx.opening_polys[second_id])
                    ),
                    objects=[first_id, second_id],
                    vtype="opening_overlap",
                    severity="S1",
                    owner="preview",
                    penetration_mm=-gap,
                    overlap_area_mm2=None,
                    suggestion="同墙洞口重叠，平移其中一个洞口使净距 ≥ 100 mm。",
                )
            elif gap < 100.0:
                report.violation(
                    room=ctx.room_for_polygon(
                        ctx.opening_polys.get(first_id, ctx.opening_polys[second_id])
                    ),
                    objects=[first_id, second_id],
                    vtype="opening_too_close",
                    severity="S2",
                    owner="preview",
                    penetration_mm=100.0 - gap,
                    overlap_area_mm2=None,
                    suggestion="同墙洞口净距不足 100 mm，易造成过梁/窗间墙过短。",
                )


def _check_floor_furniture(ctx: AuditContext) -> None:
    report = ctx.report
    for asset in ctx.assets:
        if not _is_floor_asset(asset):
            continue
        aid = str(asset["id"])
        room = ctx.room_for_asset(asset)
        parts = _asset_parts(asset)
        main = parts[0]
        # 1) walls (trim-aware solids)
        for part in parts:
            for wall_id, wall_polygon in ctx.wall_polys:
                area, depth = _overlap(part.polygon, wall_polygon)
                if area > AREA_EPS_MM2 and depth > DEPTH_EPS_MM:
                    extra = "" if part.kind == "furniture" else f"（{part.label} 外伸部）"
                    report.violation(
                        room=room,
                        objects=[aid, wall_id],
                        vtype="furniture_wall",
                        severity=_wall_severity(depth),
                        owner="preview",
                        penetration_mm=depth,
                        overlap_area_mm2=area,
                        suggestion=f"{part.label}{extra} 穿入 {wall_id} {depth:.1f} mm：沿远离该墙方向平移 ≥ {math.ceil(depth + 20)} mm。",
                        evidence={"part": part.id},
                    )
        # 2) room containment
        outside = ctx.area_outside_rooms(main.polygon)
        if outside > AREA_EPS_MM2:
            report.violation(
                room=room,
                objects=[aid],
                vtype="furniture_outside_room",
                severity="S1" if outside > 2500 else "S2",
                owner="preview",
                penetration_mm=None,
                overlap_area_mm2=outside,
                suggestion="家具主体超出房间轮廓（穿墙或落在室外），移回房间净空内。",
            )
        # 3) door approach zones
        for part in parts:
            if not part.blocking:
                continue
            for zone in ctx.door_zones:
                area, depth = _overlap(part.polygon, zone["polygon"])
                if area > DOOR_OVERLAP_FLAG_MM2 and depth > DEPTH_EPS_MM:
                    report.violation(
                        room=room,
                        objects=[aid, zone["id"]],
                        vtype="furniture_door",
                        severity=_door_severity(area, depth),
                        owner="preview",
                        penetration_mm=depth,
                        overlap_area_mm2=area,
                        suggestion=f"{part.label} 侵入 {zone['id']} 门扇/通行净空区（side={zone['side']}）{depth:.0f} mm：沿墙滑动或移出该净空方形。",
                        evidence={"part": part.id, "side": zone["side"]},
                    )
        # 4) window reveal keep-clear: taller-than-sill pieces standing in front of a window
        for part in parts:
            for opening in ctx.openings:
                if opening.get("kind") != "window" or opening.get("eligible_for_blender") is False:
                    continue
                oid = str(opening.get("id"))
                z0, z1 = ctx.opening_z[oid]
                if part.z1 <= z0 + 1.0 or _z_overlap(part.z0, part.z1, z0, z1) <= 1.0:
                    continue
                prism = ctx.opening_prism(opening, WINDOW_REVEAL_CLEARANCE_MM)
                if prism is None:
                    continue
                area, depth = _overlap(part.polygon, prism)
                if area > 100.0 and depth > 1.0:
                    report.violation(
                        room=room,
                        objects=[aid, oid],
                        vtype="furniture_blocks_window",
                        severity="S1" if depth >= 50.0 else "S2",
                        owner="preview",
                        penetration_mm=depth,
                        overlap_area_mm2=area,
                        suggestion=(
                            f"{part.label} 顶高 {part.z1:.0f} mm 高于窗台 {z0:.0f} mm，并进入窗 {oid} 前 "
                            f"{WINDOW_REVEAL_CLEARANCE_MM:.0f} mm 揭示区 {depth:.0f} mm：移开家具、降低高度或调换床头朝向（避窗墙）。"
                        ),
                        evidence={"part": part.id},
                    )


def _check_furniture_furniture(ctx: AuditContext, floor_parts: list[Part]) -> None:
    report = ctx.report
    for index, first in enumerate(floor_parts):
        for second in floor_parts[index + 1 :]:
            if first.asset_id == second.asset_id:
                continue
            if _z_overlap(first.z0, first.z1, second.z0, second.z1) <= 1.0:
                continue
            area, depth = _overlap(first.polygon, second.polygon)
            if area > FURNITURE_OVERLAP_FLAG_MM2 and depth > DEPTH_EPS_MM:
                severity = _furniture_severity(area, depth)
                report.violation(
                    room=first.room or ctx.room_for_polygon(first.polygon),
                    objects=[first.asset_id or first.id, second.asset_id or second.id],
                    vtype="furniture_furniture",
                    severity=severity,
                    owner="preview",
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion=f"{first.label} 与 {second.label} 实体重叠：沿分离轴平移 ≥ {math.ceil(depth + 20)} mm 或重新排布。",
                    evidence={"parts": [first.id, second.id]},
                )


def _check_wall_mounted(ctx: AuditContext) -> list[Part]:
    report = ctx.report
    mounted_parts: list[Part] = []
    floor_parts: list[Part] = []
    for asset in ctx.assets:
        if _is_floor_asset(asset):
            floor_parts.extend(_asset_parts(asset))
        else:
            mounted_parts.extend(_wall_mounted_parts(asset))
    for part in mounted_parts:
        room = part.room or ctx.room_for_polygon(part.polygon)
        is_anchor = bool(part.meta.get("wall_anchor"))
        # walls
        for wall_id, wall_polygon in ctx.wall_polys:
            area, depth = _overlap(part.polygon, wall_polygon)
            if area <= AREA_EPS_MM2 or depth <= DEPTH_EPS_MM:
                continue
            if is_anchor:
                if part.kind == "wall_mounted" and part.id.endswith(":bracket"):
                    report.whitelist(
                        room=room,
                        objects=[part.id, wall_id],
                        category="tv_wall_bracket_anchor",
                        detail=f"电视壁挂支架按安装锚入墙体 {depth:.1f} mm（设计性锚固，非穿模）",
                        area_mm2=area,
                    )
                elif part.id.endswith(":backplate"):
                    if depth <= 1.0:
                        report.whitelist(
                            room=room,
                            objects=[part.id, wall_id],
                            category="ac_backplate_flush",
                            detail=f"空调背板贴墙安装，压入量 {depth:.2f} mm（≤1 mm 安装公差）",
                            area_mm2=area,
                        )
                    else:
                        report.violation(
                            room=room,
                            objects=[part.id, wall_id],
                            vtype="wall_mounted_wall",
                            severity=_wall_severity(depth),
                            owner="preview",
                            penetration_mm=depth,
                            overlap_area_mm2=area,
                            suggestion=f"{part.label} 压入 {wall_id} {depth:.1f} mm：调整壁挂件离墙距离至背板外沿与墙面齐平。",
                        )
                continue
            report.violation(
                room=room,
                objects=[part.id, wall_id],
                vtype="wall_mounted_wall",
                severity=_wall_severity(depth),
                owner="preview",
                penetration_mm=depth,
                overlap_area_mm2=area,
                suggestion=f"{part.label} 穿入 {wall_id} {depth:.1f} mm：调整壁挂中心或离墙距离。",
            )
        # flush / floating gap for anchor plates that do not touch a wall
        if is_anchor:
            nearest = min(
                (wall_polygon.distance(part.polygon) for _, wall_polygon in ctx.wall_polys),
                default=0.0,
            )
            touching = any(
                _overlap(part.polygon, wall_polygon)[0] > AREA_EPS_MM2
                for _, wall_polygon in ctx.wall_polys
            )
            if not touching and nearest > 1.0:
                severity = "S2" if nearest > 15.0 else "S3"
                report.violation(
                    room=room,
                    objects=[part.id],
                    vtype="wall_mounted_floating",
                    severity=severity,
                    owner="preview",
                    penetration_mm=nearest,
                    overlap_area_mm2=None,
                    suggestion=f"{part.label} 离墙面 {nearest:.1f} mm，未贴合：调整壁挂件中心使安装板贴墙。",
                )
        # openings (door / window volumes)
        for opening in ctx.openings:
            oid = str(opening.get("id"))
            polygon = ctx.opening_prism(opening, WALL_MOUNTED_REVEAL_CLEARANCE_MM)
            if polygon is None:
                continue
            z0, z1 = ctx.opening_z[oid]
            if _z_overlap(part.z0, part.z1, z0, z1) <= 1.0:
                continue
            area, depth = _overlap(part.polygon, polygon)
            if area > AREA_EPS_MM2 and depth > DEPTH_EPS_MM:
                report.violation(
                    room=room,
                    objects=[part.id, oid],
                    vtype="wall_mounted_opening",
                    severity="S1",
                    owner="preview",
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion=f"{part.label} 与洞口 {oid} 在立面范围重叠（壁挂件前 300 mm 揭示区）：沿墙移动壁挂件避开洞口及其 150 mm 边距。",
                )
        # ceiling
        if part.z1 > ctx.wall_height + 1.0:
            report.violation(
                room=room,
                objects=[part.id],
                vtype="wall_mounted_ceiling",
                severity="S2",
                owner="preview",
                penetration_mm=part.z1 - ctx.wall_height,
                overlap_area_mm2=None,
                suggestion=f"{part.label} 顶标高 {part.z1:.0f} mm 超过墙高 {ctx.wall_height:.0f} mm。",
            )
    # wall-mounted vs floor furniture and vs curtains (curtains are added later)
    ctx._mounted_parts = mounted_parts  # type: ignore[attr-defined]
    ctx._floor_parts = floor_parts  # type: ignore[attr-defined]
    return mounted_parts


def _workbench_decor(ctx: AuditContext) -> list[Part]:
    """Mirror addDecorations / addSideTableVignette / addCurtains / addLightFixture."""
    parts: list[Part] = []
    # --- rugs, side tables, plants ---------------------------------------
    plant_budget = 3
    for asset in ctx.assets:
        if (
            asset.get("provenance") == "catalog_placeholder"
            and float(asset.get("confidence") or 0.0) < 0.55
        ):
            continue
        category = str(asset.get("category") or "")
        aid = str(asset["id"])
        label = str(asset.get("label") or aid)
        room = ctx.room_for_asset(asset)
        x, y = _xy(asset["position"])
        angle_deg = float(asset.get("rotation_deg") or 0.0)
        angle = math.radians(angle_deg)
        width, depth = float(asset["width_mm"]), float(asset["depth_mm"])
        catalog_id = str(asset.get("catalog_id") or "")
        is_sofa = category == "sofa"
        is_coffee = "coffee" in catalog_id
        is_dining = category == "table" and "dining" in catalog_id and not is_coffee
        # Patched addDecorations: rugs under sofas and dining tables only;
        # coffee_table_stone no longer stacks a second living rug.
        if is_sofa or is_dining:
            if is_dining:
                rug_w, rug_d = max(1700.0, width * 1.35), max(1700.0, depth * 2.30)
                offset_x, offset_y = 0.0, 0.0
            else:
                rug_w, rug_d = max(1900.0, width * 1.28), max(1400.0, depth * 1.90)
                offset_x, offset_y = _wb_to_world(0.0, 0.0, angle_deg, 0.0, -depth * 0.62)
            if abs(math.sin(angle)) >= 0.7:
                rug_w, rug_d = rug_d, rug_w
            rug_center = (x + offset_x, y + offset_y)
            parts.append(
                Part(
                    id=f"rug_{aid}",
                    label=f"地毯（{label}）",
                    kind="rug",
                    polygon=_rect_poly(rug_center[0], rug_center[1], rug_w, rug_d, 0.0),
                    z0=0.0,
                    z1=WB_RUG_FIELD_MM,
                    asset_id=f"rug_{aid}",
                    room=room,
                    owner="workbench.js",
                    blocking=False,
                    meta={"anchor": aid, "is_dining": is_dining},
                )
            )
        if plant_budget > 0 and category == "sofa":
            plant_budget -= 1
            tx, ty = _wb_to_world(
                x,
                y,
                angle_deg,
                width / 2.0 + WB_SIDE_TABLE_SIDE_MM,
                depth / 2.0 - WB_SIDE_TABLE_FRONT_MM,
            )
            table = Part(
                id=f"decor_side_table_{aid}",
                label="橡木边几",
                kind="side_table",
                polygon=_rect_poly(
                    tx,
                    ty,
                    WB_SIDE_TABLE_W_MM,
                    WB_SIDE_TABLE_D_MM,
                    angle_deg + WB_SIDE_TABLE_YAW_DEG,
                    wb=True,
                ),
                z0=0.0,
                z1=WB_SIDE_TABLE_TOP_MM,
                asset_id=f"decor_side_table_{aid}",
                room=room,
                blocking=True,
                meta={"anchor": aid},
            )
            parts.append(table)
            px, py = _wb_to_world(tx, ty, angle_deg, WB_PLANT_OFFSET_MM[0], WB_PLANT_OFFSET_MM[1])
            parts.append(
                Part(
                    id=f"plant_{aid}",
                    label="多肉盆栽",
                    kind="plant",
                    polygon=_rect_poly(
                        px,
                        py,
                        WB_PLANT_MODEL_PLAN_MM[0],
                        WB_PLANT_MODEL_PLAN_MM[1],
                        angle_deg + WB_PLANT_YAW_DEG,
                        wb=True,
                    ),
                    z0=WB_SIDE_TABLE_TOP_MM,
                    z1=WB_SIDE_TABLE_TOP_MM + WB_PLANT_HEIGHT_MM,
                    asset_id=f"plant_{aid}",
                    room=room,
                    meta={"anchor": aid, "table": table.id},
                )
            )
    # --- curtains ----------------------------------------------------------
    for opening in ctx.openings:
        if opening.get("kind") == "door" or opening.get("eligible_for_blender") is False:
            continue
        oid = str(opening.get("id"))
        x, y = _xy(opening["position"])
        width = min(3200.0, float(opening["width_mm"]))
        height = float(opening.get("height_mm") or 1420)
        sill = opening.get("sill_height_mm")
        sill_mm = WB_CURTAIN_DEFAULT_SILL_MM if sill is None else float(sill)
        top = sill_mm + height
        angle_deg = float(opening.get("rotation_deg") or 0.0)
        host = ctx.walls_by_id.get(str(opening.get("host_wall_id") or ""))
        host_width_mm = float(
            (host or {}).get("width_mm") or (host or {}).get("thickness_mm") or WB_CURTAIN_DEFAULT_WALL_MM
        )
        half_thickness = host_width_mm / 2.0
        # Mirrors workbench.js insideOffset(): probes the wall normal
        # rotatePlan(0, ±1, angle) and offsets half host-wall thickness + 72 mm
        # (pleat amplitude 52 mm + 20 mm air gap).  "clear" is a what-if mode
        # that adds 80 mm beyond the inner wall face.
        candidates = [
            _wb_to_world(0.0, 0.0, angle_deg, 0.0, 350.0),
            _wb_to_world(0.0, 0.0, angle_deg, 0.0, -350.0),
        ]
        chosen = candidates[0]
        for candidate in candidates:
            probe = Point(x + candidate[0], y + candidate[1])
            if any(polygon.contains(probe) for polygon in ctx.room_polygons.values()):
                chosen = candidate
                break
        unit_x, unit_y = chosen[0] / 350.0, chosen[1] / 350.0
        distance = (
            half_thickness + WB_CURTAIN_INSIDE_EXTRA_MM
            if ctx.curtain_rule == "workbench"
            else half_thickness + WB_CURTAIN_FACE_CLEARANCE_MM
        )
        world_dx, world_dy = unit_x * distance, unit_y * distance
        local_dx, local_dz = _wb_to_world(0.0, 0.0, -angle_deg, world_dx, world_dy)
        inward = -1.0 if local_dz < 0 else 1.0
        owner = "workbench.js"
        room = ctx.room_at(x + unit_x * 400.0, y + unit_y * 400.0)
        rod_y = top + WB_CURTAIN_ROD_ABOVE_TOP_MM
        panel_top = rod_y - 15.0
        panel_bottom = WB_CURTAIN_PANEL_BOTTOM_MM
        curtain_meta = {"opening": oid, "rule": ctx.curtain_rule}
        # Lateral limits mirror workbench.js curtainSideLimits/curtainLayout:
        # nearest adjacent opening on the same host wall or host-wall corner.
        tangent_x, tangent_y = _wb_to_world(0.0, 0.0, angle_deg, 1.0, 0.0)

        def along_wall(
            wx: float, wy: float, _x: float = x, _y: float = y,
            _tx: float = tangent_x, _ty: float = tangent_y,
        ) -> float:
            return (wx - _x) * _tx + (wy - _y) * _ty

        left_limit = right_limit = float("inf")
        if host is not None:
            start_along = along_wall(float(host["start"]["x_mm"]), float(host["start"]["y_mm"]))
            end_along = along_wall(float(host["end"]["x_mm"]), float(host["end"]["y_mm"]))
            wall_low, wall_high = min(start_along, end_along), max(start_along, end_along)
            if wall_low < 0:
                left_limit = min(left_limit, -wall_low)
            if wall_high > 0:
                right_limit = min(right_limit, wall_high)
        half_own = float(opening["width_mm"]) / 2.0
        for other in ctx.openings:
            if str(other.get("id")) == oid:
                continue
            if host is None or str(other.get("host_wall_id") or "") != str(host.get("id")):
                continue
            ox, oy = _xy(other["position"])
            other_angle = float(other.get("rotation_deg") or 0.0)
            otx, oty = _wb_to_world(0.0, 0.0, other_angle, 1.0, 0.0)
            half_other = float(other.get("width_mm") or 0.0) / 2.0
            edge_a = along_wall(ox + otx * half_other, oy + oty * half_other)
            edge_b = along_wall(ox - otx * half_other, oy - oty * half_other)
            other_low, other_high = min(edge_a, edge_b), max(edge_a, edge_b)
            if other_high <= -half_own:
                left_limit = min(left_limit, -other_high)
            elif other_low >= half_own:
                right_limit = min(right_limit, other_low)

        def side_layout(limit_mm: float, _width: float = width) -> tuple[float, float, float, float, float]:
            if math.isfinite(limit_mm):
                cap = max(0.0, limit_mm - WB_CURTAIN_SIDE_CLEARANCE_MM)
                finial = min(WB_CURTAIN_FINIAL_RADIUS_MM, max(0.0, cap - _width / 2.0))
                rod_half = min(_width / 2.0 + WB_CURTAIN_ROD_EXTRA_MM / 2.0, max(0.0, cap - finial))
                panel_half = min(_width * WB_CURTAIN_PANEL_FRAC / 2.0, max(0.0, cap))
                panel_center = min(_width / 2.0 + WB_CURTAIN_PANEL_SHIFT_MM, max(0.0, cap - panel_half))
            else:
                cap = float("inf")
                finial = WB_CURTAIN_FINIAL_RADIUS_MM
                rod_half = _width / 2.0 + WB_CURTAIN_ROD_EXTRA_MM / 2.0
                panel_half = _width * WB_CURTAIN_PANEL_FRAC / 2.0
                panel_center = _width / 2.0 + WB_CURTAIN_PANEL_SHIFT_MM
            return cap, finial, rod_half, panel_half, panel_center

        cap_l, finial_l, rod_l, panel_half_l, panel_center_l = side_layout(left_limit)
        cap_r, finial_r, rod_r, panel_half_r, panel_center_r = side_layout(right_limit)
        symmetric_cap = min(cap_l, cap_r)
        sheer_width = width * WB_CURTAIN_SHEER_FRAC
        if math.isfinite(symmetric_cap):
            sheer_width = min(sheer_width, 2.0 * symmetric_cap)

        def add_curtain_part(
            part_id: str,
            label: str,
            kind: str,
            local_cx: float,
            local_cz: float,
            w: float,
            d: float,
            z0: float,
            z1: float,
            *,
            _x: float = x,
            _y: float = y,
            _angle: float = angle_deg,
            _room: str = room,
            _owner: str = owner,
            _meta: dict[str, Any] | None = None,
        ) -> None:
            meta = dict(_meta or {})
            parts.append(
                Part(
                    id=part_id,
                    label=label,
                    kind=kind,
                    polygon=_wb_local_rect(_x, _y, _angle, local_cx, local_cz, w, d),
                    z0=z0,
                    z1=z1,
                    asset_id=part_id,
                    room=_room,
                    owner=_owner,
                    meta=meta,
                )
            )

        rod_length = rod_l + rod_r
        add_curtain_part(
            f"curtain_rod_{oid}",
            f"窗帘杆（{oid}）",
            "curtain_rod",
            local_dx + (rod_r - rod_l) / 2.0,
            local_dz,
            rod_length,
            WB_CURTAIN_ROD_RADIUS_MM * 2.0,
            rod_y - WB_CURTAIN_ROD_RADIUS_MM,
            rod_y + WB_CURTAIN_ROD_RADIUS_MM,
            _meta=curtain_meta,
        )
        for sign, finial, rod_half, panel_half, panel_center in (
            (-1, finial_l, rod_l, panel_half_l, panel_center_l),
            (1, finial_r, rod_r, panel_half_r, panel_center_r),
        ):
            tag = "L" if sign < 0 else "R"
            if finial > 0.5:
                add_curtain_part(
                    f"curtain_finial_{oid}_{tag}",
                    f"窗帘杆头（{oid}）",
                    "curtain_finial",
                    local_dx + sign * rod_half,
                    local_dz,
                    finial * 2.0,
                    finial * 2.0,
                    rod_y - finial,
                    rod_y + finial,
                    _meta=curtain_meta,
                )
            if panel_half * 2.0 > 1.0:
                add_curtain_part(
                    f"curtain_panel_{oid}_{tag}",
                    f"亚麻帘片（{oid}）",
                    "curtain_panel",
                    local_dx + sign * panel_center,
                    local_dz,
                    panel_half * 2.0,
                    WB_CURTAIN_PANEL_AMP_MM * 2.0,
                    panel_bottom,
                    panel_top,
                    _meta=curtain_meta,
                )
        add_curtain_part(
            f"curtain_sheer_{oid}",
            f"亚麻纱帘（{oid}）",
            "curtain_sheer",
            local_dx,
            local_dz + inward * WB_CURTAIN_SHEER_SHIFT_MM,
            sheer_width,
            WB_CURTAIN_SHEER_AMP_MM * 2.0,
            panel_bottom + 20.0,
            panel_top - 20.0,
            _meta=curtain_meta,
        )
    # --- light fixtures ----------------------------------------------------
    for fixture in ctx.fixtures:
        fid = str(fixture.get("id"))
        label = str(fixture.get("label") or fid)
        fx, fy = _xy(fixture["position"])
        elevation = float(fixture.get("elevation_mm") or 0.0)
        kind = str(fixture.get("kind") or "downlight")
        radius = WB_PENDANT_RADIUS_MM if kind == "pendant" else WB_DOWNLIGHT_RADIUS_MM
        room = ctx.room_at(fx, fy)
        parts.append(
            Part(
                id=f"{fid}:lens",
                label=f"{label} 透镜",
                kind="fixture_lens",
                polygon=_circle_poly(fx, fy, radius),
                z0=elevation - WB_LENS_HEIGHT_MM / 2.0,
                z1=elevation + WB_LENS_HEIGHT_MM / 2.0,
                asset_id=fid,
                room=room,
                meta={"fixture_kind": kind},
            )
        )
        parts.append(
            Part(
                id=f"{fid}:trim",
                label=f"{label} 灯杯",
                kind="fixture_trim",
                polygon=_circle_poly(fx, fy, radius + WB_TRIM_PAD_TOP_MM),
                z0=elevation + WB_TRIM_Y_OFFSET_MM - WB_TRIM_HEIGHT_MM / 2.0,
                z1=elevation + WB_TRIM_Y_OFFSET_MM + WB_TRIM_HEIGHT_MM / 2.0,
                asset_id=fid,
                room=room,
                meta={"fixture_kind": kind},
            )
        )
        if kind == "pendant":
            underside = ctx.wall_height
            point = Point(fx, fy)
            for zone in ctx.ceiling_zones:
                zone_polygon = _wb_local_rect(
                    float(zone["center"]["x_mm"]),
                    float(zone["center"]["y_mm"]),
                    float(zone.get("rotation_deg") or 0.0),
                    0.0,
                    0.0,
                    float(zone["width_mm"]),
                    float(zone["depth_mm"]),
                )
                if zone_polygon.covers(point):
                    underside = min(
                        underside,
                        float(zone.get("elevation_mm") or ctx.wall_height)
                        - float(zone.get("drop_mm") or 0.0),
                    )
            parts.append(
                Part(
                    id=f"{fid}:pendant_model",
                    label=f"{label} 吊灯灯体（GLB）",
                    kind="pendant_model",
                    polygon=_circle_poly(fx, fy, WB_PENDANT_MODEL_PLAN_RADIUS_MM),
                    z0=underside - WB_PENDANT_MODEL_HEIGHT_MM,
                    z1=underside,
                    asset_id=fid,
                    room=room,
                    meta={"underside_mm": underside},
                )
            )
    return parts


def _check_decor(ctx: AuditContext, decor_parts: list[Part]) -> None:
    report = ctx.report
    floor_parts: list[Part] = ctx._floor_parts  # type: ignore[attr-defined]
    mounted_parts: list[Part] = ctx._mounted_parts  # type: ignore[attr-defined]
    rugs = [part for part in decor_parts if part.kind == "rug"]
    side_tables = [part for part in decor_parts if part.kind == "side_table"]
    plants = [part for part in decor_parts if part.kind == "plant"]
    curtains = [part for part in decor_parts if part.kind.startswith("curtain_")]
    fixtures = [
        part
        for part in decor_parts
        if part.kind.startswith("fixture_") or part.kind == "pendant_model"
    ]

    # --- rugs --------------------------------------------------------------
    for rug in rugs:
        room = rug.room or ctx.room_for_polygon(rug.polygon)
        for wall_id, wall_polygon in ctx.wall_polys:
            area, depth = _overlap(rug.polygon, wall_polygon)
            if area > RUG_SOFT_FLAG_MM2 and depth > DEPTH_EPS_MM:
                report.violation(
                    room=room,
                    objects=[rug.id, wall_id],
                    vtype="rug_wall",
                    severity=_wall_severity(depth),
                    owner="preview",
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion=f"{rug.label} 边缘进入 {wall_id} {depth:.1f} mm：缩小地毯或内移 {math.ceil(depth + 20)} mm。",
                )
        outside = ctx.area_outside_rooms(rug.polygon)
        if outside > 2500.0:
            report.violation(
                room=room,
                objects=[rug.id],
                vtype="rug_outside_room",
                severity="S2",
                owner="preview",
                penetration_mm=None,
                overlap_area_mm2=outside,
                suggestion="地毯铺出房间轮廓，缩小尺寸或移回房间内。",
            )
        for zone in ctx.door_zones:
            area, depth = _overlap(rug.polygon, zone["polygon"])
            if area > RUG_SOFT_FLAG_MM2:
                report.whitelist(
                    room=room,
                    objects=[rug.id, zone["id"]],
                    category="rug_in_door_approach",
                    detail=f"平铺地毯为可行走软质地面层，延伸入门扇/通行净空区 {area:.0f} mm²（不阻挡门扇，非穿模）",
                    area_mm2=area,
                )
        for part in floor_parts:
            if not part.blocking:
                continue
            area, _ = _overlap(rug.polygon, part.polygon)
            if area > 1000.0:
                report.whitelist(
                    room=room,
                    objects=[rug.id, part.asset_id or part.id],
                    category="rug_under_furniture",
                    detail=f"{part.label} 压在地毯上（设计性叠放，地毯厚 {WB_RUG_FIELD_MM:.0f} mm，家具落地脚正常压毯）",
                    area_mm2=area,
                )
        for other in rugs:
            if other.id <= rug.id:
                continue
            area, _ = _overlap(rug.polygon, other.polygon)
            if area > 2500.0:
                report.violation(
                    room=room,
                    objects=[rug.id, other.id],
                    vtype="rug_rug_overlap",
                    severity="S3",
                    owner="workbench.js",
                    penetration_mm=WB_RUG_BORDER_MM,
                    overlap_area_mm2=area,
                    suggestion=(
                        "两张由 workbench addDecorations 生成的地毯在相同标高（边框 12 mm / 绒面 27 mm）互相重叠，"
                        "会共面闪烁：咖啡桌（category=table 但非 dining）不应再生成一张地毯，仅 dining 桌生成。"
                    ),
                )
        for mounted in mounted_parts:
            area, depth = _overlap(rug.polygon, mounted.polygon)
            if area > RUG_SOFT_FLAG_MM2 and depth > DEPTH_EPS_MM:
                report.violation(
                    room=room,
                    objects=[rug.id, mounted.id],
                    vtype="rug_wall_mounted",
                    severity="S2",
                    owner="preview",
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion="壁挂件投影与地毯重叠：调整地毯尺寸或壁挂件水平位置。",
                )

    # --- side tables & plants ---------------------------------------------
    for table in side_tables:
        room = table.room or ctx.room_for_polygon(table.polygon)
        anchor = str(table.meta.get("anchor") or "")
        for wall_id, wall_polygon in ctx.wall_polys:
            area, depth = _overlap(table.polygon, wall_polygon)
            if area > AREA_EPS_MM2 and depth > DEPTH_EPS_MM:
                report.violation(
                    room=room,
                    objects=[table.id, wall_id],
                    vtype="decor_wall",
                    severity=_wall_severity(depth),
                    owner="preview",
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion=(
                        f"边几（沙发 {anchor} 侧，yaw=沙发−8°）嵌入 {wall_id} {depth:.1f} mm："
                        f"将沙发沿远离该墙方向平移 ≥ {math.ceil(depth + 20)} mm（workbench 位置公式：局部 x=w/2+420, z=d/2−20）。"
                    ),
                )
        for zone in ctx.door_zones:
            area, depth = _overlap(table.polygon, zone["polygon"])
            if area > DOOR_OVERLAP_FLAG_MM2 and depth > DEPTH_EPS_MM:
                report.violation(
                    room=room,
                    objects=[table.id, zone["id"]],
                    vtype="decor_door",
                    severity=_door_severity(area, depth),
                    owner="preview",
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion=f"边几侵入 {zone['id']} 门扇净空：平移沙发（连同边几）离开门洞。",
                )
        outside = ctx.area_outside_rooms(table.polygon)
        if outside > AREA_EPS_MM2:
            report.violation(
                room=room,
                objects=[table.id],
                vtype="decor_outside_room",
                severity="S2",
                owner="preview",
                penetration_mm=None,
                overlap_area_mm2=outside,
                suggestion="边几落在房间轮廓之外，调整沙发位置或朝向。",
            )
        for part in floor_parts:
            area, depth = _overlap(table.polygon, part.polygon)
            if area <= FURNITURE_OVERLAP_FLAG_MM2 or depth <= DEPTH_EPS_MM:
                continue
            report.violation(
                room=room,
                objects=[table.id, part.asset_id or part.id],
                vtype="decor_furniture",
                severity=_furniture_severity(area, depth),
                owner="preview",
                penetration_mm=depth,
                overlap_area_mm2=area,
                suggestion=f"边几与 {part.label} 实体重叠 {depth:.1f} mm：移动沙发（连带边几）或调整相邻家具 ≥ {math.ceil(depth + 20)} mm。",
                evidence={"part": part.id},
            )
        for mounted in mounted_parts:
            if _z_overlap(table.z0, table.z1, mounted.z0, mounted.z1) <= 1.0:
                continue
            area, depth = _overlap(table.polygon, mounted.polygon)
            if area > FURNITURE_OVERLAP_FLAG_MM2 and depth > DEPTH_EPS_MM:
                report.violation(
                    room=room,
                    objects=[table.id, mounted.id],
                    vtype="decor_wall_mounted",
                    severity=_furniture_severity(area, depth),
                    owner="preview",
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion=f"边几与壁挂件 {mounted.label} 在高度上重叠：调整沙发/边几位置。",
                )
        for rug in rugs:
            area, _ = _overlap(table.polygon, rug.polygon)
            if area > 1000.0:
                report.whitelist(
                    room=room,
                    objects=[table.id, rug.id],
                    category="side_table_on_rug",
                    detail=f"边几落地腿压在地毯上（设计性叠放，重叠 {area:.0f} mm²）",
                    area_mm2=area,
                )
        for other in side_tables:
            if other.id <= table.id:
                continue
            area, depth = _overlap(table.polygon, other.polygon)
            if area > FURNITURE_OVERLAP_FLAG_MM2 and depth > DEPTH_EPS_MM:
                report.violation(
                    room=room,
                    objects=[table.id, other.id],
                    vtype="decor_decor",
                    severity=_furniture_severity(area, depth),
                    owner="preview",
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion="两张边几实体重叠：调整沙发间距。",
                )
    for plant in plants:
        room = plant.room or ctx.room_for_polygon(plant.polygon)
        table = next((item for item in side_tables if item.id == plant.meta.get("table")), None)
        if table is not None:
            outside = float(plant.polygon.difference(table.polygon).area)
            if outside > AREA_EPS_MM2:
                report.violation(
                    room=room,
                    objects=[plant.id, table.id],
                    vtype="decor_plant_overhang",
                    severity="S2",
                    owner="preview",
                    penetration_mm=None,
                    overlap_area_mm2=outside,
                    suggestion="多肉盆栽投影超出边几台面：将花盆移回台面中心区域。",
                )
            else:
                gap = plant.z0 - table.z1
                if gap < -1.0 or gap > 1.0:
                    report.violation(
                        room=room,
                        objects=[plant.id, table.id],
                        vtype="decor_plant_contact",
                        severity="S3",
                        owner="workbench.js",
                        penetration_mm=abs(gap),
                        overlap_area_mm2=None,
                        suggestion=f"花盆底面与边几台面高差 {gap:+.2f} mm：调整 SIDE_TABLE_TOP_M 或花盆锚点使其正好落在台面。",
                    )
                else:
                    report.whitelist(
                        room=room,
                        objects=[plant.id, table.id],
                        category="plant_on_side_table",
                        detail=f"多肉盆栽坐落在边几台面上（底面 {plant.z0:.1f} mm = 台面顶 550.7 mm，投影完全在台面内）",
                        area_mm2=float(plant.polygon.intersection(table.polygon).area),
                    )
        for wall_id, wall_polygon in ctx.wall_polys:
            area, depth = _overlap(plant.polygon, wall_polygon)
            if area > AREA_EPS_MM2 and depth > DEPTH_EPS_MM:
                report.violation(
                    room=room,
                    objects=[plant.id, wall_id],
                    vtype="decor_wall",
                    severity=_wall_severity(depth),
                    owner="preview",
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion=f"盆栽冠幅/花盆投影进入 {wall_id} {depth:.1f} mm：连同沙发/边几远离墙面。",
                )
        for part in floor_parts:
            if part.asset_id == table.id if table is not None else False:
                continue
            if _z_overlap(plant.z0, plant.z1, part.z0, part.z1) <= 1.0:
                continue
            area, depth = _overlap(plant.polygon, part.polygon)
            if area > FURNITURE_OVERLAP_FLAG_MM2 and depth > DEPTH_EPS_MM:
                report.violation(
                    room=room,
                    objects=[plant.id, part.asset_id or part.id],
                    vtype="decor_furniture",
                    severity=_furniture_severity(area, depth),
                    owner="preview",
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion=f"盆栽与 {part.label} 在 550.7–890.7 mm 高度内实体重叠：调整沙发/边几位置。",
                )
        for mounted in mounted_parts:
            if _z_overlap(plant.z0, plant.z1, mounted.z0, mounted.z1) <= 1.0:
                continue
            area, depth = _overlap(plant.polygon, mounted.polygon)
            if area > FURNITURE_OVERLAP_FLAG_MM2 and depth > DEPTH_EPS_MM:
                report.violation(
                    room=room,
                    objects=[plant.id, mounted.id],
                    vtype="decor_wall_mounted",
                    severity=_furniture_severity(area, depth),
                    owner="preview",
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion=f"盆栽与壁挂件 {mounted.label} 重叠：调整沙发/边几位置。",
                )

    # --- curtains ----------------------------------------------------------
    for curtain in curtains:
        room = curtain.room or ctx.room_for_polygon(curtain.polygon)
        owner = curtain.owner
        for wall_id, wall_polygon in ctx.wall_polys:
            area, depth = _overlap(curtain.polygon, wall_polygon)
            if area > AREA_EPS_MM2 and depth > DEPTH_EPS_MM:
                report.violation(
                    room=room,
                    objects=[curtain.id, wall_id],
                    vtype="curtain_wall",
                    severity=_wall_severity(depth),
                    owner=owner,
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion=(
                        f"{curtain.label} 嵌入 {wall_id} {depth:.1f} mm：窗帘沿墙法线内移后仍越过墙内面；"
                        "insideOffset 距离应取 宿主墙宽 / 2000 + 72 mm（240 外墙 = 192 mm，120 隔墙 = 132 mm），"
                        "并核对帘片褶皱半径 52 mm、杆 14 mm、杆头 26 mm 是否越过墙内面。"
                        if owner == "workbench.js"
                        else f"{curtain.label} 嵌入 {wall_id} {depth:.1f} mm：加大窗帘离墙内面的法向距离。"
                    ),
                    evidence={
                        "opening": curtain.meta.get("opening"),
                        "rule": curtain.meta.get("rule"),
                    },
                )
        for opening in ctx.openings:
            oid = str(opening.get("id"))
            polygon = ctx.opening_polys.get(oid)
            if polygon is None:
                continue
            z0, z1 = ctx.opening_z[oid]
            if _z_overlap(curtain.z0, curtain.z1, z0, z1) <= 1.0:
                continue
            area, depth = _overlap(curtain.polygon, polygon)
            if area <= AREA_EPS_MM2 or depth <= DEPTH_EPS_MM:
                continue
            if oid == curtain.meta.get("opening"):
                report.whitelist(
                    room=room,
                    objects=[curtain.id, oid],
                    category="curtain_frames_own_opening",
                    detail=f"{curtain.label} 为所属窗 {oid} 的帘杆/帘片/纱帘，覆盖窗洞边缘或窗面属正常悬挂",
                    area_mm2=area,
                )
            else:
                report.violation(
                    room=room,
                    objects=[curtain.id, oid],
                    vtype="curtain_opening",
                    severity="S2",
                    owner=owner,
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion=f"{curtain.label} 与另一洞口 {oid} 重叠：窗帘宽度/位置需避开相邻门窗。",
                )
        if curtain.kind in ("curtain_panel", "curtain_sheer"):
            # hanging fabric that drops into a door's swing / approach square blocks the leaf
            for zone in ctx.door_zones:
                z0, z1 = ctx.opening_z[zone["id"]]
                if _z_overlap(curtain.z0, curtain.z1, z0, z1) <= 1.0:
                    continue
                area, depth = _overlap(curtain.polygon, zone["polygon"])
                if area > 500.0 and depth > 1.0:
                    report.violation(
                        room=room,
                        objects=[curtain.id, zone["id"]],
                        vtype="curtain_door_clearance",
                        severity="S2",
                        owner=owner,
                        penetration_mm=depth,
                        overlap_area_mm2=area,
                        suggestion=(
                            f"{curtain.label} 下摆垂入门扇净空区 {zone['id']}（side={zone['side']}）{area:.0f} mm²："
                            "收窄帘片/杆长或按相邻洞口到墙角的净宽裁剪窗帘总成，使帘片不落入相邻门扇开启范围。"
                        ),
                        evidence={"opening": curtain.meta.get("opening"), "side": zone["side"]},
                    )
        for part in floor_parts + mounted_parts:
            if _z_overlap(curtain.z0, curtain.z1, part.z0, part.z1) <= 1.0:
                continue
            area, depth = _overlap(curtain.polygon, part.polygon)
            if area > FURNITURE_OVERLAP_FLAG_MM2 and depth > DEPTH_EPS_MM:
                report.violation(
                    room=room,
                    objects=[curtain.id, part.asset_id or part.id],
                    vtype="curtain_furniture",
                    severity=_furniture_severity(area, depth),
                    owner=owner if owner != "preview" else "preview",
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion=f"{curtain.label} 与 {part.label} 在立面 {max(curtain.z0, part.z0):.0f}–{min(curtain.z1, part.z1):.0f} mm 高度内实体相交 {depth:.1f} mm：移开家具或缩短/侧移窗帘。",
                    evidence={"part": part.id, "opening": curtain.meta.get("opening")},
                )
    # --- fixtures ----------------------------------------------------------
    for fixture in fixtures:
        room = fixture.room or ctx.room_for_polygon(fixture.polygon)
        # walls
        for wall_id, wall_polygon in ctx.wall_polys:
            area, depth = _overlap(fixture.polygon, wall_polygon)
            if area > AREA_EPS_MM2 and depth > DEPTH_EPS_MM:
                report.violation(
                    room=room,
                    objects=[fixture.id, wall_id],
                    vtype="fixture_wall",
                    severity=_wall_severity(depth),
                    owner="preview",
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion=f"{fixture.label} 水平投影进入 {wall_id} {depth:.1f} mm：内移灯具或缩小灯体。",
                )
        # ceiling zones
        for zone in ctx.ceiling_zones:
            zone_polygon = _wb_local_rect(
                float(zone["center"]["x_mm"]),
                float(zone["center"]["y_mm"]),
                float(zone.get("rotation_deg") or 0.0),
                0.0,
                0.0,
                float(zone["width_mm"]),
                float(zone["depth_mm"]),
            )
            underside = float(zone.get("elevation_mm") or ctx.wall_height) - float(
                zone.get("drop_mm") or 0.0
            )
            if fixture.z1 <= underside + DEPTH_EPS_MM or fixture.z0 >= float(
                zone.get("elevation_mm") or ctx.wall_height
            ):
                continue
            area, _ = _overlap(fixture.polygon, zone_polygon)
            if area <= AREA_EPS_MM2:
                continue
            embed = fixture.z1 - underside
            contained = float(fixture.polygon.difference(zone_polygon).area) <= 1.0
            if (
                fixture.kind == "fixture_trim"
                and embed <= WB_RECESSED_TRIM_TOLERANCE_MM
                and contained
            ):
                report.whitelist(
                    room=room,
                    objects=[fixture.id, str(zone.get("id"))],
                    category="downlight_trim_recessed",
                    detail=f"筒灯灯杯顶面嵌入吊顶底面 {embed:.1f} mm（≤{WB_RECESSED_TRIM_TOLERANCE_MM:.0f} mm，嵌入式安装，S3 记录不阻断）",
                    area_mm2=area,
                )
            else:
                report.violation(
                    room=room,
                    objects=[fixture.id, str(zone.get("id"))],
                    vtype="fixture_ceiling",
                    severity="S2" if embed <= 30.0 else "S1",
                    owner="preview",
                    penetration_mm=embed,
                    overlap_area_mm2=area,
                    suggestion=f"{fixture.label} 与吊顶 {zone.get('id')} 相交 {embed:.1f} mm：调整灯具安装标高或吊顶范围。",
                )
        if fixture.z1 > ctx.wall_height + 1.0 and not ctx.ceiling_zones:
            report.violation(
                room=room,
                objects=[fixture.id],
                vtype="fixture_ceiling",
                severity="S2",
                owner="preview",
                penetration_mm=fixture.z1 - ctx.wall_height,
                overlap_area_mm2=None,
                suggestion=f"{fixture.label} 顶面 {fixture.z1:.0f} mm 超过吊顶底面 {ctx.wall_height:.0f} mm。",
            )
        # furniture below
        for part in floor_parts + mounted_parts:
            if _z_overlap(fixture.z0, fixture.z1, part.z0, part.z1) <= 1.0:
                continue
            area, depth = _overlap(fixture.polygon, part.polygon)
            if area > FURNITURE_OVERLAP_FLAG_MM2 and depth > DEPTH_EPS_MM:
                report.violation(
                    room=room,
                    objects=[fixture.id, part.asset_id or part.id],
                    vtype="fixture_furniture",
                    severity=_furniture_severity(area, depth),
                    owner="preview",
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion=f"{fixture.label} 与 {part.label} 实体相交：调整灯具位置或安装高度。",
                )
            elif fixture.kind == "pendant_model" and part.kind == "furniture":
                clearance = fixture.z0 - part.z1
                if 0 <= clearance < 700.0:
                    report.violation(
                        room=room,
                        objects=[fixture.id, part.asset_id or part.id],
                        vtype="pendant_low_clearance",
                        severity="S3",
                        owner="preview",
                        penetration_mm=None,
                        overlap_area_mm2=None,
                        suggestion=f"吊灯底距 {part.label} 顶仅 {clearance:.0f} mm（建议 ≥ 700 mm）。",
                    )
        # other fixtures
        for other in fixtures:
            if other.id <= fixture.id:
                continue
            if other.asset_id == fixture.asset_id:
                continue  # procedural lens/trim placeholder of the same pendant GLB
            if _z_overlap(fixture.z0, fixture.z1, other.z0, other.z1) <= 1.0:
                continue
            area, depth = _overlap(fixture.polygon, other.polygon)
            if area > FURNITURE_OVERLAP_FLAG_MM2 and depth > DEPTH_EPS_MM:
                report.violation(
                    room=room,
                    objects=[fixture.id, other.id],
                    vtype="fixture_fixture",
                    severity="S2",
                    owner="preview",
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion="两个灯具实体重叠：拉开灯位间距。",
                )


def _check_ceiling_zones(ctx: AuditContext) -> None:
    report = ctx.report
    zone_parts: list[tuple[dict[str, Any], Polygon]] = []
    for zone in ctx.ceiling_zones:
        zid = str(zone.get("id"))
        cx, cy = _xy(zone["center"])
        elevation = float(zone.get("elevation_mm") or ctx.wall_height)
        drop = float(zone.get("drop_mm") or 0.0)
        polygon = _wb_local_rect(
            cx,
            cy,
            float(zone.get("rotation_deg") or 0.0),
            0.0,
            0.0,
            float(zone["width_mm"]),
            float(zone["depth_mm"]),
        )
        zone_parts.append((zone, polygon))
        room = ctx.room_at(cx, cy)
        if elevation > ctx.wall_height + 1.0:
            report.violation(
                room=room,
                objects=[zid],
                vtype="ceiling_above_wall",
                severity="S2",
                owner="preview",
                penetration_mm=elevation - ctx.wall_height,
                overlap_area_mm2=None,
                suggestion="吊顶顶面高于墙顶：降低 elevation_mm。",
            )
        if elevation - drop < 2100.0:
            report.violation(
                room=room,
                objects=[zid],
                vtype="ceiling_headroom",
                severity="S2",
                owner="preview",
                penetration_mm=2100.0 - (elevation - drop),
                overlap_area_mm2=None,
                suggestion="吊顶底标高低于 2100 mm 净高下限。",
            )
        for wall_id, wall_polygon in ctx.wall_polys:
            area, depth = _overlap(polygon, wall_polygon)
            if area > AREA_EPS_MM2 and depth > DEPTH_EPS_MM:
                report.violation(
                    room=room,
                    objects=[zid, wall_id],
                    vtype="ceiling_wall",
                    severity="S1",
                    owner="preview",
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion=f"吊顶 {zid} 越过 {wall_id} {depth:.0f} mm：按房间内净面裁剪吊顶尺寸（保持锚点家具居中）后重算灯具位置。",
                )
        outside = ctx.area_outside_rooms(polygon)
        if outside > AREA_EPS_MM2 and not any(
            _overlap(polygon, wall_polygon)[0] > AREA_EPS_MM2 for _, wall_polygon in ctx.wall_polys
        ):
            report.violation(
                room=room,
                objects=[zid],
                vtype="ceiling_outside_room",
                severity="S1",
                owner="preview",
                penetration_mm=None,
                overlap_area_mm2=outside,
                suggestion="吊顶超出房间轮廓：按房间净面裁剪。",
            )
    for index, (first_zone, first_poly) in enumerate(zone_parts):
        for second_zone, second_poly in zone_parts[index + 1 :]:
            area, depth = _overlap(first_poly, second_poly)
            if area > AREA_EPS_MM2 and depth > DEPTH_EPS_MM:
                report.violation(
                    room=ctx.room_at(*_xy(first_zone["center"])),
                    objects=[str(first_zone.get("id")), str(second_zone.get("id"))],
                    vtype="ceiling_ceiling",
                    severity="S1",
                    owner="preview",
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion="两块吊顶占用同一标高区间（共面/体相交）：按优先级裁剪为互不相交的吊顶分区。",
                )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def _as_payload(preview: Any) -> dict[str, Any]:
    if isinstance(preview, dict):
        return preview
    if hasattr(preview, "model_dump"):
        return preview.model_dump(mode="json")
    raise TypeError(f"unsupported preview payload: {type(preview)!r}")


def audit_preview(
    preview: Any, *, curtain_rule: str = "workbench", title: str = ""
) -> dict[str, Any]:
    """Audit one preview payload (ProjectPreview model or its JSON dict)."""
    payload = _as_payload(preview)
    ctx = AuditContext(payload, curtain_rule=curtain_rule, title=title)
    report = ctx.report
    _check_walls_and_openings(ctx)
    _check_floor_furniture(ctx)
    floor_parts: list[Part] = []
    for asset in ctx.assets:
        if _is_floor_asset(asset):
            floor_parts.extend(_asset_parts(asset))
    _check_furniture_furniture(ctx, floor_parts)
    _check_wall_mounted(ctx)
    # wall-mounted vs floor furniture
    mounted_parts: list[Part] = ctx._mounted_parts  # type: ignore[attr-defined]
    for mounted in mounted_parts:
        room = mounted.room or ctx.room_for_polygon(mounted.polygon)
        for part in floor_parts:
            if _z_overlap(mounted.z0, mounted.z1, part.z0, part.z1) <= 1.0:
                continue
            area, depth = _overlap(mounted.polygon, part.polygon)
            if area > FURNITURE_OVERLAP_FLAG_MM2 and depth > DEPTH_EPS_MM:
                report.violation(
                    room=room,
                    objects=[mounted.id, part.asset_id or part.id],
                    vtype="wall_mounted_furniture",
                    severity=_furniture_severity(area, depth),
                    owner="preview",
                    penetration_mm=depth,
                    overlap_area_mm2=area,
                    suggestion=f"{mounted.label} 与 {part.label} 在高度上实体重叠：上移壁挂件或移开家具。",
                    evidence={"part": part.id},
                )
    decor_parts = _workbench_decor(ctx)
    _check_decor(ctx, decor_parts)
    _check_ceiling_zones(ctx)

    # ---- assemble ---------------------------------------------------------
    violations = sorted(
        report.violations,
        key=lambda item: (
            SEVERITIES.index(item["severity"]),
            ctx.room_order.index(item["room"])
            if item["room"] in ctx.room_order
            else len(ctx.room_order),
            item["type"],
            item["objects"],
        ),
    )
    whitelisted = sorted(
        report.whitelisted,
        key=lambda item: (
            ctx.room_order.index(item["room"])
            if item["room"] in ctx.room_order
            else len(ctx.room_order),
            item["category"],
            item["objects"],
        ),
    )
    by_severity = Counter(item["severity"] for item in violations)
    by_owner = Counter(item["owner"] for item in violations)
    by_type = Counter(item["type"] for item in violations)
    preview_s1s2 = sum(
        1 for item in violations if item["owner"] == "preview" and item["severity"] in ("S1", "S2")
    )
    external_s1s2 = sum(
        1 for item in violations if item["owner"] != "preview" and item["severity"] in ("S1", "S2")
    )
    whitelist_by_category = Counter(item["category"] for item in whitelisted)

    # per-room view
    room_rows: list[dict[str, Any]] = []
    for room in ctx.rooms:
        name = str(room.get("name"))
        room_assets = [asset for asset in ctx.assets if ctx.room_for_asset(asset) == name]
        room_decor = [part for part in decor_parts if part.room == name]
    room_names = list(ctx.room_order)
    for item in violations:
        if item["room"] not in room_names:
            room_names.append(item["room"])
    for name in room_names:
        room_assets = [asset for asset in ctx.assets if ctx.room_for_asset(asset) == name]
        room_decor = [part for part in decor_parts if part.room == name]
        room_zones = [
            zone for zone in ctx.ceiling_zones if ctx.room_at(*_xy(zone["center"])) == name
        ]
        room_violations = [item for item in violations if item["room"] == name]
        room_whitelist = [item for item in whitelisted if item["room"] == name]
        room_rows.append(
            {
                "room": name,
                "objects_checked": {
                    "assets": len(room_assets),
                    "decor_and_fixtures": len(room_decor),
                    "ceiling_zones": len(room_zones),
                },
                "violations_total": len(room_violations),
                "by_severity": dict(Counter(item["severity"] for item in room_violations)),
                "violations": room_violations,
                "whitelisted_total": len(room_whitelist),
                "whitelisted": room_whitelist,
            }
        )

    summary = {
        "violations_total": len(violations),
        "by_severity": {key: int(by_severity.get(key, 0)) for key in SEVERITIES},
        "by_owner": dict(sorted(by_owner.items())),
        "by_type": dict(sorted(by_type.items())),
        "preview_owned_s1_s2": preview_s1s2,
        "external_owned_s1_s2": external_s1s2,
        "true_clipping_s1_s2": preview_s1s2 + external_s1s2,
        "design_overlaps_whitelisted": len(whitelisted),
        "whitelist_by_category": dict(sorted(whitelist_by_category.items())),
        "whitelist_registry_version": report.registry_version,
        "whitelist_unregistered": sorted(
            {item["category"] for item in whitelisted if not item.get("registered")}
        ),
        "objects_checked": {
            "walls": len(ctx.walls),
            "openings": len(ctx.openings),
            "assets": len(ctx.assets),
            "floor_assets": sum(1 for asset in ctx.assets if _is_floor_asset(asset)),
            "wall_mounted_assets": sum(1 for asset in ctx.assets if not _is_floor_asset(asset)),
            "derived_decor_and_fixtures": len(decor_parts),
            "ceiling_zones": len(ctx.ceiling_zones),
            "light_fixtures": len(ctx.fixtures),
        },
        "curtain_rule": curtain_rule,
    }
    return {
        "schema": SCHEMA,
        "version": VERSION,
        "title": title or ctx.report.title or "clipping-audit",
        "summary": summary,
        "rooms": room_rows,
        "violations": violations,
        "whitelisted": whitelisted,
        "pending_external": [item for item in violations if item["owner"] != "preview"],
    }


def representative_spec(area_m2: int, bathrooms: int):
    from residential_design.models import ProjectContext, ProjectSpec

    return ProjectSpec(
        source_text=f"{area_m2}平方米新房，{bathrooms}卫",
        project_context=ProjectContext(
            area_min_m2=area_m2,
            area_max_m2=area_m2,
            bathroom_count=bathrooms,
            building_condition="new",
        ),
    )


def build_fixture(area_m2: int, bathrooms: int | None = None) -> dict[str, Any]:
    """Deterministically generate the representative project preview as a JSON dict."""
    from residential_design.preview import build_preview

    if bathrooms is None:
        bathrooms = {90: 1, 128: 2, 160: 3}.get(area_m2, 1)
    preview = build_preview(representative_spec(area_m2, bathrooms))
    return preview.model_dump(mode="json")


# ---------------------------------------------------------------------------
# Markdown rendering
# ---------------------------------------------------------------------------
_SEVERITY_ZH = {
    "S1": "S1 阻断",
    "S2": "S2 严重",
    "S3": "S3 轻微",
}


def _fmt_num(value: Any, digits: int = 1) -> str:
    if value is None:
        return "—"
    return f"{float(value):.{digits}f}"


def _cell(text: Any) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def render_markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines: list[str] = []
    lines.append(f"# 穿模审计 · {report.get('title', '')}")
    lines.append("")
    lines.append(
        f"- schema: `{report['schema']}` · version `{report['version']}` · curtain rule `{summary['curtain_rule']}`"
    )
    objects = summary["objects_checked"]
    lines.append(
        "- 审计对象：墙 {walls} · 洞口 {openings} · 家具资产 {assets}（落地 {floor_assets} / 壁挂 {wall_mounted_assets}）"
        " · 派生软装与灯具 {derived_decor_and_fixtures} · 吊顶 {ceiling_zones} · 灯具 {light_fixtures}".format(
            **objects
        )
    )
    lines.append("")
    lines.append("## 汇总")
    lines.append("")
    lines.append("| 指标 | 数值 |")
    lines.append("|---|---|")
    lines.append(f"| 违规总数 | {summary['violations_total']} |")
    lines.append(
        f"| S1 / S2 / S3 | {summary['by_severity']['S1']} / {summary['by_severity']['S2']} / {summary['by_severity']['S3']} |"
    )
    lines.append(f"| preview.py 责任 S1/S2 | {summary['preview_owned_s1_s2']} |")
    lines.append(f"| 外部渲染器待修复 S1/S2 | {summary['external_owned_s1_s2']} |")
    lines.append(f"| 真穿模 S1/S2 合计 | {summary['true_clipping_s1_s2']} |")
    lines.append(f"| 设计性叠放白名单 | {summary['design_overlaps_whitelisted']} |")
    lines.append(
        f"| 白名单登记表 | `docs/qa/clipping-whitelist-v0.4.0.json`（version {summary.get('whitelist_registry_version') or '—'}，"
        f"未登记类别 {len(summary.get('whitelist_unregistered') or [])}） |"
    )
    if summary["by_owner"]:
        lines.append(
            f"| 按责任方 | {', '.join(f'{k}: {v}' for k, v in summary['by_owner'].items())} |"
        )
    lines.append("")
    lines.append("## 逐房间结果")
    lines.append("")
    lines.append("| 房间 | 资产 | 软装/灯具 | 吊顶 | 违规 | S1 | S2 | S3 | 白名单 | 结论 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    for row in report["rooms"]:
        obj = row["objects_checked"]
        sev = row["by_severity"]
        verdict = (
            "0 违规" if row["violations_total"] == 0 else f"{row['violations_total']} 项待处理"
        )
        lines.append(
            f"| {_cell(row['room'])} | {obj['assets']} | {obj['decor_and_fixtures']} | {obj['ceiling_zones']} | "
            f"{row['violations_total']} | {sev.get('S1', 0)} | {sev.get('S2', 0)} | {sev.get('S3', 0)} | "
            f"{row['whitelisted_total']} | {verdict} |"
        )
    lines.append("")
    for row in report["rooms"]:
        lines.append(f"### {row['room']}")
        lines.append("")
        if not row["violations"]:
            lines.append("本房间 **0 项违规**（S1 = 0，S2 = 0，S3 = 0）。")
            lines.append("")
        else:
            lines.append("| 对象 | 类型 | 级别 | 穿透/侵入 mm | 重叠面积 mm² | 责任方 | 建议 |")
            lines.append("|---|---|---|---:|---:|---|---|")
            for item in row["violations"]:
                lines.append(
                    f"| {_cell(' ↔ '.join(item['objects']))} | `{item['type']}` | {_SEVERITY_ZH.get(item['severity'], item['severity'])} | "
                    f"{_fmt_num(item['penetration_mm'])} | {_fmt_num(item['overlap_area_mm2'], 0)} | {item['owner']} | {_cell(item['suggestion'])} |"
                )
            lines.append("")
        if row["whitelisted"]:
            lines.append("设计性叠放 / 白名单（不计入违规）：")
            lines.append("")
            lines.append("| 对象 | 类别 | 面积 mm² | 责任方 | 到期 | 理由 / 说明 |")
            lines.append("|---|---|---:|---|---|---|")
            for item in row["whitelisted"]:
                lines.append(
                    f"| {_cell(' ↔ '.join(item['objects']))} | `{item['category']}` | {_fmt_num(item['overlap_area_mm2'], 0)} | "
                    f"{_cell(item.get('owner', 'UNREGISTERED'))} | {_cell(item.get('expires_at', ''))} | {_cell(item['detail'])} |"
                )
            lines.append("")
    pending = report.get("pending_external") or []
    lines.append("## 外部渲染器待修复缺陷（preview.py 无写权）")
    lines.append("")
    if not pending:
        lines.append("无。")
    else:
        lines.append("| 房间 | 对象 | 类型 | 级别 | 穿透 mm | 面积 mm² | 责任方 | 建议 |")
        lines.append("|---|---|---|---|---:|---:|---|---|")
        for item in pending:
            lines.append(
                f"| {_cell(item['room'])} | {_cell(' ↔ '.join(item['objects']))} | `{item['type']}` | {item['severity']} | "
                f"{_fmt_num(item['penetration_mm'])} | {_fmt_num(item['overlap_area_mm2'], 0)} | {item['owner']} | {_cell(item['suggestion'])} |"
            )
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _print_console(report: dict[str, Any]) -> None:
    summary = report["summary"]
    print(
        f"[{report['title']}] violations={summary['violations_total']} "
        f"S1={summary['by_severity']['S1']} S2={summary['by_severity']['S2']} S3={summary['by_severity']['S3']} "
        f"preview_S1S2={summary['preview_owned_s1_s2']} external_S1S2={summary['external_owned_s1_s2']} "
        f"whitelisted={summary['design_overlaps_whitelisted']}"
    )
    for row in report["rooms"]:
        sev = row["by_severity"]
        print(
            f"  - {row['room']}: objects={row['objects_checked']} violations={row['violations_total']} "
            f"(S1={sev.get('S1', 0)} S2={sev.get('S2', 0)} S3={sev.get('S3', 0)}) whitelisted={row['whitelisted_total']}"
        )
    for item in report["violations"]:
        print(
            f"    ! [{item['severity']}][{item['owner']}] {item['room']} {' ↔ '.join(item['objects'])} "
            f"{item['type']} depth={item['penetration_mm']} area={item['overlap_area_mm2']}"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Residential Design v0.4.0 offline clipping / clearance audit"
    )
    parser.add_argument(
        "--areas",
        nargs="*",
        type=int,
        default=None,
        help="representative areas to generate (default 90 128 160)",
    )
    parser.add_argument(
        "--preview", help="audit a saved preview JSON instead of generated fixtures"
    )
    parser.add_argument("--out", help="directory for <slug>.json / <slug>.md outputs")
    parser.add_argument("--json", dest="json_path", help="write the report JSON to this path")
    parser.add_argument("--md", dest="md_path", help="write the report Markdown to this path")
    parser.add_argument("--title", default="", help="report title (single preview mode)")
    parser.add_argument(
        "--curtain-rule",
        choices=("workbench", "clear"),
        default="workbench",
        help="workbench = mirror current workbench.js insideOffset (host half wall thickness + 72 mm, lateral clip); clear = what-if with half wall thickness + 80 mm",
    )
    parser.add_argument(
        "--strict-external",
        action="store_true",
        help="also fail the exit code on renderer-owned S1/S2",
    )
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    out_dir = Path(args.out) if args.out else None
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)

    reports: list[dict[str, Any]] = []
    if args.preview:
        payload = json.loads(Path(args.preview).read_text(encoding="utf-8"))
        title = args.title or Path(args.preview).stem
        reports.append(audit_preview(payload, curtain_rule=args.curtain_rule, title=title))
    else:
        areas = args.areas or [90, 128, 160]
        for area in areas:
            payload = build_fixture(area)
            bathrooms = {90: 1, 128: 2, 160: 3}.get(area, 1)
            reports.append(
                audit_preview(
                    payload,
                    curtain_rule=args.curtain_rule,
                    title=f"{area}㎡ 代表项目（{bathrooms} 卫）",
                )
            )

    if not args.quiet:
        for report in reports:
            _print_console(report)

    if args.json_path and len(reports) == 1:
        Path(args.json_path).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json_path).write_text(
            json.dumps(reports[0], ensure_ascii=False, indent=2), encoding="utf-8"
        )
    if args.md_path and len(reports) == 1:
        Path(args.md_path).parent.mkdir(parents=True, exist_ok=True)
        Path(args.md_path).write_text(render_markdown(reports[0]), encoding="utf-8")
    if out_dir is not None:
        for report in reports:
            slug = report["title"].split("㎡")[0].strip() or "preview"
            slug = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in slug)
            (out_dir / f"clipping-{slug}.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            (out_dir / f"clipping-{slug}.md").write_text(render_markdown(report), encoding="utf-8")

    blocking = sum(report["summary"]["preview_owned_s1_s2"] for report in reports)
    external = sum(report["summary"]["external_owned_s1_s2"] for report in reports)
    if blocking or (args.strict_external and external):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
