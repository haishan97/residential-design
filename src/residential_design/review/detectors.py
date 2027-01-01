"""Deterministic detectors: scene geometry + simulations → findings.

Each detector owns one ``detect`` key from the knowledge base.  Detectors
never invent numbers: they read the plan lattice, the simulations, the MEP
points and the catalog, and attach the pitfall's fix / verify / source to what
they measured.  ``DETECTORS`` is the registry ``service.review_design`` runs;
a unit test keeps it in lock-step with the keys declared in ``pitfalls.json``.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from shapely.geometry import LineString, Point, Polygon

from ..models import PreviewLine, PreviewOpening, ProjectPreview, RenderAsset
from ..preview import _door_approach_zones, is_floor_asset
from .knowledge import pitfall
from .models import ReviewFinding, ReviewSeverity, ReviewThresholds
from .simulation import (
    JetUnit,
    PlanGrid,
    RoomZone,
    RobotReport,
    ScalarGrid,
    daylight_ratio,
    jet_speed_at,
    most_open_cell,
    widest_from_source,
)

FaceName = str  # one of "+u", "-u", "+v", "-v"
_FACE_NORMALS: dict[str, tuple[float, float]] = {"+u": (1.0, 0.0), "-u": (-1.0, 0.0), "+v": (0.0, 1.0), "-v": (0.0, -1.0)}
_OPPOSITE = {"+u": "-u", "-u": "+u", "+v": "-v", "-v": "+v"}
_NON_BLOCKING = {"door", "table_lamp"}
_POWER_KINDS = {"socket", "data_socket", "data_outlet"}
_WET_KINDS = {"water_terminal", "drain_terminal", "floor_drain"}
# Water / gas points are expected to live inside kitchen and bathroom cabinets
# (that is where the pipes run), so only electrical points count as "covered".
_COVERED_KINDS = _POWER_KINDS | {"distribution_panel"}
_SOCKET_SPOTS = {
    "living_room": "电视墙 2–3 个、沙发两侧各 1 个",
    "bedroom": "床头两侧各 1 个（高出床头板 ≥ 100 mm）+ 空调/备用 1 个",
    "kitchen": "台面 3–4 个（电器集中区）+ 冰箱/油烟机专用",
    "bathroom": "马桶旁（智能马桶）+ 镜柜旁/洗衣机",
    "dining_room": "餐桌旁墙地面 1 个（火锅/电磁炉）",
    "corridor": "玄关柜内 1 个（烘鞋/充电）",
    "balcony": "洗衣机/扫地机基站 1 个",
}


@dataclass
class ReviewContext:
    """Everything the detectors need for one project preview."""

    preview: ProjectPreview
    plan: PlanGrid
    thresholds: ReviewThresholds
    metrics: dict[str, dict[str, Any]] = field(default_factory=dict)
    grids: dict[str, ScalarGrid] = field(default_factory=dict)
    lighting: dict[str, tuple[ScalarGrid, dict[str, Any]]] = field(default_factory=dict)
    airflow: dict[str, tuple[ScalarGrid, dict[str, Any], list[JetUnit]]] = field(default_factory=dict)
    robot: RobotReport | None = None
    centroids: dict[str, tuple[float, float]] = field(default_factory=dict)
    # Lazily built geometry shared by the face-clearance helpers.
    floor_assets: list[RenderAsset] | None = None
    wall_solids: list[PreviewLine] | None = None

    def zone_metric(self, zone: RoomZone) -> dict[str, Any]:
        return self.metrics.setdefault(zone.id, {"room_id": zone.id})


# ---------------------------------------------------------------------------
# finding builder + geometry helpers
# ---------------------------------------------------------------------------
def _finding(
    ctx: ReviewContext,
    pitfall_id: str,
    message: str,
    *,
    zone: RoomZone | None = None,
    objects: tuple[str, ...] = (),
    severity: ReviewSeverity | None = None,
    actual: dict[str, Any] | None = None,
    expected: dict[str, Any] | None = None,
    focus: tuple[float, float] | None = None,
) -> ReviewFinding:
    entry = pitfall(pitfall_id)
    if entry is None:  # pragma: no cover - guarded by the KB/registry test
        raise KeyError(f"unknown pitfall {pitfall_id}")
    return ReviewFinding(
        pitfall_id=pitfall_id,
        detector=entry.detect or "",
        severity=severity or entry.severity,
        message=message,
        room_id=zone.id if zone else "",
        room_name=zone.name if zone else "",
        object_ids=[item for item in objects if item],
        actual=actual or {},
        expected=expected or {},
        fix=entry.fix,
        verify=entry.verify,
        source=entry.source,
        url=entry.url,
        focus_x_mm=focus[0] if focus else None,
        focus_y_mm=focus[1] if focus else None,
    )


def _floor_assets(ctx: ReviewContext, category: str | None = None) -> list[RenderAsset]:
    """Pieces that occupy floor space: wall-hung items and opening leaves excluded."""
    return [
        asset
        for asset in ctx.preview.render.assets
        if is_floor_asset(asset)
        and asset.category not in _NON_BLOCKING
        and (category is None or asset.category == category)
    ]


def _room_centroid(ctx: ReviewContext, zone: RoomZone) -> tuple[float, float]:
    cached = ctx.centroids.get(zone.id)
    if cached is None:
        free = ctx.plan.free(zone)
        if free.any():
            rows, cols = np.nonzero(free)
            cached = (float(ctx.plan.xs[cols].mean()), float(ctx.plan.ys[rows].mean()))
        else:
            centre = zone.polygon.centroid
            cached = (float(centre.x), float(centre.y))
        ctx.centroids[zone.id] = cached
    return cached


def _face_points(
    asset: RenderAsset, face: FaceName, *, count: int = 9, span: tuple[float, float] = (0.2, 0.8)
) -> list[tuple[float, float, float, float]]:
    """Points along one face of the rotated rectangle: (x, y, normal_x, normal_y).

    ``span`` is the fraction of the face length to sample (ends are excluded so
    a nightstand beside a bed does not read as zero side clearance).
    """
    nx, ny = _FACE_NORMALS[face]
    angle = math.radians(asset.rotation_deg % 360)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    half_w, half_d = asset.width_mm / 2.0, asset.depth_mm / 2.0
    wnx, wny = nx * cos_a - ny * sin_a, nx * sin_a + ny * cos_a
    points: list[tuple[float, float, float, float]] = []
    for index in range(count):
        t = span[0] + (span[1] - span[0]) * (index / (count - 1) if count > 1 else 0.5)
        along = -1.0 + 2.0 * t
        if nx:
            local_x, local_y = nx * half_w, along * half_d
        else:
            local_x, local_y = along * half_w, ny * half_d
        points.append(
            (
                asset.position.x_mm + local_x * cos_a - local_y * sin_a,
                asset.position.y_mm + local_x * sin_a + local_y * cos_a,
                wnx,
                wny,
            )
        )
    return points


def _rect_polygon(asset: RenderAsset) -> Polygon:
    """Exact footprint of the rotated rectangle (no chair slack, no clearance)."""
    angle = math.radians(asset.rotation_deg % 360)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    half_w, half_d = asset.width_mm / 2.0, asset.depth_mm / 2.0
    return Polygon(
        [
            (
                asset.position.x_mm + u * cos_a - v * sin_a,
                asset.position.y_mm + u * sin_a + v * cos_a,
            )
            for u, v in ((-half_w, -half_d), (half_w, -half_d), (half_w, half_d), (-half_w, half_d))
        ]
    )


def _box_polygon(bounds: tuple[float, float, float, float]) -> Polygon:
    return Polygon(
        [(bounds[0], bounds[1]), (bounds[2], bounds[1]), (bounds[2], bounds[3]), (bounds[0], bounds[3])]
    )


def _wall_gap(x: float, y: float, nx: float, ny: float, wall: PreviewLine) -> float:
    """Gap from a face point to a wall solid that lies ahead of it.

    Walls beside or behind the face do not count (they return infinity), so a
    piece flush against a wall never lowers the clearance of its other faces.
    """
    ax, ay, bx, by = wall.start.x_mm, wall.start.y_mm, wall.end.x_mm, wall.end.y_mm
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    if length2 <= 1e-9:
        return math.inf
    t = min(1.0, max(0.0, ((x - ax) * dx + (y - ay) * dy) / length2))
    vx, vy = ax + t * dx - x, ay + t * dy - y
    if vx * nx + vy * ny <= 1e-6:
        return math.inf
    return max(math.hypot(vx, vy) - wall.width_mm / 2.0, 0.0)


def _asset_gap(x: float, y: float, nx: float, ny: float, other: RenderAsset) -> float:
    """Gap from a face point to another asset's rectangle ahead of it (0 inside)."""
    angle = math.radians(other.rotation_deg % 360)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    dx, dy = x - other.position.x_mm, y - other.position.y_mm
    u, v = dx * cos_a + dy * sin_a, -dx * sin_a + dy * cos_a
    half_w, half_d = other.width_mm / 2.0, other.depth_mm / 2.0
    if abs(u) <= half_w and abs(v) <= half_d:
        return 0.0
    lu = min(max(u, -half_w), half_w) - u
    lv = min(max(v, -half_d), half_d) - v
    vx, vy = lu * cos_a - lv * sin_a, lu * sin_a + lv * cos_a
    if vx * nx + vy * ny <= 1e-6:
        return math.inf
    return math.hypot(vx, vy)


def _face_clearance(
    ctx: ReviewContext, asset: RenderAsset, face: FaceName, *, span: tuple[float, float] = (0.2, 0.8)
) -> float:
    """Exact distance from a face to the nearest wall or piece ahead of it.

    Measured on geometry, not on the lattice: a fridge needs its 50 mm side gap
    to the millimetre, which a 50 mm cell cannot deliver.  Capped at 6 m: a
    piece placed outside every room has no wall ahead at all, and callers
    convert the clearance to int.
    """
    if ctx.floor_assets is None:
        ctx.floor_assets = _floor_assets(ctx)
    if ctx.wall_solids is None:
        ctx.wall_solids = [wall for wall in ctx.preview.construction.walls if wall.renderable]
    best = math.inf
    for x, y, nx, ny in _face_points(asset, face, span=span):
        for wall in ctx.wall_solids:
            best = min(best, _wall_gap(x, y, nx, ny, wall))
        for other in ctx.floor_assets:
            if other.id != asset.id:
                best = min(best, _asset_gap(x, y, nx, ny, other))
    return min(best, 6000.0)


def _front_face(
    ctx: ReviewContext, asset: RenderAsset, zone: RoomZone, toward: tuple[float, float] | None = None
) -> FaceName:
    """The face a person uses: opposite the back, where the back is against the nearest wall.

    A free-standing piece faces ``toward`` when the caller knows what it is for
    (a sofa faces its TV); otherwise the room's free centroid decides.
    """
    clearances = {face: _face_clearance(ctx, asset, face, span=(0.25, 0.75)) for face in _FACE_NORMALS}
    back = min(clearances, key=clearances.get)  # type: ignore[arg-type]
    if clearances[back] <= 350:
        return _OPPOSITE[back]
    cx, cy = toward if toward is not None else _room_centroid(ctx, zone)
    dx, dy = cx - asset.position.x_mm, cy - asset.position.y_mm
    best, best_face = -2.0, "+v"
    for face, _normal in _FACE_NORMALS.items():
        points = _face_points(asset, face, count=1, span=(0.5, 0.5))
        dot = points[0][2] * dx + points[0][3] * dy
        if dot > best:
            best, best_face = dot, face
    return best_face


def _contains_point(asset: RenderAsset, x_mm: float, y_mm: float) -> bool:
    """Exact rotated-rectangle containment (no dining slack, no clearance)."""
    angle = math.radians(asset.rotation_deg % 360)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    dx, dy = x_mm - asset.position.x_mm, y_mm - asset.position.y_mm
    u, v = dx * cos_a + dy * sin_a, -dx * sin_a + dy * cos_a
    return abs(u) <= asset.width_mm / 2.0 and abs(v) <= asset.depth_mm / 2.0


def _is_fridge(asset: RenderAsset) -> bool:
    text = f"{asset.label}{asset.catalog_id}".casefold()
    return "冰箱" in text or "fridge" in text


def _is_dock(asset: RenderAsset) -> bool:
    text = f"{asset.label}{asset.catalog_id}".casefold()
    return "基站" in text or "dock" in text or "扫地机" in text


def _is_coffee(asset: RenderAsset) -> bool:
    text = f"{asset.label}{asset.catalog_id}".casefold()
    return "coffee" in text or "茶几" in text


def _is_dining(asset: RenderAsset) -> bool:
    text = f"{asset.label}{asset.catalog_id}".casefold()
    return "dining" in text or "餐桌" in text


def _center(asset: RenderAsset) -> tuple[float, float]:
    return (float(asset.position.x_mm), float(asset.position.y_mm))


# ---------------------------------------------------------------------------
# circulation
# ---------------------------------------------------------------------------
def detect_walkway_width(ctx: ReviewContext) -> list[ReviewFinding]:
    """Widest way from the entry into each room's most open spot.

    The target is the reachable cell with the most clearance around it: a
    plain stand-in for "where you would stand in this room".
    """
    plan, thresholds = ctx.plan, ctx.thresholds
    free = ~plan.walls & ~plan.assets
    seed = plan.entry_seed(free)
    if seed is None:
        return []
    bottleneck = widest_from_source(free, plan.clearance, seed)
    reachable = bottleneck > 0
    findings: list[ReviewFinding] = []
    for zone in plan.rooms:
        anchor = most_open_cell(zone.mask, np.where(reachable, plan.clearance, -1.0))
        expected = {"min_mm": thresholds.walkway_min_mm}
        if anchor is None:
            ctx.zone_metric(zone)["walkway_mm"] = 0
            cut_off = most_open_cell(zone.mask & free, plan.clearance) or plan.index(*zone.polygon.centroid.coords[0])
            findings.append(
                _finding(
                    ctx,
                    "LAYOUT.WALKWAY.MIN",
                    f"「{zone.name}」与入户门之间没有连通的通道（没有门洞，或被家具/柜体堵死）",
                    zone=zone,
                    actual={"passage_mm": 0},
                    expected=expected,
                    focus=plan.point(*cut_off),
                )
            )
            continue
        value = float(bottleneck[anchor])
        passage = 0 if value <= 0 else round(2.0 * (value - 0.5) * plan.step_mm)
        ctx.zone_metric(zone)["walkway_mm"] = passage
        focus = _bottleneck_point(plan, bottleneck, anchor, value)
        if passage < thresholds.walkway_min_mm:
            findings.append(
                _finding(
                    ctx,
                    "LAYOUT.WALKWAY.MIN",
                    f"通往「{zone.name}」的最窄处只有 {passage} mm（< {thresholds.walkway_min_mm} mm），两人无法错身",
                    zone=zone,
                    actual={"passage_mm": passage},
                    expected=expected,
                    focus=focus,
                )
            )
        elif passage < thresholds.walkway_comfort_mm:
            findings.append(
                _finding(
                    ctx,
                    "LAYOUT.WALKWAY.COMFORT",
                    f"通往「{zone.name}」的通道 {passage} mm，只能侧身通过（舒适 ≥ {thresholds.walkway_comfort_mm} mm）",
                    zone=zone,
                    actual={"passage_mm": passage},
                    expected={"comfort_mm": thresholds.walkway_comfort_mm},
                    focus=focus,
                )
            )
    return findings


def _bottleneck_point(plan: PlanGrid, bottleneck: np.ndarray, anchor: tuple[int, int], value: float) -> tuple[float, float]:
    """A cell on the widest path where the pinch actually happens."""
    if value <= 0:
        return plan.point(*anchor)
    candidates = (bottleneck >= value - 1e-9) & (np.abs(plan.clearance - value) < 0.5)
    if not candidates.any():
        return plan.point(*anchor)
    rows, cols = np.nonzero(candidates)
    nearest = int(np.argmin((rows - anchor[0]) ** 2 + (cols - anchor[1]) ** 2))
    return plan.point(int(rows[nearest]), int(cols[nearest]))


def detect_door_swing(ctx: ReviewContext) -> list[ReviewFinding]:
    construction = ctx.preview.construction
    zones = _door_approach_zones(construction.openings, construction.walls)
    if not zones:
        return []
    openings = {opening.id: opening for opening in construction.openings}
    findings: list[ReviewFinding] = []
    for asset in _floor_assets(ctx):
        footprint = _rect_polygon(asset)
        for opening_id, _side, bounds in zones:
            overlap = footprint.intersection(_box_polygon(bounds)).area
            if overlap > 0.1e6:
                opening = openings.get(opening_id)
                label = f"门（{opening.width_mm} mm）" if opening else "门"
                findings.append(
                    _finding(
                        ctx,
                        "LAYOUT.DOOR.SWING",
                        f"「{asset.label}」挡住了{label}的开启范围，门只能开一半",
                        zone=ctx.plan.room_of_asset(asset),
                        objects=(asset.id, opening_id),
                        actual={"overlap_m2": round(overlap / 1e6, 2)},
                        focus=_center(asset),
                    )
                )
                break
    return findings


def _bed_head_face(ctx: ReviewContext, bed: RenderAsset) -> FaceName:
    clearances = {face: _face_clearance(ctx, bed, face, span=(0.25, 0.75)) for face in _FACE_NORMALS}
    closest = min(clearances, key=clearances.get)  # type: ignore[arg-type]
    return closest if clearances[closest] <= 150 else "-v"


def detect_wall_overlap(ctx: ReviewContext) -> list[ReviewFinding]:
    """A footprint sharing real area with a wall solid: the piece sits inside the wall.

    The agent tools refuse such placements, but a viewport drag or a CAD
    import can still produce one, so the review keeps an eye on it.
    """
    solids = ctx.wall_solids or [wall for wall in ctx.preview.construction.walls if wall.renderable]
    bands = [
        (
            wall.id,
            LineString([(wall.start.x_mm, wall.start.y_mm), (wall.end.x_mm, wall.end.y_mm)]).buffer(
                wall.width_mm / 2.0, cap_style=2
            ),
        )
        for wall in solids
    ]
    findings: list[ReviewFinding] = []
    for asset in _floor_assets(ctx):
        footprint = _rect_polygon(asset)
        worst_id, worst_area = "", 0.0
        for wall_id, band in bands:
            area = footprint.intersection(band).area
            if area > worst_area:
                worst_id, worst_area = wall_id, area
        if worst_area > 0.05e6:
            findings.append(
                _finding(
                    ctx,
                    "LAYOUT.WALL.OVERLAP",
                    f"「{asset.label}」有 {worst_area / 1e6:.2f} m² 压在墙体里，摆放位置和净空尺寸都不成立",
                    zone=ctx.plan.room_of_asset(asset),
                    objects=(asset.id, worst_id),
                    actual={"overlap_m2": round(worst_area / 1e6, 2)},
                    focus=_center(asset),
                )
            )
    return findings


def detect_bed_clearance(ctx: ReviewContext) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    for bed in _floor_assets(ctx, "bed"):
        zone = ctx.plan.room_of_asset(bed)
        head = _bed_head_face(ctx, bed)
        foot = _OPPOSITE[head]
        sides = [face for face in _FACE_NORMALS if face not in (head, foot)]
        side_values = {face: int(_face_clearance(ctx, bed, face, span=(0.25, 0.75))) for face in sides}
        foot_value = int(_face_clearance(ctx, bed, foot, span=(0.25, 0.75)))
        widest = max(side_values.values())
        severity: ReviewSeverity = "warning" if bed.width_mm >= 1200 else "suggestion"
        if widest < ctx.thresholds.bed_side_mm:
            findings.append(
                _finding(
                    ctx,
                    "LAYOUT.BED.SIDE",
                    f"「{bed.label}」两侧最宽只有 {widest} mm（< {ctx.thresholds.bed_side_mm} mm），上下床要侧身"
                    if severity == "warning"
                    else f"「{bed.label}」是单人床贴墙摆法，另一侧 {widest} mm，双人使用会挤",
                    zone=zone,
                    objects=(bed.id,),
                    severity=severity,
                    actual={"sides_mm": sorted(side_values.values()), "head_face": head},
                    expected={"min_mm": ctx.thresholds.bed_side_mm},
                    focus=_center(bed),
                )
            )
        if foot_value < ctx.thresholds.bed_side_mm:
            findings.append(
                _finding(
                    ctx,
                    "LAYOUT.BED.FOOT",
                    f"「{bed.label}」床尾通道 {foot_value} mm（< {ctx.thresholds.bed_side_mm} mm）",
                    zone=zone,
                    objects=(bed.id,),
                    actual={"foot_mm": foot_value},
                    expected={"min_mm": ctx.thresholds.bed_side_mm},
                    focus=_center(bed),
                )
            )
    return findings


def detect_cabinet_clearance(ctx: ReviewContext) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    for cabinet in _floor_assets(ctx, "cabinet"):
        if cabinet.height_mm < 1500:
            continue
        zone = ctx.plan.room_of_asset(cabinet)
        if zone is None:
            continue
        front = _front_face(ctx, cabinet, zone)
        clearance = int(_face_clearance(ctx, cabinet, front, span=(0.15, 0.85)))
        if clearance >= ctx.thresholds.cabinet_front_mm:
            continue
        severity: ReviewSeverity = "fail" if clearance < 600 else "warning"
        findings.append(
            _finding(
                ctx,
                "CABINET.DOOR.CLEAR",
                f"「{cabinet.label}」门前只有 {clearance} mm（≥ {ctx.thresholds.cabinet_front_mm} mm 才能开门+站人）",
                zone=zone,
                objects=(cabinet.id,),
                severity=severity,
                actual={"front_mm": clearance},
                expected={"min_mm": ctx.thresholds.cabinet_front_mm},
                focus=_center(cabinet),
            )
        )
    return findings


def detect_dining_pullout(ctx: ReviewContext) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    for table in _floor_assets(ctx, "table"):
        if not _is_dining(table):
            continue
        long_faces = ("+v", "-v") if table.width_mm >= table.depth_mm else ("+u", "-u")
        values = {face: int(_face_clearance(ctx, table, face, span=(0.2, 0.8))) for face in long_faces}
        worst = min(values.values())
        if worst >= ctx.thresholds.dining_pullout_mm:
            continue
        findings.append(
            _finding(
                ctx,
                "LAYOUT.DINING.PULLOUT",
                f"「{table.label}」长边离墙/家具 {worst} mm（餐椅拉出入座需 ≥ {ctx.thresholds.dining_pullout_mm} mm，兼走道 ≥ 1300 mm）",
                zone=ctx.plan.room_of_asset(table),
                objects=(table.id,),
                actual={"long_sides_mm": sorted(values.values())},
                expected={"min_mm": ctx.thresholds.dining_pullout_mm},
                focus=_center(table),
            )
        )
    return findings


def detect_sofa_coffee_gap(ctx: ReviewContext) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    for sofa in _floor_assets(ctx, "sofa"):
        zone = ctx.plan.room_of_asset(sofa)
        in_zone = [a for a in ctx.preview.render.assets if ctx.plan.room_of_asset(a) is zone]
        coffee = [a for a in in_zone if _is_coffee(a)]
        if zone is None or not coffee:
            continue
        # A free-standing sofa faces its TV when there is one, else its coffee table.
        tv = next((a for a in in_zone if a.category == "tv"), None)
        front = _front_face(ctx, sofa, zone, toward=_center(tv) if tv else _center(coffee[0]))
        gap = int(_face_clearance(ctx, sofa, front, span=(0.3, 0.7)))
        if gap < ctx.thresholds.sofa_coffee_min_mm:
            message = f"沙发到茶几只有 {gap} mm（< {ctx.thresholds.sofa_coffee_min_mm} mm），伸不开腿"
        elif gap > ctx.thresholds.sofa_coffee_max_mm:
            message = f"沙发到茶几 {gap} mm（> {ctx.thresholds.sofa_coffee_max_mm} mm），坐着够不到茶几"
        else:
            continue
        findings.append(
            _finding(
                ctx,
                "LAYOUT.SOFA.COFFEE",
                message,
                zone=zone,
                objects=(sofa.id,),
                actual={"gap_mm": gap},
                expected={"min_mm": ctx.thresholds.sofa_coffee_min_mm, "max_mm": ctx.thresholds.sofa_coffee_max_mm},
                focus=_center(sofa),
            )
        )
    return findings


def detect_tv_distance(ctx: ReviewContext) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    for tv in ctx.preview.render.assets:
        if tv.category != "tv":
            continue
        zone = ctx.plan.room_of_asset(tv)
        if zone is None:
            continue
        sofas = [a for a in _floor_assets(ctx, "sofa") if ctx.plan.room_of_asset(a) is zone]
        if not sofas:
            continue
        sofa = min(sofas, key=lambda a: math.hypot(a.position.x_mm - tv.position.x_mm, a.position.y_mm - tv.position.y_mm))
        sofa_polygon = _rect_polygon(sofa)
        face_points = _face_points(tv, _front_face(ctx, tv, zone), count=5, span=(0.2, 0.8))
        front_line = LineString([(x, y) for x, y, _nx, _ny in face_points])
        gap = float(front_line.distance(sofa_polygon))
        diagonal_mm = tv.width_mm / 0.8716  # 16:9
        ratio = gap / diagonal_mm if diagonal_mm > 0 else 0.0
        inches = diagonal_mm / 25.4
        if ratio < ctx.thresholds.tv_min_ratio:
            message = f"{inches:.0f} 寸电视离沙发 {gap / 1000.0:.1f} m（{ratio:.1f}× 对角线），偏近；建议 ≥ {ctx.thresholds.tv_min_ratio}× 或选小一号"
        elif ratio > ctx.thresholds.tv_max_ratio:
            message = f"{inches:.0f} 寸电视离沙发 {gap / 1000.0:.1f} m（{ratio:.1f}× 对角线），偏远看不清；可加大尺寸或拉近沙发"
        else:
            continue
        findings.append(
            _finding(
                ctx,
                "LAYOUT.TV.DISTANCE",
                message,
                zone=zone,
                objects=(tv.id, sofa.id),
                actual={"distance_mm": int(gap), "diagonal_mm": int(diagonal_mm), "ratio": round(ratio, 2)},
                expected={"min_ratio": ctx.thresholds.tv_min_ratio, "max_ratio": ctx.thresholds.tv_max_ratio},
                focus=_center(tv),
            )
        )
    return findings


def detect_bed_toilet_wall(ctx: ReviewContext) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    bathrooms = [zone for zone in ctx.plan.rooms if zone.type == "bathroom"]
    if not bathrooms:
        return findings
    for bed in _floor_assets(ctx, "bed"):
        zone = ctx.plan.room_of_asset(bed)
        if zone is not None and zone.type == "bathroom":
            continue
        head = _bed_head_face(ctx, bed)
        points = _face_points(bed, head, count=5, span=(0.2, 0.8))
        for bathroom in bathrooms:
            buffer = bathroom.polygon.buffer(260.0)
            if any(buffer.contains(Point(x + nx * 220.0, y + ny * 220.0)) for x, y, nx, ny in points):
                findings.append(
                    _finding(
                        ctx,
                        "LAYOUT.BED.TOILET.WALL",
                        f"「{bed.label}」的床头贴着「{bathroom.name}」的隔墙：冲水声和返潮都会顺着这面墙过来",
                        zone=zone,
                        objects=(bed.id,),
                        actual={"bathroom": bathroom.name},
                        focus=_center(bed),
                    )
                )
                break
    return findings


def detect_door_facing(ctx: ReviewContext) -> list[ReviewFinding]:
    construction = ctx.preview.construction
    walls = {wall.id: wall for wall in construction.walls}
    doors: list[tuple[PreviewOpening, tuple[float, float], list[str]]] = []
    for opening in construction.openings:
        if opening.kind != "door":
            continue
        host = walls.get(opening.host_wall_id or "")
        if host is None:
            continue
        dx, dy = host.end.x_mm - host.start.x_mm, host.end.y_mm - host.start.y_mm
        length = math.hypot(dx, dy) or 1.0
        normal = (-dy / length, dx / length)
        names = []
        for sign in (1, -1):
            zone = ctx.plan.room_at(opening.position.x_mm + normal[0] * 420 * sign, opening.position.y_mm + normal[1] * 420 * sign)
            if zone is not None and zone.name not in names:
                names.append(zone.name)
        doors.append((opening, normal, names))
    findings: list[ReviewFinding] = []
    wet = {"bathroom", "kitchen"}
    for i in range(len(doors)):
        for j in range(i + 1, len(doors)):
            first, second = doors[i], doors[j]
            dx = second[0].position.x_mm - first[0].position.x_mm
            dy = second[0].position.y_mm - first[0].position.y_mm
            distance = math.hypot(dx, dy)
            if distance > 2500 or distance < 1:
                continue
            aligned = abs((dx * first[1][0] + dy * first[1][1]) / distance)
            if aligned < 0.9:
                continue
            types = []
            for opening, normal, _names in (first, second):
                for sign in (1, -1):
                    zone = ctx.plan.room_at(opening.position.x_mm + normal[0] * 420 * sign, opening.position.y_mm + normal[1] * 420 * sign)
                    if zone is not None:
                        types.append(zone.type)
            if not wet.intersection(types):
                continue
            findings.append(
                _finding(
                    ctx,
                    "LAYOUT.BEDROOM.BATH.DOOR",
                    f"「{'/'.join(first[2]) or '门'}」与「{'/'.join(second[2]) or '门'}」的门正对（{distance / 1000.0:.1f} m），湿气和视线直通",
                    actual={"distance_mm": int(distance)},
                    focus=(first[0].position.x_mm, first[0].position.y_mm),
                )
            )
    return findings


def detect_fridge_clearance(ctx: ReviewContext) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    for fridge in _floor_assets(ctx):
        if not _is_fridge(fridge):
            continue
        zone = ctx.plan.room_of_asset(fridge)
        if zone is None:
            continue
        front = _front_face(ctx, fridge, zone)
        back = _OPPOSITE[front]
        sides = [face for face in _FACE_NORMALS if face not in (front, back)]
        side = min(int(_face_clearance(ctx, fridge, face, span=(0.15, 0.85))) for face in sides)
        back_mm = int(_face_clearance(ctx, fridge, back, span=(0.15, 0.85)))
        if side < ctx.thresholds.fridge_side_min_mm or back_mm < ctx.thresholds.fridge_back_min_mm:
            findings.append(
                _finding(
                    ctx,
                    "APPLIANCE.FRIDGE.GAP",
                    f"「{fridge.label}」两侧 {side} mm、背部 {back_mm} mm，散热空间不足（普通冰箱两侧 ≥ {ctx.thresholds.fridge_side_min_mm}、背部 ≥ {ctx.thresholds.fridge_back_min_mm} mm；零嵌机型按官方预留图 ±3 mm）",
                    zone=zone,
                    objects=(fridge.id,),
                    actual={"sides_mm": side, "back_mm": back_mm},
                    expected={"sides_min_mm": ctx.thresholds.fridge_side_min_mm, "back_min_mm": ctx.thresholds.fridge_back_min_mm},
                    focus=_center(fridge),
                )
            )
        elif side < ctx.thresholds.fridge_hinge_mm:
            findings.append(
                _finding(
                    ctx,
                    "APPLIANCE.FRIDGE.HINGE",
                    f"「{fridge.label}」侧边只有 {side} mm（< {ctx.thresholds.fridge_hinge_mm} mm），非直角铰链的门开不到位、抽屉拉不出",
                    zone=zone,
                    objects=(fridge.id,),
                    actual={"sides_mm": side},
                    expected={"hinge_mm": ctx.thresholds.fridge_hinge_mm},
                    focus=_center(fridge),
                )
            )
    return findings


def detect_curtain_cabinet(ctx: ReviewContext) -> list[ReviewFinding]:
    construction = ctx.preview.construction
    walls = {wall.id: wall for wall in construction.walls}
    tall = [asset for asset in _floor_assets(ctx, "cabinet") if asset.height_mm >= 1500]
    if not tall:
        return []
    findings: list[ReviewFinding] = []
    for window in construction.openings:
        if window.kind != "window":
            continue
        host = walls.get(window.host_wall_id or "")
        if host is None:
            continue
        dx, dy = host.end.x_mm - host.start.x_mm, host.end.y_mm - host.start.y_mm
        length = math.hypot(dx, dy) or 1.0
        ux, uy = dx / length, dy / length
        nx, ny = -uy, ux
        centre = (window.position.x_mm - host.start.x_mm) * ux + (window.position.y_mm - host.start.y_mm) * uy
        low, high = centre - window.width_mm / 2.0, centre + window.width_mm / 2.0
        across = host.width_mm / 2.0 + ctx.thresholds.curtain_cabinet_mm
        corners = [
            (host.start.x_mm + ux * along + nx * offset, host.start.y_mm + uy * along + ny * offset)
            for along, offset in ((low, -across), (high, -across), (high, across), (low, across))
        ]
        band = Polygon(corners)
        if not band.is_valid:
            continue
        for cabinet in tall:
            footprint = _rect_polygon(cabinet)
            if footprint.intersection(band).area > 0.05e6:
                findings.append(
                    _finding(
                        ctx,
                        "CABINET.CURTAIN",
                        f"「{cabinet.label}」顶着窗户（{int(window.width_mm)} mm 宽）摆放，窗帘拉不到底",
                        zone=ctx.plan.room_of_asset(cabinet),
                        objects=(cabinet.id, window.id),
                        focus=_center(cabinet),
                    )
                )
    return findings


def detect_daylight_ratio(ctx: ReviewContext) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    for zone in ctx.plan.rooms:
        if zone.type not in {"living_room", "bedroom", "kitchen"} or zone.area_m2 < 2:
            continue
        windows = [
            opening
            for opening in ctx.plan.openings
            if opening.kind == "window" and zone.polygon.buffer(300.0).contains(Point(opening.position.x_mm, opening.position.y_mm))
        ]
        ratio = round(daylight_ratio(windows, zone.area_m2), 3)
        ctx.zone_metric(zone)["daylight_ratio"] = ratio
        if not windows:
            findings.append(
                _finding(
                    ctx,
                    "NATURAL.DAYLIGHT.RATIO",
                    f"「{zone.name}」没有外窗，白天也要开灯（暗房）",
                    zone=zone,
                    actual={"ratio": 0.0},
                    expected={"min_ratio": ctx.thresholds.daylight_ratio_min},
                )
            )
        elif ratio < ctx.thresholds.daylight_ratio_min:
            findings.append(
                _finding(
                    ctx,
                    "NATURAL.DAYLIGHT.RATIO",
                    f"「{zone.name}」窗地比 {ratio:.2f}（< 1/7 ≈ {ctx.thresholds.daylight_ratio_min:.2f}），采光偏暗",
                    zone=zone,
                    actual={"ratio": ratio, "glazed_m2": round(sum(w.width_mm * w.height_mm for w in windows) / 1e6, 2)},
                    expected={"min_ratio": ctx.thresholds.daylight_ratio_min},
                )
            )
    return findings


# ---------------------------------------------------------------------------
# mep
# ---------------------------------------------------------------------------
def detect_socket_covered(ctx: ReviewContext) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    assets = _floor_assets(ctx)
    for point in ctx.preview.mep.points:
        kind = point.point_kind or ""
        if kind not in _COVERED_KINDS:
            continue
        covering = [asset for asset in assets if _contains_point(asset, point.position.x_mm, point.position.y_mm)]
        if not covering:
            continue
        asset = covering[0]
        zone = ctx.plan.room_of_asset(asset)
        if asset.category == "ac" and kind in _POWER_KINDS:
            findings.append(
                _finding(
                    ctx,
                    "MEP.AC.SOCKET",
                    f"插座「{point.label}」留在空调机身正后方，插头插不上",
                    zone=zone,
                    objects=(asset.id, point.id),
                    focus=_center(asset),
                )
            )
        elif kind in _POWER_KINDS or kind == "distribution_panel":
            label = "插座" if kind in _POWER_KINDS else "配电箱"
            findings.append(
                _finding(
                    ctx,
                    "CABINET.SOCKET.COVERED",
                    f"{label}「{point.label}」被「{asset.label}」整个挡住，入住后只能拉插线板",
                    zone=zone,
                    objects=(asset.id, point.id),
                    focus=(float(point.position.x_mm), float(point.position.y_mm)),
                )
            )
    return findings


def detect_socket_near_water(ctx: ReviewContext) -> list[ReviewFinding]:
    points = ctx.preview.mep.points
    wet = [point for point in points if point.point_kind in _WET_KINDS]
    findings: list[ReviewFinding] = []
    for point in points:
        if point.system != "power" or point.point_kind not in _POWER_KINDS:
            continue
        nearest = min(
            (math.hypot(point.position.x_mm - w.position.x_mm, point.position.y_mm - w.position.y_mm) for w in wet),
            default=math.inf,
        )
        if nearest < ctx.thresholds.socket_water_mm:
            findings.append(
                _finding(
                    ctx,
                    "MEP.SOCKET.WATER",
                    f"插座「{point.label}」距用水点 {nearest:.0f} mm（< {ctx.thresholds.socket_water_mm} mm），需防溅盒并做等电位联结",
                    zone=ctx.plan.room_at(point.position.x_mm, point.position.y_mm),
                    objects=(point.id,),
                    actual={"distance_mm": int(nearest)},
                    expected={"min_mm": ctx.thresholds.socket_water_mm},
                    focus=(float(point.position.x_mm), float(point.position.y_mm)),
                )
            )
    return findings


def detect_socket_coverage(ctx: ReviewContext) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    sockets = [p for p in ctx.preview.mep.points if p.system == "power" and p.point_kind == "socket"]
    for zone in ctx.plan.rooms:
        need = ctx.thresholds.socket_min_per_room.get(zone.type)
        if need is None:
            continue
        count = sum(zone.polygon.contains(Point(p.position.x_mm, p.position.y_mm)) for p in sockets)
        if count >= need:
            continue
        findings.append(
            _finding(
                ctx,
                "MEP.SOCKET.MISSING",
                f"「{zone.name}」只有 {count} 个插座（建议 ≥ {need}）：{_SOCKET_SPOTS.get(zone.type, '按家具摆位补点位')}，再多留 1–2 个备用",
                zone=zone,
                actual={"count": count},
                expected={"min_count": need},
            )
        )
    return findings


# ---------------------------------------------------------------------------
# hvac
# ---------------------------------------------------------------------------
def detect_ac_capacity(ctx: ReviewContext) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    zones = {zone.id: zone for zone in ctx.plan.rooms}
    for zone_id, (_grid, _summary, units) in ctx.airflow.items():
        room = zones.get(zone_id)
        if room is None or room.area_m2 < 4:
            continue
        for unit in units:
            per_m2 = unit.capacity_w / room.area_m2
            suffix = "" if unit.capacity_known else "（型号未标匹数，按 1.5 匹估算）"
            if per_m2 < ctx.thresholds.ac_min_w_per_m2:
                need_w = ctx.thresholds.ac_min_w_per_m2 * room.area_m2
                findings.append(
                    _finding(
                        ctx,
                        "HVAC.CAPACITY.UNDER",
                        f"「{room.name}」{room.area_m2:.0f} m² 配「{unit.label}」（{unit.capacity_w:.0f} W，{per_m2:.0f} W/㎡）偏小{suffix}；建议 ≥ {need_w:.0f} W，西晒/顶楼/层高 > 3 m 再加一档",
                        zone=room,
                        objects=(unit.asset_id,),
                        actual={"capacity_w": unit.capacity_w, "w_per_m2": round(per_m2), "area_m2": round(room.area_m2, 1)},
                        expected={"min_w_per_m2": ctx.thresholds.ac_min_w_per_m2},
                        focus=(unit.x_mm, unit.y_mm),
                    )
                )
            elif per_m2 > ctx.thresholds.ac_max_w_per_m2:
                findings.append(
                    _finding(
                        ctx,
                        "HVAC.CAPACITY.OVER",
                        f"「{room.name}」{room.area_m2:.0f} m² 配「{unit.label}」（{per_m2:.0f} W/㎡）偏大，压缩机频繁启停反而费电",
                        zone=room,
                        objects=(unit.asset_id,),
                        actual={"capacity_w": unit.capacity_w, "w_per_m2": round(per_m2), "area_m2": round(room.area_m2, 1)},
                        expected={"max_w_per_m2": ctx.thresholds.ac_max_w_per_m2},
                        focus=(unit.x_mm, unit.y_mm),
                    )
                )
    return findings


def detect_ac_direct_blow(ctx: ReviewContext) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    zones = {zone.id: zone for zone in ctx.plan.rooms}
    for zone_id, (_grid, _summary, units) in ctx.airflow.items():
        zone = zones[zone_id]
        for unit in units:
            for target in _floor_assets(ctx):
                if target.category not in {"bed", "sofa"} or ctx.plan.room_of_asset(target) is not zone:
                    continue
                z_m = 0.6 if target.category == "bed" else 1.0
                samples = [_center(target)] + [(x, y) for x, y, _nx, _ny in _face_points(target, "+v", count=3, span=(0.2, 0.8))]
                samples += [(x, y) for x, y, _nx, _ny in _face_points(target, "-v", count=3, span=(0.2, 0.8))]
                speeds = []
                for x, y in samples:
                    along, lateral = unit.local(x, y)
                    speeds.append(jet_speed_at(unit, along, lateral, z_m))
                speed = max(speeds)
                if speed < ctx.thresholds.ac_direct_blow_mps:
                    continue
                findings.append(
                    _finding(
                        ctx,
                        "HVAC.DIRECT.BLOW",
                        f"「{unit.label}」的气流落在「{target.label}」上（约 {speed:.1f} m/s），睡卧/久坐会被直吹；建议装在床尾侧墙或与沙发垂直的墙面，横向出风",
                        zone=zone,
                        objects=(unit.asset_id, target.id),
                        actual={"speed_mps": round(speed, 2), "landing_mm": int(unit.landing_mm)},
                        expected={"max_mps": ctx.thresholds.ac_direct_blow_mps},
                        focus=_center(target),
                    )
                )
    return findings


def detect_ac_blocked(ctx: ReviewContext) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    for _zone_id, (_grid, _summary, units) in ctx.airflow.items():
        units_by_id = {asset.id: asset for asset in ctx.preview.render.assets}
        for unit in units:
            unit_shape = _rect_polygon(units_by_id[unit.asset_id]) if unit.asset_id in units_by_id else None
            for other in _floor_assets(ctx):
                if other.id == unit.asset_id or other.height_mm < 1200:
                    continue
                dx = other.position.x_mm - unit.x_mm
                dy = other.position.y_mm - unit.y_mm
                if dx * unit.dir_x + dy * unit.dir_y <= 0:
                    continue
                blocked = unit_shape is None or unit_shape.distance(_rect_polygon(other)) < ctx.thresholds.ac_block_mm
                if blocked:
                    findings.append(
                        _finding(
                            ctx,
                            "HVAC.BLOCKED",
                            f"「{other.label}」（高 {other.height_mm} mm）挡在「{unit.label}」前方 {ctx.thresholds.ac_block_mm} mm 内，回风不畅",
                            zone=ctx.plan.room_of_asset(other),
                            objects=(unit.asset_id, other.id),
                            focus=_center(other),
                        )
                    )
    return findings


def detect_airflow_coverage(ctx: ReviewContext) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    zones = {zone.id: zone for zone in ctx.plan.rooms}
    for zone_id, (_grid, summary, units) in ctx.airflow.items():
        zone = zones[zone_id]
        if not units or summary["coverage_pct"] >= ctx.thresholds.airflow_min_coverage_pct:
            continue
        findings.append(
            _finding(
                ctx,
                "HVAC.AIRFLOW.DEAD",
                f"「{zone.name}」约 {100 - summary['coverage_pct']:.0f}% 的区域风速低于 {ctx.thresholds.airflow_min_mps} m/s（气流死角，{summary['dead_pct']:.0f}% 基本无风）；调整内机位置/出风方向或加循环扇",
                zone=zone,
                actual={"coverage_pct": summary["coverage_pct"], "dead_pct": summary["dead_pct"], "landing_mm": summary["landing_mm"]},
                expected={"min_coverage_pct": ctx.thresholds.airflow_min_coverage_pct},
            )
        )
    return findings


# ---------------------------------------------------------------------------
# lighting
# ---------------------------------------------------------------------------
def detect_lighting_level(ctx: ReviewContext) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    zones = {zone.id: zone for zone in ctx.plan.rooms}
    for zone_id, (_grid, summary) in ctx.lighting.items():
        zone = zones[zone_id]
        if zone.type in {"courtyard"}:
            continue  # open air: no ceiling, no fixtures, no target
        target = ctx.thresholds.light_targets.get(zone.type, ctx.thresholds.light_targets.get("other", 50))
        if summary["fixture_count"] == 0:
            findings.append(
                _finding(
                    ctx,
                    "LIGHT.LEVEL",
                    f"「{zone.name}」没有灯具点位（目标 {target} lx）",
                    zone=zone,
                    actual={"mean_lx": 0},
                    expected={"target_lx": target},
                )
            )
        elif summary["interior_mean_lx"] < target:
            findings.append(
                _finding(
                    ctx,
                    "LIGHT.LEVEL",
                    f"「{zone.name}」平均照度约 {summary['interior_mean_lx']:.0f} lx（目标 {target} lx，GB 50034），{summary['coverage_pct']:.0f}% 区域达标",
                    zone=zone,
                    actual={"mean_lx": summary["interior_mean_lx"], "coverage_pct": summary["coverage_pct"]},
                    expected={"target_lx": target},
                    severity="warning",
                )
            )
        elif summary["coverage_pct"] < ctx.thresholds.light_coverage_min_pct:
            findings.append(
                _finding(
                    ctx,
                    "LIGHT.LEVEL",
                    f"「{zone.name}」平均 {summary['interior_mean_lx']:.0f} lx 达标，但 {100 - summary['coverage_pct']:.0f}% 区域低于 {target} lx，边角偏暗",
                    zone=zone,
                    actual={"mean_lx": summary["interior_mean_lx"], "coverage_pct": summary["coverage_pct"]},
                    expected={"target_lx": target, "min_coverage_pct": ctx.thresholds.light_coverage_min_pct},
                    severity="suggestion",
                )
            )
    return findings


def detect_light_spacing(ctx: ReviewContext) -> list[ReviewFinding]:
    construction = ctx.preview.construction
    lines = [LineString([(w.start.x_mm, w.start.y_mm), (w.end.x_mm, w.end.y_mm)]) for w in construction.walls]
    findings: list[ReviewFinding] = []
    fixtures = [f for f in ctx.preview.render.light_fixtures if f.kind == "downlight"]
    by_room: dict[str, list[Any]] = {}
    for fixture in fixtures:
        zone = ctx.plan.room_at(fixture.position.x_mm, fixture.position.y_mm)
        if zone is not None:
            by_room.setdefault(zone.id, []).append(fixture)
    for zone in ctx.plan.rooms:
        items = by_room.get(zone.id)
        if not items:
            continue
        far = 0
        if len(items) >= 2:
            for fixture in items:
                nearest = min(
                    math.hypot(fixture.position.x_mm - o.position.x_mm, fixture.position.y_mm - o.position.y_mm)
                    for o in items
                    if o is not fixture
                )
                if nearest > ctx.thresholds.light_spacing_max_mm:
                    far += 1
        near_wall = sum(
            1
            for fixture in items
            if lines and min(line.distance(Point(fixture.position.x_mm, fixture.position.y_mm)) for line in lines) < ctx.thresholds.light_wall_min_mm
        )
        if far or near_wall:
            findings.append(
                _finding(
                    ctx,
                    "LIGHT.SPACING",
                    f"「{zone.name}」{far} 个筒灯间距超过 {ctx.thresholds.light_spacing_max_mm} mm、{near_wall} 个离墙不足 {ctx.thresholds.light_wall_min_mm} mm（建议间距 900–1100、离墙 150–300 mm）",
                    zone=zone,
                    actual={"too_far": far, "too_close_to_wall": near_wall},
                    expected={"max_spacing_mm": ctx.thresholds.light_spacing_max_mm, "min_wall_mm": ctx.thresholds.light_wall_min_mm},
                )
            )
    return findings


def detect_reading_lamp(ctx: ReviewContext) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    lamps = _floor_assets(ctx, "table_lamp")
    for zone in ctx.plan.rooms:
        if zone.type not in {"living_room", "bedroom"}:
            continue
        wants = "sofa" if zone.type == "living_room" else "bed"
        if not any(a.category == wants and ctx.plan.room_of_asset(a) is zone for a in ctx.preview.render.assets):
            continue
        if any(ctx.plan.room_of_asset(lamp) is zone for lamp in lamps):
            continue
        findings.append(
            _finding(
                ctx,
                "LIGHT.TASK.READ",
                f"「{zone.name}」{'沙发旁' if wants == 'sofa' else '床头'}没有阅读灯（看书只能靠顶灯，任务照明建议 300 lx）",
                zone=zone,
            )
        )
    return findings


# ---------------------------------------------------------------------------
# robot vacuum
# ---------------------------------------------------------------------------
def detect_robot_under_furniture(ctx: ReviewContext) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    targets = [
        asset
        for asset in _floor_assets(ctx)
        if asset.category in {"bed", "sofa", "tv_cabinet"} or (asset.category == "cabinet" and asset.height_mm < 900)
    ]
    grouped: dict[str, list[RenderAsset]] = {}
    for asset in targets:
        zone = ctx.plan.room_of_asset(asset)
        grouped.setdefault(zone.id if zone else "", []).append(asset)
    thin = ctx.thresholds.robot_under_thin_mm
    ok = ctx.thresholds.robot_under_ok_mm
    for zone_id, items in grouped.items():
        zone = next((item for item in ctx.plan.rooms if item.id == zone_id), None)
        unknown = [a for a in items if ctx.plan.under_clearance(a) < 0]
        low = [a for a in items if 0 <= ctx.plan.under_clearance(a) < thin]
        narrow = [a for a in items if thin <= ctx.plan.under_clearance(a) < ok]
        if low:
            names = "、".join(f"「{a.label}」底部 {ctx.plan.under_clearance(a)} mm" for a in low)
            findings.append(
                _finding(
                    ctx,
                    "ROBOT.UNDER.CLEARANCE",
                    f"{names}：扫地机进不去，家具底下永远扫不到",
                    zone=zone,
                    objects=tuple(a.id for a in low),
                    severity="warning",
                    actual={"under_mm": [ctx.plan.under_clearance(a) for a in low]},
                    expected={"min_mm": ok},
                    focus=_center(low[0]),
                )
            )
        if narrow:
            findings.append(
                _finding(
                    ctx,
                    "ROBOT.UNDER.CLEARANCE",
                    f"「{'」「'.join(a.label for a in narrow)}」底部 {thin}–{ok} mm，只有超薄机进得去",
                    zone=zone,
                    objects=tuple(a.id for a in narrow),
                    actual={"under_mm": [ctx.plan.under_clearance(a) for a in narrow]},
                    expected={"min_mm": ok},
                    focus=_center(narrow[0]),
                )
            )
        if unknown:
            findings.append(
                _finding(
                    ctx,
                    "ROBOT.UNDER.CLEARANCE",
                    f"「{zone.name if zone else '公共区域'}」的{'、'.join(a.label for a in unknown)}底部净高未知，扫地机按进不去计算；下单前量床底/沙发底/电视柜下三处（常规机 ≥ {ok} mm）",
                    zone=zone,
                    objects=tuple(a.id for a in unknown),
                    severity="suggestion",
                    expected={"min_mm": ok},
                    focus=_center(unknown[0]),
                )
            )
    return findings


def detect_robot_passage(ctx: ReviewContext) -> list[ReviewFinding]:
    if ctx.robot is None:
        return []
    findings: list[ReviewFinding] = []
    need = ctx.thresholds.robot_diameter_mm + ctx.thresholds.robot_passage_extra_mm
    for room in ctx.robot.rooms:
        if room.passage_mm >= need:
            continue
        zone = next((item for item in ctx.plan.rooms if item.id == room.room_id), None)
        message = (
            f"「{room.room_name}」与基站之间没有扫地机能走的通道（没有门洞，或被家具堵死）"
            if room.passage_mm <= 0
            else f"通往「{room.room_name}」的通道约 {room.passage_mm} mm，扫地机（机身 {ctx.thresholds.robot_diameter_mm} + 余量 {ctx.thresholds.robot_passage_extra_mm}）过不去"
        )
        findings.append(
            _finding(
                ctx,
                "ROBOT.PASSAGE",
                message,
                zone=zone,
                actual={"passage_mm": room.passage_mm},
                expected={"min_mm": need},
            )
        )
    return findings


def detect_robot_reach(ctx: ReviewContext) -> list[ReviewFinding]:
    if ctx.robot is None:
        return []
    findings: list[ReviewFinding] = []
    pockets_by_room: dict[str, list[str]] = {}
    for pocket in ctx.robot.pockets:
        pockets_by_room.setdefault(pocket.room_name, []).append(f"{pocket.area_m2:.1f} m²")
    for room in ctx.robot.rooms:
        if room.reached_pct >= ctx.thresholds.robot_reach_min_pct:
            continue
        zone = next((item for item in ctx.plan.rooms if item.id == room.room_id), None)
        pockets = pockets_by_room.get(room.room_name, [])
        findings.append(
            _finding(
                ctx,
                "ROBOT.REACH",
                f"「{room.room_name}」{100 - room.reached_pct:.0f}% 的地面扫地机到不了"
                + (f"（死角 {'、'.join(pockets)}）" if pockets else "")
                + "；检查门洞/过道是否被家具卡住",
                zone=zone,
                actual={"reached_pct": room.reached_pct, "pockets": pockets},
                expected={"min_reached_pct": ctx.thresholds.robot_reach_min_pct},
            )
        )
    return findings


def detect_robot_dock(ctx: ReviewContext) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    for dock in _floor_assets(ctx):
        if not _is_dock(dock):
            continue
        zone = ctx.plan.room_of_asset(dock)
        if zone is None:
            continue
        front = _front_face(ctx, dock, zone)
        clearance = int(_face_clearance(ctx, dock, front, span=(0.2, 0.8)))
        if clearance < 600:
            findings.append(
                _finding(
                    ctx,
                    "ROBOT.DOCK.SPACE",
                    f"扫地机基站前方只有 {clearance} mm，回充/开盖取尘盒需要 600–800 mm 无障碍",
                    zone=zone,
                    objects=(dock.id,),
                    actual={"front_mm": clearance},
                    expected={"min_mm": 600},
                    focus=_center(dock),
                )
            )
    return findings


DETECTORS: dict[str, Callable[[ReviewContext], list[ReviewFinding]]] = {
    "walkway_width": detect_walkway_width,
    "door_swing": detect_door_swing,
    "wall_overlap": detect_wall_overlap,
    "bed_clearance": detect_bed_clearance,
    "cabinet_clearance": detect_cabinet_clearance,
    "dining_pullout": detect_dining_pullout,
    "sofa_coffee_gap": detect_sofa_coffee_gap,
    "tv_distance": detect_tv_distance,
    "bed_toilet_wall": detect_bed_toilet_wall,
    "door_facing": detect_door_facing,
    "fridge_clearance": detect_fridge_clearance,
    "curtain_cabinet": detect_curtain_cabinet,
    "daylight_ratio": detect_daylight_ratio,
    "socket_covered": detect_socket_covered,
    "socket_near_water": detect_socket_near_water,
    "socket_coverage": detect_socket_coverage,
    "ac_capacity": detect_ac_capacity,
    "ac_direct_blow": detect_ac_direct_blow,
    "ac_blocked": detect_ac_blocked,
    "airflow_coverage": detect_airflow_coverage,
    "lighting_level": detect_lighting_level,
    "light_spacing": detect_light_spacing,
    "reading_lamp": detect_reading_lamp,
    "robot_under_furniture": detect_robot_under_furniture,
    "robot_passage": detect_robot_passage,
    "robot_reach": detect_robot_reach,
    "robot_dock": detect_robot_dock,
}

__all__ = ["DETECTORS", "ReviewContext"]
