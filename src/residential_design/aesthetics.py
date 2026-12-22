"""Deterministic aesthetic scoring and lifestyle layout review.

No LLM calls: every number here is reproducible from the preview geometry so
clients can compare design candidates on a stable scale, and the render-review
loop (api refine endpoint) can use the same functions as its critic.

Score components (0-1, weighted, reported as 0-100):
- balance     furniture centroid vs. room centroid
- openness    furniture footprint density inside the 18%-42% comfort band
- circulation smallest walkway between major floor furniture (>=900mm ideal)
- alignment   share of furniture sharing a dominant x/y band
"""

from __future__ import annotations

import math
from collections import Counter

from shapely.geometry import Polygon
from shapely.ops import unary_union

from .models import Finding, Outcome, ProjectPreview, RenderAsset, Severity, StrictModel

FURNITURE_CATEGORIES = {
    "sofa", "bed", "table", "dining_table", "chair", "cabinet",
    "tv_cabinet", "counter", "wc", "vanity", "rug",
}
# Decor and wall-mounted pieces do not carry a walkable footprint.
NON_FLOOR_CATEGORIES = {"table_lamp", "tv", "ac", "panel", "socket", "data_outlet"}
MAJOR_FOR_CIRCULATION = {"sofa", "bed", "table", "dining_table", "cabinet", "tv_cabinet", "counter", "wc", "vanity"}


class AestheticComponent(StrictModel):
    key: str
    label: str
    score: float
    weight: float
    detail: str = ""


class AestheticReport(StrictModel):
    score: float
    components: list[AestheticComponent]
    metrics: dict[str, float]


class QualityReport(StrictModel):
    project_id: str
    spec_version: int
    aesthetic: AestheticReport
    findings: list[Finding]


def _is_dining(asset: RenderAsset) -> bool:
    # The catalog marks dining tables with category "table"; the
    # dining_table_* prefix on catalog_id is the reliable discriminator.
    return asset.category == "table" and "dining" in asset.catalog_id


def _rotated_size(asset: RenderAsset) -> tuple[int, int]:
    if asset.rotation_deg % 180 == 90:
        return asset.depth_mm, asset.width_mm
    return asset.width_mm, asset.depth_mm


def _aabb(asset: RenderAsset) -> tuple[float, float, float, float]:
    size_x, size_y = _rotated_size(asset)
    return (
        asset.position.x_mm - size_x / 2,
        asset.position.y_mm - size_y / 2,
        asset.position.x_mm + size_x / 2,
        asset.position.y_mm + size_y / 2,
    )


def _axis_gap(first: tuple[float, float, float, float], second: tuple[float, float, float, float]) -> float:
    gap_x = max(second[0] - first[2], first[0] - second[2])
    gap_y = max(second[1] - first[3], first[1] - second[3])
    return max(gap_x, gap_y, 0.0)


def _floor_assets(preview: ProjectPreview) -> list[RenderAsset]:
    return [
        asset for asset in preview.render.assets
        if asset.category in FURNITURE_CATEGORIES and asset.category not in NON_FLOOR_CATEGORIES
    ]


def _room_polygon(preview: ProjectPreview) -> Polygon:
    polygons = [
        Polygon([(point.x_mm, point.y_mm) for point in room.boundary])
        for room in preview.render.rooms
    ]
    valid = [polygon for polygon in polygons if polygon.is_valid and polygon.area > 0]
    if valid:
        return unary_union(valid)  # type: ignore[return-value]
    return Polygon([
        (0, 0), (preview.width_mm, 0), (preview.width_mm, preview.height_mm), (0, preview.height_mm),
    ])


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _circulation_min_gap(assets: list[RenderAsset]) -> float:
    majors = [asset for asset in assets if asset.category in MAJOR_FOR_CIRCULATION]
    best = float("inf")
    for index, first in enumerate(majors):
        for second in majors[index + 1:]:
            # Within one furniture group the edge distance is knee room, not a
            # walkway: dining chairs belong next to their table, and the coffee
            # table belongs in front of the sofa.
            if _is_dining(second) and first.category == "chair":
                continue
            if _is_dining(first) and second.category == "chair":
                continue
            if first.category == "sofa" and second.category == "table" and "coffee" in second.catalog_id:
                continue
            # Furniture in different rooms never shares a walkway.
            if first.room_name and second.room_name and first.room_name != second.room_name:
                continue
            best = min(best, _axis_gap(_aabb(first), _aabb(second)))
    return 0.0 if best is math.inf else best


def aesthetic_report(preview: ProjectPreview) -> AestheticReport:
    furniture = _floor_assets(preview)
    room = _room_polygon(preview)
    min_x, min_y, max_x, max_y = room.bounds
    room_area = max(room.area, 1.0)
    diagonal = math.hypot(max_x - min_x, max_y - min_y) or 1.0

    if furniture:
        centroid_x = sum(asset.position.x_mm for asset in furniture) / len(furniture)
        centroid_y = sum(asset.position.y_mm for asset in furniture) / len(furniture)
        centroid_offset = math.hypot(centroid_x - room.centroid.x, centroid_y - room.centroid.y)
        density = sum(
            _rotated_size(asset)[0] * _rotated_size(asset)[1] for asset in furniture
        ) / room_area
    else:
        centroid_offset, density = 0.0, 0.0

    balance = _clamp01(1.0 - centroid_offset / (diagonal * 0.35))
    if density <= 0.0:
        openness = 0.4  # empty rooms are not "airy", they are unfinished
    elif density < 0.18:
        openness = _clamp01(0.4 + (density - 0.0) / 0.18 * 0.6)
    elif density <= 0.42:
        openness = 1.0
    else:
        openness = _clamp01(1.0 - (density - 0.42) / 0.30)

    min_gap = _circulation_min_gap(furniture)
    if min_gap >= 900:
        circulation = 1.0
    elif min_gap <= 350:
        circulation = 0.05
    else:
        circulation = _clamp01(0.05 + (min_gap - 350) / 550 * 0.95)

    if furniture:
        bins_x = Counter(asset.position.x_mm // 250 for asset in furniture)
        bins_y = Counter(asset.position.y_mm // 250 for asset in furniture)
        alignment_share = max(
            max(bins_x.values()) / len(furniture),
            max(bins_y.values()) / len(furniture),
        )
    else:
        alignment_share = 0.0
    alignment = 1.0 if alignment_share >= 0.55 else _clamp01((alignment_share - 0.25) / 0.30)

    components = [
        AestheticComponent(key="balance", label="构图均衡", score=round(balance, 3), weight=0.25,
                           detail=f"家具质心偏离房间中心 {centroid_offset:.0f} mm"),
        AestheticComponent(key="openness", label="空间疏密", score=round(openness, 3), weight=0.25,
                           detail=f"家具占地率 {density:.2f}（舒适区 0.18–0.42）"),
        AestheticComponent(key="circulation", label="动线通道", score=round(circulation, 3), weight=0.30,
                           detail=f"最小通道 {min_gap:.0f} mm（建议 ≥900）"),
        AestheticComponent(key="alignment", label="轴线对齐", score=round(alignment, 3), weight=0.20,
                           detail=f"对齐家具占比 {alignment_share:.0%}"),
    ]
    score = sum(component.score * component.weight for component in components) * 100
    return AestheticReport(
        score=round(score, 1),
        components=components,
        metrics={
            "density": round(density, 3),
            "min_walkway_mm": round(min_gap),
            "centroid_offset_mm": round(centroid_offset),
            "alignment_share": round(alignment_share, 3),
            "furniture_count": len(furniture),
        },
    )


def _facing_vector(rotation_deg: int) -> tuple[float, float]:
    """Asset fronts point toward -y at rotation 0 (sofa rot=180 faces a +y media wall)."""
    return [(0.0, -1.0), (-1.0, 0.0), (0.0, 1.0), (1.0, 0.0)][(rotation_deg // 90) % 4]


def lifestyle_findings(preview: ProjectPreview) -> list[Finding]:
    findings: list[Finding] = []
    assets = preview.render.assets
    by_category: dict[str, list[RenderAsset]] = {}
    for asset in assets:
        by_category.setdefault(asset.category, []).append(asset)

    sofas = by_category.get("sofa", [])
    televisions = by_category.get("tv", [])
    if sofas and televisions:
        sofa, tv = sofas[0], televisions[0]
        dx = tv.position.x_mm - sofa.position.x_mm
        dy = tv.position.y_mm - sofa.position.y_mm
        distance = math.hypot(dx, dy)
        facing_x, facing_y = _facing_vector(sofa.rotation_deg)
        facing = distance > 0 and (facing_x * dx + facing_y * dy) / distance > 0.5
        if not (2_200 <= distance <= 4_500) or not facing:
            findings.append(Finding(
                rule_id="LAYOUT.SOFA.VIEWING_DISTANCE",
                outcome=Outcome.PASS,
                severity=Severity.WARNING,
                message=(
                    f"沙发到电视 {distance:.0f} mm，朝向{'正确' if facing else '不正确'}；"
                    "舒适视距 2.2–4.5 m 且沙发应面向电视墙。"
                ),
                object_ids=[sofa.id, tv.id],
                actual={"distance_mm": round(distance), "facing": facing},
                expected={"min_mm": 2200, "max_mm": 4500, "facing": True},
            ))

    coffee = next((asset for asset in by_category.get("table", []) if "coffee" in asset.catalog_id), None)
    tv_cabinet = next((asset for asset in by_category.get("tv_cabinet", []) or []), None)
    if coffee is not None and tv_cabinet is not None:
        gap = _axis_gap(_aabb(coffee), _aabb(tv_cabinet))
        if gap < 900:
            findings.append(Finding(
                rule_id="LAYOUT.CIRCULATION.WALKWAY",
                outcome=Outcome.PASS,
                severity=Severity.WARNING,
                message=f"茶几与电视柜之间通道 {gap:.0f} mm，小于 900 mm 生活通行宽度。",
                object_ids=[coffee.id, tv_cabinet.id],
                actual={"gap_mm": round(gap)},
                expected={"min_mm": 900},
            ))

    for bed in by_category.get("bed", []):
        room = next(
            (item for item in preview.render.rooms if item.name == bed.room_name),
            None,
        )
        if room is None:
            continue
        near_gap, far_gap, width_axis = _bed_side_gaps(bed, room)
        if min(near_gap, far_gap) < 600:
            axis_label = "左右" if width_axis == "x" else "上下"
            findings.append(Finding(
                rule_id="LAYOUT.BED.SIDE_CLEARANCE",
                outcome=Outcome.PASS,
                severity=Severity.SUGGESTION,
                message=(
                    f"{bed.room_name or '卧室'}床{axis_label}两侧净距 "
                    f"{min(near_gap, far_gap):.0f} mm，建议至少一侧保留 600 mm 通行宽度。"
                ),
                object_ids=[bed.id],
                actual={"near_mm": round(near_gap), "far_mm": round(far_gap)},
                expected={"one_side_min_mm": 600},
            ))

    dining = [asset for asset in assets if _is_dining(asset)]
    kitchen_rooms = [room for room in preview.render.rooms if room.type == "kitchen"]
    if dining and kitchen_rooms:
        kitchen = kitchen_rooms[0]
        kitchen_center_x = sum(point.x_mm for point in kitchen.boundary) / len(kitchen.boundary)
        kitchen_center_y = sum(point.y_mm for point in kitchen.boundary) / len(kitchen.boundary)
        distance = math.hypot(
            dining[0].position.x_mm - kitchen_center_x,
            dining[0].position.y_mm - kitchen_center_y,
        )
        if distance > 4_500:
            findings.append(Finding(
                rule_id="LAYOUT.DINING.KITCHEN_DISTANCE",
                outcome=Outcome.PASS,
                severity=Severity.SUGGESTION,
                message=f"餐桌距厨房中心 {distance:.0f} mm，餐厨动线偏长，上菜/收拾不便。",
                object_ids=[dining[0].id],
                actual={"distance_mm": round(distance)},
                expected={"max_mm": 4500},
            ))
    return findings


def _bed_side_gaps(bed: RenderAsset, room) -> tuple[float, float, str]:
    """Bedside walkway lives along the bed's WIDTH axis, which rotates with it.

    rot 0/180 → headboard on a y wall, sides face ±x; rot 90/270 → sides face ±y.
    Returns (min-side gap, other-side gap, axis) measured from the room bounds.
    """
    box = _aabb(bed)
    xs = [point.x_mm for point in room.boundary]
    ys = [point.y_mm for point in room.boundary]
    if bed.rotation_deg % 180 == 0:
        return box[0] - min(xs), max(xs) - box[2], "x"
    return box[1] - min(ys), max(ys) - box[3], "y"


class PlannedFix(StrictModel):
    asset_id: str
    x_mm: int
    y_mm: int
    reason: str


def plan_refine_fixes(preview: ProjectPreview) -> list[PlannedFix]:
    """Turn lifestyle findings into collision-aware placement fixes.

    Each fix moves exactly one asset; the caller collision-checks against the
    rest of the scene before persisting, so a fix that does not fit is simply
    skipped instead of creating an overlap the user has to clean up.
    """
    from .preview import find_asset_conflict

    assets = preview.render.assets
    fixes: list[PlannedFix] = []
    sofas = [asset for asset in assets if asset.category == "sofa"]
    televisions = [asset for asset in assets if asset.category == "tv"]
    if sofas and televisions:
        sofa, tv = sofas[0], televisions[0]
        dx = tv.position.x_mm - sofa.position.x_mm
        dy = tv.position.y_mm - sofa.position.y_mm
        distance = math.hypot(dx, dy)
        facing_x, facing_y = _facing_vector(sofa.rotation_deg)
        facing = distance > 0 and (facing_x * dx + facing_y * dy) / distance > 0.5
        if not (2_200 <= distance <= 4_500) or not facing:
            others = [asset for asset in assets if asset.id != sofa.id]
            for target_mm in (2_600, 2_400, 2_900, 3_200, 2_200, 3_600):
                if distance <= 0:
                    break
                unit_x, unit_y = dx / distance, dy / distance
                candidate = sofa.model_copy(update={
                    "position": sofa.position.model_copy(update={
                        "x_mm": round(tv.position.x_mm - unit_x * target_mm),
                        "y_mm": round(tv.position.y_mm - unit_y * target_mm),
                    })
                })
                if find_asset_conflict(others, candidate) is None:
                    fixes.append(PlannedFix(
                        asset_id=sofa.id,
                        x_mm=candidate.position.x_mm,
                        y_mm=candidate.position.y_mm,
                        reason=f"调整沙发视距至 {target_mm} mm 并面向电视墙",
                    ))
                    break

    coffee = next((asset for asset in assets if asset.category == "table" and "coffee" in asset.catalog_id), None)
    tv_cabinet = next((asset for asset in assets if asset.category == "tv_cabinet"), None)
    if coffee is not None and tv_cabinet is not None:
        gap = _axis_gap(_aabb(coffee), _aabb(tv_cabinet))
        if 0 < gap < 900:
            shift = int(900 - gap) + 60
            toward_sofa = 1 if sofas and sofas[0].position.y_mm > coffee.position.y_mm else -1
            candidate = coffee.model_copy(update={
                "position": coffee.position.model_copy(update={"y_mm": coffee.position.y_mm + shift * toward_sofa})
            })
            others = [asset for asset in assets if asset.id != coffee.id]
            if find_asset_conflict(others, candidate) is None:
                fixes.append(PlannedFix(
                    asset_id=coffee.id,
                    x_mm=candidate.position.x_mm,
                    y_mm=candidate.position.y_mm,
                    reason=f"茶几后退 {shift} mm，通道恢复到 900 mm 以上",
                ))

    for bed in [asset for asset in assets if asset.category == "bed"]:
        room = next((item for item in preview.render.rooms if item.name == bed.room_name), None)
        if room is None:
            continue
        near_gap, far_gap, width_axis = _bed_side_gaps(bed, room)
        if near_gap < 600 and far_gap < 600:
            # Both sides tight: shift along the width axis toward the roomier side.
            nudge = int(600 - max(near_gap, far_gap)) + 60
            direction = 1 if far_gap >= near_gap else -1
            delta_x = nudge * direction if width_axis == "x" else 0
            delta_y = nudge * direction if width_axis == "y" else 0
            candidate = bed.model_copy(update={
                "position": bed.position.model_copy(update={
                    "x_mm": bed.position.x_mm + delta_x,
                    "y_mm": bed.position.y_mm + delta_y,
                })
            })
            others = [asset for asset in assets if asset.id != bed.id]
            if find_asset_conflict(others, candidate) is None:
                fixes.append(PlannedFix(
                    asset_id=bed.id,
                    x_mm=candidate.position.x_mm,
                    y_mm=candidate.position.y_mm,
                    reason="平移床位，保证至少一侧 600 mm 通行宽度",
                ))
    return fixes
