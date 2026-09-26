from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable

from .models import (
    CadIngestion,
    CadSceneIR,
    ConstructionPreview,
    MepPoint,
    MepPreview,
    MepRoute,
    Point2D,
    Point3D,
    PreviewLine,
    PreviewOpening,
    PreviewRoom,
    ProjectPreview,
    ProjectSpec,
    RenderAsset,
    RenderCameraView,
    RenderCeilingZone,
    RenderFloorSlab,
    RenderFloorZone,
    RenderLightFixture,
    RenderPreview,
    RenderStaircase,
)
from .catalog import asset_by_id, load_asset_catalog
from .knowledge import knowledge_value


def _point(x: int, y: int) -> Point2D:
    return Point2D(x_mm=x, y_mm=y)


WALL_MOUNTED_CATEGORIES = {"tv"}


def is_floor_asset(asset: RenderAsset) -> bool:
    """Items hung high on a wall (TV, wall-split AC, plates) never take floor space."""
    if asset.category in WALL_MOUNTED_CATEGORIES:
        return False
    return not (asset.category == "ac" and asset.height_mm <= 500)


def asset_footprint(
    asset: RenderAsset, *, extra_mm: int = 0
) -> tuple[float, float, float, float]:
    """Axis-aligned footprint of a rotated asset, in mm, with optional slack."""
    angle = math.radians(asset.rotation_deg % 360)
    cos_a, sin_a = abs(math.cos(angle)), abs(math.sin(angle))
    half_w = (asset.width_mm * cos_a + asset.depth_mm * sin_a) / 2
    half_d = (asset.width_mm * sin_a + asset.depth_mm * cos_a) / 2
    # A dining set needs room for the pulled-out chairs around the table.
    dining_slack = 380 if "dining" in str(asset.catalog_id) else 0
    pad = extra_mm + dining_slack
    return (
        asset.position.x_mm - half_w - pad,
        asset.position.y_mm - half_d - pad,
        asset.position.x_mm + half_w + pad,
        asset.position.y_mm + half_d + pad,
    )


def _footprints_overlap(
    first: tuple[float, float, float, float],
    second: tuple[float, float, float, float],
) -> bool:
    return not (
        first[2] <= second[0]
        or second[2] <= first[0]
        or first[3] <= second[1]
        or second[3] <= first[1]
    )


def find_asset_conflict(
    assets: list[RenderAsset],
    candidate: RenderAsset,
    *,
    clearance_mm: int = 40,
) -> RenderAsset | None:
    """Return the first floor asset overlapping the candidate footprint."""
    if not is_floor_asset(candidate):
        return None
    candidate_box = asset_footprint(candidate, extra_mm=clearance_mm)
    for other in assets:
        if other.id == candidate.id or not is_floor_asset(other):
            continue
        if _footprints_overlap(asset_footprint(other), candidate_box):
            return other
    return None


def first_free_placement(
    assets: list[RenderAsset],
    *,
    width_mm: int,
    depth_mm: int,
    room_bounds: tuple[int, int, int, int],
    rotation_deg: int = 0,
    margin_mm: int = 250,
    slack_mm: int = 0,
) -> Point2D | None:
    """Spiral the room for a spot where a new asset does not collide, or None."""
    min_x, min_y, max_x, max_y = room_bounds
    cx0 = (min_x + max_x) // 2
    cy0 = (min_y + max_y) // 2
    angle = math.radians(rotation_deg % 360)
    cos_a, sin_a = abs(math.cos(angle)), abs(math.sin(angle))
    eff_w = width_mm + 2 * slack_mm
    eff_d = depth_mm + 2 * slack_mm
    half_w = (eff_w * cos_a + eff_d * sin_a) / 2
    half_d = (eff_w * sin_a + eff_d * cos_a) / 2
    steps = (0, 600, 1200, 1800, 2400)
    offsets = [(dx, dy) for dx in steps for dy in steps]
    offsets.sort(key=lambda item: item[0] * item[0] + item[1] * item[1])
    for dx, dy in offsets:
        for sx in ((1, -1) if dx else (1,)):
            for sy in ((1, -1) if dy else (1,)):
                x, y = cx0 + dx * sx, cy0 + dy * sy
                if not (
                    min_x + margin_mm + half_w <= x <= max_x - margin_mm - half_w
                    and min_y + margin_mm + half_d <= y <= max_y - margin_mm - half_d
                ):
                    continue
                probe = RenderAsset(
                    id="__probe__",
                    catalog_id="__probe__",
                    label="__probe__",
                    category="sofa",
                    position=_point(x, y),
                    width_mm=int(eff_w),
                    depth_mm=int(eff_d),
                    height_mm=750,
                    rotation_deg=rotation_deg,
                    material_id="probe",
                )
                if find_asset_conflict(assets, probe) is None:
                    return _point(x, y)
    return None


NONPRINTING_CAD_BLOCKS = {
    # Confirmed source block: dense floor-finish hatch made from 15k+ line segments.
    ("P-FLOOR", "64365243fdsfdsfd"),
}


def _is_nonprinting_cad_entity(entity) -> bool:
    return (entity.source_layer, entity.source_block) in NONPRINTING_CAD_BLOCKS


def _coerce_int(value: object, default: int) -> int:
    """Model-controlled parameters may hold strings or None; degrade, never crash."""
    if isinstance(value, bool) or value is None:
        return default
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def _entity_center(entity) -> Point2D:
    return _point(
        round(sum(point.x_mm for point in entity.points) / len(entity.points)),
        round(sum(point.y_mm for point in entity.points) / len(entity.points)),
    )


def _cluster_points(
    points: list[Point2D], radius_mm: int
) -> list[tuple[Point2D, int]]:
    """Single-linkage clustering via union-find over a spatial hash grid.

    Cell size equals the radius, so any pair within radius_mm necessarily sits
    in adjacent cells; only 3x3 neighbourhood pairs need a distance check,
    which keeps dense CAD drawings linear instead of quadratic.
    """
    if not points:
        return []
    cell = max(1, radius_mm)
    grid: dict[tuple[int, int], list[int]] = {}
    for index, point in enumerate(points):
        grid.setdefault((point.x_mm // cell, point.y_mm // cell), []).append(index)

    parents = list(range(len(points)))

    def find(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def union(first: int, second: int) -> None:
        first_root, second_root = find(first), find(second)
        if first_root != second_root:
            parents[second_root] = first_root

    for (cell_x, cell_y), bucket in grid.items():
        for offset_x in (-1, 0, 1):
            for offset_y in (-1, 0, 1):
                neighbours = grid.get((cell_x + offset_x, cell_y + offset_y))
                if neighbours is None:
                    continue
                for first in bucket:
                    first_point = points[first]
                    for second in neighbours:
                        if first == second:
                            continue
                        second_point = points[second]
                        if (
                            math.hypot(
                                first_point.x_mm - second_point.x_mm,
                                first_point.y_mm - second_point.y_mm,
                            )
                            <= radius_mm
                        ):
                            union(first, second)

    grouped: dict[int, list[Point2D]] = {}
    for index, point in enumerate(points):
        grouped.setdefault(find(index), []).append(point)
    clusters = [
        (
            _point(
                round(sum(point.x_mm for point in members) / len(members)),
                round(sum(point.y_mm for point in members) / len(members)),
            ),
            len(members),
        )
        for members in grouped.values()
    ]
    return sorted(clusters, key=lambda item: (-item[1], item[0].y_mm, item[0].x_mm))


def _distance(first: Point2D, second: Point2D) -> float:
    return math.hypot(first.x_mm - second.x_mm, first.y_mm - second.y_mm)


def _snap_opening_to_wall(
    position: Point2D,
    walls: list[PreviewLine],
    *,
    max_distance_mm: int = 900,
) -> tuple[Point2D, int] | None:
    nearest: tuple[float, Point2D, int] | None = None
    for wall in walls:
        dx = wall.end.x_mm - wall.start.x_mm
        dy = wall.end.y_mm - wall.start.y_mm
        length_squared = dx * dx + dy * dy
        if length_squared <= 0:
            continue
        fraction = max(
            0.0,
            min(
                1.0,
                (
                    (position.x_mm - wall.start.x_mm) * dx
                    + (position.y_mm - wall.start.y_mm) * dy
                )
                / length_squared,
            ),
        )
        projected = _point(
            round(wall.start.x_mm + fraction * dx),
            round(wall.start.y_mm + fraction * dy),
        )
        distance = _distance(position, projected)
        rotation_deg = round(-math.degrees(math.atan2(dy, dx)))
        candidate = (distance, projected, rotation_deg)
        if nearest is None or candidate[0] < nearest[0]:
            nearest = candidate
    if nearest is None or nearest[0] > max_distance_mm:
        return None
    return nearest[1], nearest[2]


def _snap_opening_to_wall_with_host(
    position: Point2D,
    walls: list[PreviewLine],
    *,
    max_distance_mm: int = 900,
) -> tuple[Point2D, int, str] | None:
    snapped = _snap_opening_to_wall(position, walls, max_distance_mm=max_distance_mm)
    if snapped is None:
        return None
    point, rotation = snapped
    host = min(walls, key=lambda wall: _point_to_segment_distance(point, wall))
    return point, rotation, host.id


def _entity_bounds(entity) -> tuple[int, int, int, int]:
    xs = [point.x_mm for point in entity.points]
    ys = [point.y_mm for point in entity.points]
    return min(xs), min(ys), max(xs), max(ys)


def _bounds_gap(
    first: tuple[int, int, int, int], second: tuple[int, int, int, int]
) -> float:
    dx = max(0, first[0] - second[2], second[0] - first[2])
    dy = max(0, first[1] - second[3], second[1] - first[3])
    return math.hypot(dx, dy)


def _cluster_opening_entities(entities: list, *, gap_mm: int) -> list[list]:
    """Merge the frame, leaf and swing geometry that belongs to one CAD system."""
    if not entities:
        return []
    parents = list(range(len(entities)))
    bounds = [_entity_bounds(entity) for entity in entities]

    def find(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def union(first: int, second: int) -> None:
        first_root, second_root = find(first), find(second)
        if first_root != second_root:
            parents[second_root] = first_root

    order = sorted(range(len(entities)), key=lambda idx: bounds[idx][0])
    for position, index in enumerate(order):
        first = bounds[index]
        for other_position in range(position):
            other_index = order[other_position]
            other = bounds[other_index]
            if other[0] > first[2] + gap_mm:
                # order is sorted by min_x, so every later candidate is farther
                break
            if _bounds_gap(first, other) <= gap_mm:
                union(index, other_index)

    grouped: dict[int, list] = {}
    for index, entity in enumerate(entities):
        grouped.setdefault(find(index), []).append(entity)
    return sorted(
        grouped.values(),
        key=lambda group: (
            min(_entity_bounds(entity)[1] for entity in group),
            min(_entity_bounds(entity)[0] for entity in group),
        ),
    )


def _axis_angle_difference(first: float, second: float) -> float:
    difference = abs((first - second) % 180)
    return min(difference, 180 - difference)


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def _opening_axis_from_entities(
    entities: list, *, maximum_width_mm: int
) -> tuple[Point2D, int, int] | None:
    """Recover the source opening axis without moving it onto a nearby wall."""
    all_points = [point for entity in entities for point in entity.points]
    if all_points:
        min_x = min(point.x_mm for point in all_points)
        max_x = max(point.x_mm for point in all_points)
        min_y = min(point.y_mm for point in all_points)
        max_y = max(point.y_mm for point in all_points)
        span_x, span_y = max_x - min_x, max_y - min_y
        long_span, short_span = max(span_x, span_y), min(span_x, span_y)
        if len(entities) >= 4 and short_span <= 300 and 300 <= long_span <= maximum_width_mm:
            return (
                _point(round((min_x + max_x) / 2), round((min_y + max_y) / 2)),
                long_span,
                0 if span_x >= span_y else -90,
            )
    segments: list[tuple[float, float, float, float]] = []
    for entity in entities:
        for start, end in zip(entity.points, entity.points[1:], strict=False):
            dx, dy = end.x_mm - start.x_mm, end.y_mm - start.y_mm
            length = math.hypot(dx, dy)
            if not 300 <= length <= maximum_width_mm:
                continue
            segments.append(
                (
                    length,
                    math.degrees(math.atan2(dy, dx)) % 180,
                    (start.x_mm + end.x_mm) / 2,
                    (start.y_mm + end.y_mm) / 2,
                )
            )
    if not segments:
        return None
    dominant = max(
        segments,
        key=lambda item: (
            sum(
                1
                for candidate in segments
                if _axis_angle_difference(item[1], candidate[1]) <= 8
            ),
            sum(
                candidate[0]
                for candidate in segments
                if _axis_angle_difference(item[1], candidate[1]) <= 8
            ),
        ),
    )
    aligned = [
        item
        for item in segments
        if _axis_angle_difference(dominant[1], item[1]) <= 8
    ]
    position = _point(
        round(_median([item[2] for item in aligned])),
        round(_median([item[3] for item in aligned])),
    )
    width = round(_median([item[0] for item in aligned]))
    rotation = round(-dominant[1])
    return position, width, rotation


def _circle_center(points: list[Point2D]) -> tuple[float, float] | None:
    if len(points) < 3:
        return None
    first, middle, last = points[0], points[len(points) // 2], points[-1]
    denominator = 2 * (
        first.x_mm * (middle.y_mm - last.y_mm)
        + middle.x_mm * (last.y_mm - first.y_mm)
        + last.x_mm * (first.y_mm - middle.y_mm)
    )
    if abs(denominator) < 1:
        return None
    first_norm = first.x_mm**2 + first.y_mm**2
    middle_norm = middle.x_mm**2 + middle.y_mm**2
    last_norm = last.x_mm**2 + last.y_mm**2
    center_x = (
        first_norm * (middle.y_mm - last.y_mm)
        + middle_norm * (last.y_mm - first.y_mm)
        + last_norm * (first.y_mm - middle.y_mm)
    ) / denominator
    center_y = (
        first_norm * (last.x_mm - middle.x_mm)
        + middle_norm * (first.x_mm - last.x_mm)
        + last_norm * (middle.x_mm - first.x_mm)
    ) / denominator
    return center_x, center_y


def _curve_axis_candidates(
    entities: list, *, maximum_width_mm: int
) -> list[tuple[Point2D, int, int]]:
    curves: list[tuple[object, float, float, float]] = []
    candidates: list[tuple[Point2D, int, int]] = []
    for entity in entities:
        if len(entity.points) < 8:
            continue
        center = _circle_center(entity.points)
        if center is None:
            continue
        center_x, center_y = center
        radius = _median(
            [
                math.hypot(point.x_mm - center_x, point.y_mm - center_y)
                for point in entity.points
            ]
        )
        if not 300 <= radius <= maximum_width_mm:
            continue
        curves.append((entity, center_x, center_y, radius))
        for endpoint in (entity.points[0], entity.points[-1]):
            angle = math.degrees(
                math.atan2(endpoint.y_mm - center_y, endpoint.x_mm - center_x)
            )
            candidates.append(
                (
                    _point(
                        round((center_x + endpoint.x_mm) / 2),
                        round((center_y + endpoint.y_mm) / 2),
                    ),
                    round(radius),
                    round(-angle),
                )
            )
    for index, (_, first_x, first_y, _) in enumerate(curves):
        first_entity = curves[index][0]
        for second_entity, second_x, second_y, _ in curves[index + 1 :]:
            width = math.hypot(second_x - first_x, second_y - first_y)
            if not 300 <= width <= maximum_width_mm:
                continue
            candidates.append(
                (
                    _point(round((first_x + second_x) / 2), round((first_y + second_y) / 2)),
                    round(width),
                    round(-math.degrees(math.atan2(second_y - first_y, second_x - first_x))),
                )
            )
            for first_endpoint in (first_entity.points[0], first_entity.points[-1]):
                for second_endpoint in (second_entity.points[0], second_entity.points[-1]):
                    endpoint_width = _distance(first_endpoint, second_endpoint)
                    if not 300 <= endpoint_width <= maximum_width_mm:
                        continue
                    candidates.append(
                        (
                            _point(
                                round((first_endpoint.x_mm + second_endpoint.x_mm) / 2),
                                round((first_endpoint.y_mm + second_endpoint.y_mm) / 2),
                            ),
                            round(endpoint_width),
                            round(
                                -math.degrees(
                                    math.atan2(
                                        second_endpoint.y_mm - first_endpoint.y_mm,
                                        second_endpoint.x_mm - first_endpoint.x_mm,
                                    )
                                )
                            ),
                        )
                    )
    return candidates


def _transverse_window_axis(
    entities: list,
    walls: list[PreviewLine],
    *,
    maximum_width_mm: int,
) -> tuple[Point2D, int, int] | None:
    segments = [
        (start, end)
        for entity in entities
        for start, end in zip(entity.points, entity.points[1:], strict=False)
        if start != end
    ]
    if not segments:
        return None
    marker_start, marker_end = max(
        segments, key=lambda item: _distance(item[0], item[1])
    )
    marker_length = _distance(marker_start, marker_end)
    if marker_length > 300:
        return None
    position = _point(
        round((marker_start.x_mm + marker_end.x_mm) / 2),
        round((marker_start.y_mm + marker_end.y_mm) / 2),
    )
    marker_angle = math.degrees(
        math.atan2(
            marker_end.y_mm - marker_start.y_mm,
            marker_end.x_mm - marker_start.x_mm,
        )
    )
    axis_angle = (marker_angle + 90) % 180
    radians = math.radians(axis_angle)
    ux, uy = math.cos(radians), math.sin(radians)
    intervals: list[tuple[float, float]] = []
    for wall in walls:
        dx, dy = wall.end.x_mm - wall.start.x_mm, wall.end.y_mm - wall.start.y_mm
        if math.hypot(dx, dy) < 150:
            continue
        wall_angle = math.degrees(math.atan2(dy, dx)) % 180
        if _axis_angle_difference(axis_angle, wall_angle) > 10:
            continue
        perpendicular = min(
            abs(
                (point.x_mm - position.x_mm) * -uy
                + (point.y_mm - position.y_mm) * ux
            )
            for point in (wall.start, wall.end)
        )
        if perpendicular > 350:
            continue
        offsets = sorted(
            (
                (point.x_mm - position.x_mm) * ux
                + (point.y_mm - position.y_mm) * uy
            )
            for point in (wall.start, wall.end)
        )
        if offsets[1] < -maximum_width_mm or offsets[0] > maximum_width_mm:
            continue
        intervals.append((offsets[0], offsets[1]))
    left = max((end for start, end in intervals if end <= 0), default=None)
    right = min((start for start, end in intervals if start >= 0), default=None)
    if left is None or right is None:
        return None
    width = round(right - left)
    if not 300 <= width <= maximum_width_mm:
        return None
    opening_center_offset = (left + right) / 2
    opening_position = _point(
        round(position.x_mm + opening_center_offset * ux),
        round(position.y_mm + opening_center_offset * uy),
    )
    return opening_position, width, round(-axis_angle)


def _recover_opening_axis(
    entities: list,
    walls: list[PreviewLine],
    *,
    kind: str,
    maximum_width_mm: int,
) -> tuple[tuple[Point2D, int, int] | None, str | None, list[str]]:
    primary = _opening_axis_from_entities(
        entities, maximum_width_mm=maximum_width_mm
    )
    candidates = [primary] if primary is not None else []
    if kind == "door":
        candidates.extend(
            _curve_axis_candidates(entities, maximum_width_mm=maximum_width_mm)
        )
    else:
        marker = _transverse_window_axis(
            entities, walls, maximum_width_mm=maximum_width_mm
        )
        if marker is not None:
            candidates.append(marker)
    unique: dict[tuple[int, int, int, int], tuple[Point2D, int, int]] = {}
    for candidate in candidates:
        position, width, rotation = candidate
        unique[(position.x_mm, position.y_mm, width, rotation % 180)] = candidate
    assessed: list[
        tuple[tuple[int, int, float], tuple[Point2D, int, int], str | None, list[str]]
    ] = []
    primary_angle = (-primary[2]) % 180 if primary is not None else None
    for candidate in unique.values():
        position, width, rotation = candidate
        host_wall_id, issues = _opening_host_topology(
            position, width, rotation, walls
        )
        hard_count = sum(
            "未找到" in issue or "两侧未识别" in issue for issue in issues
        )
        angle_penalty = (
            _axis_angle_difference(primary_angle, (-rotation) % 180)
            if primary_angle is not None
            else 0
        )
        assessed.append(
            (
                (1 if host_wall_id is None else 0, hard_count, angle_penalty),
                candidate,
                host_wall_id,
                issues,
            )
        )
    if not assessed:
        return None, None, ["源图碎线无法确定唯一洞口轴线和朝向。"]
    assessed.sort(key=lambda item: item[0])
    best = assessed[0]
    equally_supported = [
        item
        for item in assessed[1:]
        if item[0][:2] == best[0][:2]
        and _axis_angle_difference(
            (-item[1][2]) % 180, (-best[1][2]) % 180
        ) > 20
    ]
    if primary is None and equally_supported:
        return None, None, ["源图开启弧在转角处存在多个同等宿主墙方向，无法唯一确定洞口轴线。"]
    return best[1], best[2], best[3]


def _opening_host_topology(
    position: Point2D,
    width_mm: int,
    rotation_deg: int,
    walls: list[PreviewLine],
) -> tuple[str | None, list[str]]:
    """Find collinear wall evidence on both sides of the CAD opening axis."""
    axis_angle = (-rotation_deg) % 180
    axis_radians = math.radians(axis_angle)
    ux, uy = math.cos(axis_radians), math.sin(axis_radians)
    half_width = width_mm / 2
    candidates: list[tuple[PreviewLine, float, float, float]] = []
    for wall in walls:
        dx = wall.end.x_mm - wall.start.x_mm
        dy = wall.end.y_mm - wall.start.y_mm
        length = math.hypot(dx, dy)
        if length < 150:
            continue
        wall_angle = math.degrees(math.atan2(dy, dx)) % 180
        if _axis_angle_difference(axis_angle, wall_angle) > 10:
            continue
        start_offset = (
            (wall.start.x_mm - position.x_mm) * ux
            + (wall.start.y_mm - position.y_mm) * uy
        )
        end_offset = (
            (wall.end.x_mm - position.x_mm) * ux
            + (wall.end.y_mm - position.y_mm) * uy
        )
        interval_start, interval_end = sorted((start_offset, end_offset))
        perpendicular = min(
            abs(
                (point.x_mm - position.x_mm) * -uy
                + (point.y_mm - position.y_mm) * ux
            )
            for point in (wall.start, wall.end)
        )
        if perpendicular > 260:
            continue
        if interval_end < -half_width - 1_500 or interval_start > half_width + 1_500:
            continue
        candidates.append((wall, interval_start, interval_end, perpendicular))
    if not candidates:
        return None, ["未找到与源洞口轴线共线的宿主墙段。"]

    tolerance = 260
    left = [
        item
        for item in candidates
        if item[1] - tolerance <= -half_width <= item[2] + tolerance
    ]
    right = [
        item
        for item in candidates
        if item[1] - tolerance <= half_width <= item[2] + tolerance
    ]
    issues: list[str] = []
    if not left or not right:
        issues.append("源洞口两侧未识别到连续、共线的宿主墙拓扑。")
    effective_start = min(item[1] for item in candidates)
    effective_end = max(item[2] for item in candidates)
    left_margin = -half_width - effective_start
    right_margin = effective_end - half_width
    if left_margin < 100 or right_margin < 100:
        issues.append(
            f"洞口到宿主墙端余量不足 100 mm（左 {round(left_margin)} mm，右 {round(right_margin)} mm）。"
        )
    representative = min(
        candidates,
        key=lambda item: (
            0 if item in left or item in right else 1,
            item[3],
            min(abs(item[1] + half_width), abs(item[2] - half_width)),
        ),
    )[0]
    return representative.id, issues


def _validate_opening_conflicts(openings: list[PreviewOpening]) -> None:
    for index, opening in enumerate(openings):
        if not opening.host_wall_id:
            continue
        for other in openings[index + 1 :]:
            if opening.host_wall_id != other.host_wall_id:
                continue
            if _distance(opening.position, other.position) >= (
                opening.width_mm + other.width_mm
            ) / 2 + 100:
                continue
            issue = f"与相邻洞口 {other.id if opening.id != other.id else opening.id} 的净距不足 100 mm。"
            reverse_issue = f"与相邻洞口 {opening.id} 的净距不足 100 mm。"
            opening.validation_issues.append(issue)
            other.validation_issues.append(reverse_issue)
            opening.validation_status = "fail"
            other.validation_status = "fail"
            opening.eligible_for_blender = False
            other.eligible_for_blender = False


def _render_ceiling_zones(
    assets: list[RenderAsset], wall_height_mm: int
) -> list[RenderCeilingZone]:
    zones: list[RenderCeilingZone] = []
    category_sizes = {
        "sofa": (5200, 4200),
        "bed": (4200, 4200),
        "table": (4400, 3400),
        "cabinet": (3600, 2800),
        "chair": (3000, 2600),
    }
    preferred = sorted(
        (asset for asset in assets if asset.category not in {"table_lamp", "chair"}),
        key=lambda asset: (
            asset.provenance != "user_selected",
            {"sofa": 0, "table": 1, "bed": 2, "cabinet": 3}.get(asset.category, 9),
            asset.id,
        ),
    )
    for asset in preferred:
        if len(zones) >= 6:
            break
        if any(_distance(asset.position, zone.center) < 2600 for zone in zones):
            continue
        width, depth = category_sizes.get(asset.category, (3600, 3000))
        zones.append(
            RenderCeilingZone(
                id=f"ceiling_{asset.id}",
                label=f"{asset.label}上方吊顶",
                center=asset.position,
                width_mm=width,
                depth_mm=depth,
                elevation_mm=wall_height_mm,
                drop_mm=120,
                rotation_deg=asset.rotation_deg,
            )
        )
    return zones


def _render_floor_zones(
    assets: list[RenderAsset], width_mm: int, depth_mm: int
) -> list[RenderFloorZone]:
    """Create case-reference finish zones without changing CAD coordinates."""
    selected = [asset for asset in assets if asset.provenance == "user_selected"]
    zones: list[RenderFloorZone] = []
    sofas = [asset for asset in selected if asset.category == "sofa"]
    if sofas:
        min_x = min(asset.position.x_mm - asset.width_mm // 2 for asset in sofas)
        max_x = max(asset.position.x_mm + asset.width_mm // 2 for asset in sofas)
        min_y = min(asset.position.y_mm - asset.depth_mm // 2 for asset in sofas)
        max_y = max(asset.position.y_mm + asset.depth_mm // 2 for asset in sofas)
        zone_width = min(7_200, max_x - min_x + 2_400)
        zone_depth = min(6_000, max_y - min_y + 2_400)
        zones.append(
            RenderFloorZone(
                id="floor_zone_case_living",
                label="案例参考客厅浅灰石材完成面",
                center=_point(
                    min(width_mm - zone_width // 2, max(zone_width // 2, (min_x + max_x) // 2)),
                    min(depth_mm - zone_depth // 2, max(zone_depth // 2, (min_y + max_y) // 2)),
                ),
                width_mm=zone_width,
                depth_mm=zone_depth,
                material_id="mat_stone_light",
                confidence=0.68,
            )
        )
    tables = [asset for asset in selected if asset.category == "table"]
    if tables:
        table = tables[0]
        zones.append(
            RenderFloorZone(
                id="floor_zone_case_dining",
                label="案例参考餐厅灰石材完成面",
                center=table.position,
                width_mm=min(5_400, table.width_mm + 2_400),
                depth_mm=min(4_200, table.depth_mm + 2_200),
                material_id="mat_stone_light",
                rotation_deg=table.rotation_deg,
                confidence=0.68,
            )
        )
    beds = [asset for asset in selected if asset.category == "bed"]
    for index, bed in enumerate(beds[:4], start=1):
        zones.append(
            RenderFloorZone(
                id=f"floor_zone_case_bedroom_{index}",
                label=f"案例参考卧室{'人字拼' if index == 1 else '灰橡木'}完成面",
                center=bed.position,
                width_mm=min(4_800, bed.width_mm + 1_600),
                depth_mm=min(4_800, bed.depth_mm + 1_600),
                material_id="mat_herringbone" if index == 1 else "mat_gray_oak",
                rotation_deg=bed.rotation_deg,
                confidence=0.62,
            )
        )
    return zones


def _render_light_fixtures(
    mep: MepPreview,
    ceiling_zones: list[RenderCeilingZone],
    wall_height_mm: int,
) -> list[RenderLightFixture]:
    source = [point for point in mep.points if point.point_kind == "light"]
    fixtures: list[RenderLightFixture] = []
    stride = max(1, len(source) // 16)
    for index, point in enumerate(source[::stride][:16], start=1):
        fixtures.append(
            RenderLightFixture(
                id=f"fixture_source_{index}",
                label=f"筒灯 {index:02d}",
                position=point.position,
                elevation_mm=wall_height_mm - 135,
                kind="downlight",
                group="ceiling" if index % 4 else "accent",
                power_w=9 if index % 4 else 12,
            )
        )
    if not fixtures:
        for index, zone in enumerate(ceiling_zones, start=1):
            fixtures.append(
                RenderLightFixture(
                    id=f"fixture_zone_{index}",
                    label=f"{zone.label}灯具",
                    position=zone.center,
                    elevation_mm=wall_height_mm - zone.drop_mm - 25,
                    kind="pendant" if "餐" in zone.label else "downlight",
                    group="accent" if index % 3 == 0 else "ceiling",
                    power_w=24 if "餐" in zone.label else 9,
                )
            )
    return fixtures


def _orthogonal_route(start: Point2D, end: Point2D) -> list[Point2D]:
    bend = _point(end.x_mm, start.y_mm)
    points = [start, bend, end]
    return [point for index, point in enumerate(points) if index == 0 or point != points[index - 1]]


def _route_via_x(start: Point2D, end: Point2D, x_mm: int) -> list[Point2D]:
    points = [start, _point(x_mm, start.y_mm), _point(x_mm, end.y_mm), end]
    return [point for index, point in enumerate(points) if index == 0 or point != points[index - 1]]


def _catalog_asset(
    identifier: str,
    *,
    instance_id: str,
    position: Point2D,
    rotation_deg: int = 0,
    width_mm: int | None = None,
    depth_mm: int | None = None,
    confidence: float = 0.62,
    room_name: str | None = None,
) -> RenderAsset:
    item = asset_by_id(identifier)
    return RenderAsset(
        id=instance_id,
        catalog_id=identifier,
        label=str(item["name"]),
        category=str(item["category"]),
        position=position,
        width_mm=width_mm or int(item["width_mm"]),
        depth_mm=depth_mm or int(item["depth_mm"]),
        height_mm=int(item["height_mm"]),
        rotation_deg=rotation_deg,
        material_id=str(item["material_id"]),
        room_name=room_name,
        confidence=confidence,
    )


def _room_render_assets(rooms: list[PreviewRoom]) -> list[RenderAsset]:
    assets: list[RenderAsset] = []
    for room in rooms:
        xs = [point.x_mm for point in room.boundary]
        ys = [point.y_mm for point in room.boundary]
        min_x, max_x, min_y, max_y = min(xs), max(xs), min(ys), max(ys)
        width, depth = max_x - min_x, max_y - min_y
        if room.type == "living_room":
            # Media wall = the far (+y) side. Build the sofa group first, then
            # place the dining set so it cannot overlap the seating; if the room
            # is too small for a clearance-safe spot, the dining table is omitted
            # rather than stacked on the sofa.
            living_x = min_x + round(width * 0.34)
            sofa_y = min_y + round(depth * 0.28)
            coffee_y = sofa_y + 900
            tv_y = max_y - 220
            min_sofa_y = min_y + 500
            guard = 0
            while coffee_y > tv_y - 500 and sofa_y > min_sofa_y and guard < 40:
                sofa_y -= 120
                coffee_y = sofa_y + 900
                guard += 1
            sofa = _catalog_asset("sofa_3seat_modern", instance_id=f"asset_{room.id}_sofa", position=_point(living_x, sofa_y), rotation_deg=180, room_name=room.name)
            coffee = _catalog_asset("coffee_table_stone", instance_id=f"asset_{room.id}_coffee", position=_point(living_x, coffee_y), room_name=room.name)
            tv_cabinet = _catalog_asset("tv_cabinet_1800", instance_id=f"asset_{room.id}_tvcabinet", position=_point(living_x, max_y - 220), room_name=room.name)
            tv = _catalog_asset("tv_wall_65", instance_id=f"asset_{room.id}_tv", position=_point(living_x, max_y - 80), room_name=room.name)
            ac = _catalog_asset("ac_wall_mounted", instance_id=f"asset_{room.id}_ac", position=_point(min_x + 320, min_y + 220), rotation_deg=180, room_name=room.name)
            seating = [sofa, coffee, tv_cabinet, tv, ac]
            # Prefer the +x band for dining; fall back to any clear spot; omit
            # if the room genuinely cannot hold it without overlap.
            dining_assets = list(seating)
            dining = None
            for cand_x, cand_y, cand_rot in (
                (min_x + round(width * 0.80), min_y + round(depth * 0.50), 90),
                (min_x + round(width * 0.80), min_y + round(depth * 0.25), 0),
                (min_x + round(width * 0.15), max_y - round(depth * 0.15), 90),
            ):
                candidate = _catalog_asset("dining_table_6", instance_id=f"asset_{room.id}_dining", position=_point(cand_x, cand_y), rotation_deg=cand_rot, room_name=room.name)
                if find_asset_conflict(dining_assets, candidate, clearance_mm=80) is None:
                    dining = candidate
                    break
            if dining is None:
                spot = first_free_placement(
                    dining_assets, width_mm=1800, depth_mm=900,
                    room_bounds=(min_x, min_y, max_x, max_y),
                    rotation_deg=90, margin_mm=300, slack_mm=380,
                )
                if spot is not None:
                    dining = _catalog_asset("dining_table_6", instance_id=f"asset_{room.id}_dining", position=spot, rotation_deg=90, room_name=room.name)
            if dining is not None:
                seating.append(dining)
            assets.extend(seating)
        elif room.type == "bedroom":
            assets.append(
                _catalog_asset("bed_queen_soft", instance_id=f"asset_{room.id}_bed", position=_point(min_x + round(width * 0.48), min_y + round(depth * 0.48)), rotation_deg=90 if depth < width else 0, room_name=room.name)
            )
        elif room.type == "kitchen":
            assets.append(
                _catalog_asset("kitchen_base_1800", instance_id=f"asset_{room.id}_counter", position=_point(min_x + 450, min_y + depth // 2), rotation_deg=90, room_name=room.name)
            )
        elif room.type == "bathroom":
            # Vanity on the -x wall, water closet opposite, both off the door.
            assets.append(
                _catalog_asset("bath_vanity_900", instance_id=f"asset_{room.id}_vanity", position=_point(min_x + 450, min_y + 400), room_name=room.name)
            )
            assets.append(
                _catalog_asset("wc_one_piece", instance_id=f"asset_{room.id}_wc", position=_point(max_x - 450, max_y - 400), rotation_deg=180, room_name=room.name)
            )
    return assets


def _room_bounds(room: PreviewRoom) -> tuple[int, int, int, int]:
    xs = [point.x_mm for point in room.boundary]
    ys = [point.y_mm for point in room.boundary]
    return min(xs), max(xs), min(ys), max(ys)


def _apply_object_intents(
    assets: list[RenderAsset],
    spec: ProjectSpec,
    rooms: list[PreviewRoom],
    openings: list[PreviewOpening],
    width: int,
    depth: int,
) -> list[RenderAsset]:
    catalog_for_category = {
        "sofa": "sofa_3seat_modern",
        "bed": "bed_queen_soft",
        "cabinet": "wardrobe_2400",
        "table": "coffee_table_stone",
        "dining_table": "dining_table_6",
        "chair": "lounge_chair",
        "table_lamp": "table_lamp_warm",
        "tv": "tv_wall_65",
        "tv_cabinet": "tv_cabinet_1800",
        "ac": "ac_floor_standing",
    }
    category_aliases = {
        "沙发": "sofa",
        "组合沙发": "sofa",
        "床": "bed",
        "餐桌": "dining_table",
        "茶几": "table",
        "台灯": "table_lamp",
        "衣柜": "cabinet",
        "柜子": "cabinet",
        "餐椅": "chair",
        "电视柜": "tv_cabinet",
        "电视": "tv",
        "电视机": "tv",
        "空调": "ac",
        "柜机": "ac",
    }
    action_aliases = {
        "移动": "move",
        "移到": "move",
        "添加": "add",
        "增加": "add",
        "删除": "remove",
    }
    rich_moves = {
        (category_aliases.get(intent.category, intent.category), intent.room_name)
        for intent in spec.object_intents
        if str(intent.parameters.get("action", "")) in {"move", "移动", "移到"}
        and ("to_x_mm" in intent.parameters or "to_y_mm" in intent.parameters)
    }
    result = [asset.model_copy(deep=True) for asset in assets]
    for intent_index, intent in enumerate(spec.object_intents, start=1):
        category = category_aliases.get(intent.category, intent.category)
        parameters = dict(intent.parameters)
        if "length_mm" in parameters:
            parameters["depth_mm"] = parameters.get("depth_mm", parameters.get("width_mm"))
            parameters["width_mm"] = parameters["length_mm"]
        action = action_aliases.get(
            str(parameters.get("action", "")), str(parameters.get("action", ""))
        )
        if (
            (category, intent.room_name) in rich_moves
            and "to_x_mm" not in parameters
            and "to_y_mm" not in parameters
            and intent.source_text.strip() in {intent.category, category, "沙发", "组合沙发"}
        ):
            continue
        if not action and category in catalog_for_category and (
            "x_mm" in parameters or "y_mm" in parameters
        ):
            action = "add"
        requested_width = _coerce_int(parameters.get("width_mm", 0) or 0, 0)
        if action == "add" and "catalog_id" not in parameters:
            if category == "sofa":
                parameters["catalog_id"] = (
                    "sofa_case_modular_2800" if requested_width >= 2_500
                    else "sofa_case_compact_1960"
                )
            elif category == "dining_table" and requested_width >= 2_300:
                parameters["catalog_id"] = "dining_table_case_8"
            elif category == "bed":
                parameters["catalog_id"] = (
                    "bed_case_master_2300" if requested_width >= 2_200
                    else "bed_case_guest_2120" if requested_width >= 2_060
                    else "bed_case_guest_2000" if requested_width >= 1_900
                    else "bed_case_guest_1800"
                )
        if action == "move":
            candidates = [asset for asset in result if asset.category == category]
            requested_room = str(parameters.get("room_name") or intent.room_name or "")
            if requested_room:
                room_matches = [asset for asset in candidates if asset.room_name and requested_room in asset.room_name]
                candidates = room_matches or candidates
            if not candidates:
                continue
            from_x = parameters.get("from_x_mm")
            from_y = parameters.get("from_y_mm")
            requested_width = _coerce_int(parameters.get("width_mm", 0) or 0, 0)
            candidates.sort(
                key=lambda candidate: (
                    0 if from_x is None else abs(candidate.position.x_mm - _coerce_int(from_x, candidate.position.x_mm)),
                    0 if from_y is None else abs(candidate.position.y_mm - _coerce_int(from_y, candidate.position.y_mm)),
                    0 if not requested_width else abs(candidate.width_mm - requested_width),
                    candidate.provenance != "user_selected",
                    candidate.id,
                )
            )
            asset = candidates[0]
            x = _coerce_int(
                parameters.get(
                    "to_x_mm", parameters.get("x_mm", asset.position.x_mm)
                ),
                asset.position.x_mm,
            ) + _coerce_int(parameters.get("dx_mm", 0), 0)
            y = _coerce_int(
                parameters.get(
                    "to_y_mm", parameters.get("y_mm", asset.position.y_mm)
                ),
                asset.position.y_mm,
            ) + _coerce_int(parameters.get("dy_mm", 0), 0)
            placement = str(parameters.get("placement", ""))
            room = next((item for item in rooms if requested_room and requested_room in item.name), None)
            if room is None and asset.room_name:
                room = next((item for item in rooms if item.name == asset.room_name), None)
            min_x, max_x, min_y, max_y = _room_bounds(room) if room else (0, width, 0, depth)
            margin_x = max(250, asset.width_mm // 2 + 100)
            margin_y = max(250, asset.depth_mm // 2 + 100)
            if placement == "居中":
                x, y = (min_x + max_x) // 2, (min_y + max_y) // 2
            elif placement in {"左侧", "靠墙"}:
                x = min_x + margin_x
            elif placement == "右侧":
                x = max_x - margin_x
            elif placement == "靠窗":
                window = min(
                    (opening for opening in openings if opening.kind == "window"),
                    key=lambda opening: _distance(opening.position, asset.position),
                    default=None,
                )
                if window:
                    x = window.position.x_mm
                    y = window.position.y_mm + (margin_y if window.position.y_mm <= (min_y + max_y) / 2 else -margin_y)
            x = max(min_x + margin_x, min(max_x - margin_x, x))
            y = max(min_y + margin_y, min(max_y - margin_y, y))
            asset.position = _point(x, y)
            if "rotation_deg" in parameters:
                asset.rotation_deg = _coerce_int(parameters["rotation_deg"], asset.rotation_deg) % 360
            asset.provenance = "user_selected"
            asset.confidence = 1.0
        elif action == "add" and (
            category in catalog_for_category or "catalog_id" in parameters
        ):
            identifier = str(
                parameters.get("catalog_id")
                or catalog_for_category.get(category, "")
            )
            try:
                asset_by_id(identifier)
            except KeyError:
                continue
            room = next((item for item in rooms if intent.room_name and intent.room_name in item.name), None)
            if room:
                min_x, max_x, min_y, max_y = _room_bounds(room)
                position = _point((min_x + max_x) // 2, (min_y + max_y) // 2)
            elif category == "table_lamp" and result:
                anchor = next((asset for asset in result if asset.category in {"sofa", "bed", "table"}), result[0])
                position = _point(anchor.position.x_mm + anchor.width_mm // 2 + 350, anchor.position.y_mm)
            else:
                position = _point(width // 2, depth // 2)
            if "x_mm" in parameters or "y_mm" in parameters:
                position = _point(
                    _coerce_int(parameters.get("x_mm", position.x_mm), position.x_mm),
                    _coerce_int(parameters.get("y_mm", position.y_mm), position.y_mm),
                )
            quantity = max(1, min(12, intent.quantity))
            for quantity_index in range(quantity):
                offset = _coerce_int(parameters.get("spacing_mm", 650), 650) * quantity_index
                instance = _catalog_asset(
                    identifier,
                    instance_id=(
                        f"asset_chat_{category}_{intent_index}_{quantity_index + 1}"
                    ),
                    position=_point(position.x_mm + offset, position.y_mm),
                    rotation_deg=_coerce_int(parameters.get("rotation_deg", 0), 0),
                    width_mm=(
                        _coerce_int(parameters["width_mm"], 0)
                        if "width_mm" in parameters
                        else None
                    ),
                    depth_mm=(
                        _coerce_int(parameters["depth_mm"], 0)
                        if "depth_mm" in parameters
                        else None
                    ),
                    confidence=1.0,
                    room_name=intent.room_name,
                )
                updates: dict[str, object] = {"provenance": "user_selected"}
                if "height_mm" in parameters:
                    updates["height_mm"] = _coerce_int(parameters["height_mm"], 0)
                instance = instance.model_copy(update=updates)
                duplicate = next(
                    (
                        asset
                        for asset in result
                        if asset.category == instance.category
                        and _distance(asset.position, instance.position) <= 100
                    ),
                    None,
                )
                if duplicate is None:
                    result.append(instance)
                else:
                    replacement_updates: dict[str, object] = {"id": duplicate.id}
                    if "rotation_deg" not in parameters:
                        replacement_updates["rotation_deg"] = duplicate.rotation_deg
                    replacement = instance.model_copy(update=replacement_updates)
                    result[result.index(duplicate)] = replacement
    selected_sofas = [
        asset
        for asset in result
        if asset.category == "sofa" and asset.provenance == "user_selected"
    ]
    if len(selected_sofas) >= 2 and not any(
        asset.catalog_id == "coffee_table_stone" and asset.room_name == "客厅"
        for asset in result
    ):
        center = _point(
            round(sum(asset.position.x_mm for asset in selected_sofas) / len(selected_sofas)),
            round(sum(asset.position.y_mm for asset in selected_sofas) / len(selected_sofas)),
        )
        result.append(
            _catalog_asset(
                "coffee_table_stone",
                instance_id="asset_case_accessory_coffee_table",
                position=center,
                room_name="客厅",
                confidence=0.62,
            )
        )
    return result


def _entry_requested(spec: ProjectSpec) -> bool:
    return "大门" in spec.source_text or "入户门" in spec.source_text or any(
        intent.category == "entry_door" for intent in spec.object_intents
    )


def _entry_dimensions(spec: ProjectSpec) -> tuple[int, int]:
    for intent in reversed(spec.object_intents):
        if intent.category == "entry_door":
            return (
                _coerce_int(intent.parameters.get("width_mm", 1100), 1100),
                _coerce_int(intent.parameters.get("height_mm", 2200), 2200),
            )
    return 1100, 2200


def _cad_render_assets(entities) -> list[RenderAsset]:
    furniture = [entity for entity in entities if entity.category == "furniture"]
    centers = [_entity_center(entity) for entity in furniture]
    clusters = _cluster_points(centers, 650)
    assets: list[RenderAsset] = []
    catalog_cycle = (
        "sofa_3seat_modern",
        "bed_queen_soft",
        "dining_table_6",
        "wardrobe_2400",
        "lounge_chair",
    )
    for index, (center, support) in enumerate(
        [cluster for cluster in clusters if cluster[1] >= 8][:12], start=1
    ):
        identifier = catalog_cycle[(index - 1) % len(catalog_cycle)]
        assets.append(
            _catalog_asset(
                identifier,
                instance_id=f"asset_cad_placeholder_{index}",
                position=center,
                rotation_deg=90 if index % 2 == 0 else 0,
                confidence=min(0.68, 0.36 + support / 800),
            )
        )
    return assets


def _cad_staircases(entities, floor_height_mm: int) -> list[RenderStaircase]:
    stair_entities = [
        entity
        for entity in entities
        if "stair" in entity.source_layer.casefold()
        or "楼梯" in entity.source_layer
        or "stair" in (entity.source_block or "").casefold()
        or "楼梯" in (entity.source_block or "")
    ]
    centers = [_entity_center(entity) for entity in stair_entities]
    clusters = _cluster_points(centers, 1_000)
    candidates = [cluster for cluster in clusters if cluster[1] >= 8][:4]
    merged: list[tuple[Point2D, int]] = []
    for center, support in candidates:
        duplicate_index = next(
            (
                index
                for index, (existing, _) in enumerate(merged)
                if _distance(center, existing) <= 2_400
            ),
            None,
        )
        if duplicate_index is None:
            merged.append((center, support))
            continue
        existing, existing_support = merged[duplicate_index]
        total = existing_support + support
        merged[duplicate_index] = (
            _point(
                round((existing.x_mm * existing_support + center.x_mm * support) / total),
                round((existing.y_mm * existing_support + center.y_mm * support) / total),
            ),
            total,
        )
    result: list[RenderStaircase] = []
    for index, (center, support) in enumerate(merged, start=1):
        members = [entity for entity in stair_entities if _distance(_entity_center(entity), center) <= 1_800]
        points = [point for entity in members for point in entity.points]
        if not points:
            continue
        width = max(point.x_mm for point in points) - min(point.x_mm for point in points)
        length = max(point.y_mm for point in points) - min(point.y_mm for point in points)
        orientation = 90 if width > length else 0
        result.append(
            RenderStaircase(
                id=f"stair_cad_{index}",
                center=center,
                width_mm=max(1_000, min(3_200, min(width, length))),
                length_mm=max(2_400, min(7_000, max(width, length))),
                floor_height_mm=floor_height_mm,
                flights=2,
                steps_per_flight=max(8, min(12, round(floor_height_mm / 170 / 2))),
                orientation_deg=orientation,
                provenance="source_drawing",
                confidence=min(0.92, 0.62 + support / 250),
            )
        )
    return result


def _point_to_segment_distance(point: Point2D, wall: PreviewLine) -> float:
    dx = wall.end.x_mm - wall.start.x_mm
    dy = wall.end.y_mm - wall.start.y_mm
    length_squared = dx * dx + dy * dy
    if length_squared == 0:
        return _distance(point, wall.start)
    fraction = max(
        0.0,
        min(
            1.0,
            ((point.x_mm - wall.start.x_mm) * dx + (point.y_mm - wall.start.y_mm) * dy)
            / length_squared,
        ),
    )
    projection = _point(
        round(wall.start.x_mm + fraction * dx),
        round(wall.start.y_mm + fraction * dy),
    )
    return _distance(point, projection)


def _segments_intersect(a: Point2D, b: Point2D, c: Point2D, d: Point2D) -> bool:
    def cross(first: Point2D, second: Point2D, third: Point2D) -> int:
        return ((second.x_mm - first.x_mm) * (third.y_mm - first.y_mm)
                - (second.y_mm - first.y_mm) * (third.x_mm - first.x_mm))

    def on_segment(first: Point2D, second: Point2D, point: Point2D) -> bool:
        return (
            min(first.x_mm, second.x_mm) <= point.x_mm <= max(first.x_mm, second.x_mm)
            and min(first.y_mm, second.y_mm) <= point.y_mm <= max(first.y_mm, second.y_mm)
        )

    values = cross(a, b, c), cross(a, b, d), cross(c, d, a), cross(c, d, b)
    if ((values[0] > 0 > values[1] or values[0] < 0 < values[1])
            and (values[2] > 0 > values[3] or values[2] < 0 < values[3])):
        return True
    return any(
        value == 0 and on_segment(first, second, point)
        for value, first, second, point in (
            (values[0], a, b, c), (values[1], a, b, d),
            (values[2], c, d, a), (values[3], c, d, b),
        )
    )


def _camera_position(target: Point2D, width: int, height: int, walls: list[PreviewLine], seed: int) -> Point2D:
    candidates: list[tuple[tuple[int, float, int], Point2D]] = []
    angles = [seed * 45 + offset for offset in (0, 45, 90, 135, 180, 225, 270, 315)]
    for radius in (3_200, 4_200, 5_200):
        for angle_deg in angles:
            angle = math.radians(angle_deg)
            candidate = _point(
                round(target.x_mm + math.cos(angle) * radius),
                round(target.y_mm + math.sin(angle) * radius),
            )
            if not (450 <= candidate.x_mm <= width - 450 and 450 <= candidate.y_mm <= height - 450):
                continue
            clearance = min((_point_to_segment_distance(candidate, wall) for wall in walls), default=2_000)
            dx, dy = target.x_mm - candidate.x_mm, target.y_mm - candidate.y_mm
            sight_end = _point(round(target.x_mm - dx * 0.16), round(target.y_mm - dy * 0.16))
            crossings = sum(
                1 for wall in walls
                if _segments_intersect(candidate, sight_end, wall.start, wall.end)
            )
            candidates.append(((crossings, -min(clearance, 2_000), abs(radius - 4_200)), candidate))
    if candidates:
        return min(candidates, key=lambda item: item[0])[1]
    return _point(min(width - 500, max(500, target.x_mm - 2_000)), min(height - 500, max(500, target.y_mm - 2_000)))


def _asset_camera_position(
    asset: RenderAsset,
    width: int,
    height: int,
    walls: list[PreviewLine],
    seed: int,
) -> Point2D:
    # Blender rotates furniture around +Y; its local front (-Z) maps to this
    # direction in the CAD X/Y plane.
    base_angle = -asset.rotation_deg - 90
    candidates: list[tuple[tuple[int, int, int, int], Point2D]] = []
    # Ranked candidate arcs: interior shots read best from a 35-45° front
    # diagonal (sofa front + room context), then near-front, then the rear
    # arc as a last resort.
    radius_order = (4_200, 5_200, 3_400)
    offset_order = (35, -35, 55, -55, 15, -15, 0, 180, 150, 210, -130, 130)
    for radius_rank, radius in enumerate(radius_order):
        for offset_rank, offset in enumerate(offset_order):
            angle = math.radians(base_angle + offset)
            point = _point(
                round(asset.position.x_mm + math.cos(angle) * radius),
                round(asset.position.y_mm + math.sin(angle) * radius),
            )
            if not (350 <= point.x_mm <= width - 350 and 350 <= point.y_mm <= height - 350):
                continue
            edge_clearance = min(point.x_mm, point.y_mm, width - point.x_mm, height - point.y_mm)
            clearance = min(
                (_point_to_segment_distance(point, wall) for wall in walls),
                default=2_000,
            )
            crossings = sum(
                1
                for wall in walls
                if _segments_intersect(point, asset.position, wall.start, wall.end)
            )
            candidates.append(
                (
                    (
                        crossings,
                        offset_rank,
                        radius_rank,
                        -min(clearance, edge_clearance, 2_000),
                    ),
                    point,
                )
            )
    if candidates:
        return min(candidates, key=lambda item: item[0])[1]
    return _camera_position(asset.position, width, height, [], seed)


def _camera_views(width: int, height: int, assets: list[RenderAsset], walls: list[PreviewLine]) -> list[RenderCameraView]:
    render_walls = [wall for wall in walls if wall.renderable]
    preferred = sorted(
        assets,
        key=lambda asset: (
            asset.provenance != "user_selected",
            {"sofa": 0, "bed": 1, "table": 2}.get(asset.category, 9),
            0
            if asset.category == "sofa" and asset.catalog_id == "sofa_case_modular_2800"
            else 0
            if asset.category == "bed" and (
                asset.room_name == "主卧" or asset.catalog_id == "bed_case_master_2300"
            )
            else 1,
            asset.id,
        ),
    )
    anchors: list[RenderAsset] = []
    for category in ("sofa", "bed", "table"):
        match = next((asset for asset in preferred if asset.category == category), None)
        if match is not None:
            anchors.append(match)
    fallback_positions = (
        _point(width // 2, height // 2),
        _point(width * 3 // 4, height // 3),
        _point(width // 3, height * 3 // 4),
    )
    while len(anchors) < 3:
        index = len(anchors)
        anchors.append(
            _catalog_asset(
                "sofa_3seat_modern",
                instance_id=f"camera_anchor_{index + 1}",
                position=fallback_positions[index],
            )
        )
    views: list[RenderCameraView] = []
    labels = ("客厅人眼视角", "卧室人眼视角", "餐区人眼视角")
    for index, asset in enumerate(anchors[:3]):
        position = _asset_camera_position(asset, width, height, render_walls, index)
        views.append(
            RenderCameraView(
                id=f"camera_human_{index + 1}",
                label=labels[index],
                position=Point3D(x_mm=position.x_mm, y_mm=1550, z_mm=position.y_mm),
                target=Point3D(
                    x_mm=asset.position.x_mm,
                    y_mm=max(1_000, min(1_250, round(asset.height_mm * 0.55 + 400))),
                    z_mm=asset.position.y_mm,
                ),
                lens_mm=28,
            )
        )
    views.append(
        RenderCameraView(
            id="camera_overview",
            label="全屋鸟瞰",
            position=Point3D(x_mm=width // 2, y_mm=max(width, height), z_mm=-max(width, height) // 3),
            target=Point3D(x_mm=width // 2, y_mm=0, z_mm=height // 2),
            lens_mm=34,
        )
    )
    return views


def _bathroom_service_centers(entities, bathroom_count: int) -> list[Point2D]:
    explicit = [
        _entity_center(entity)
        for entity in entities
        if entity.source_layer.casefold() == "a_toilet_kitch"
    ]
    centers = [center for center, _ in _cluster_points(explicit, 650)]
    fixture_centers = [
        _entity_center(entity) for entity in entities if entity.category == "fixture"
    ]
    if len(centers) < bathroom_count:
        bins = Counter(
            (round(point.x_mm / 1_500), round(point.y_mm / 1_500))
            for point in fixture_centers
        )
        for (grid_x, grid_y), _ in bins.most_common():
            candidate = _point(grid_x * 1_500, grid_y * 1_500)
            if all(_distance(candidate, current) > 2_000 for current in centers):
                nearby = [
                    point for point in fixture_centers if _distance(point, candidate) <= 1_500
                ]
                if nearby:
                    centers.append(
                        _point(
                            round(sum(point.x_mm for point in nearby) / len(nearby)),
                            round(sum(point.y_mm for point in nearby) / len(nearby)),
                        )
                    )
            if len(centers) >= bathroom_count:
                break
    return sorted(centers[:bathroom_count], key=lambda point: (point.y_mm, point.x_mm))


def _kitchen_service_center(
    entities, bathrooms: list[Point2D], width: int, height: int
) -> Point2D:
    fixture_centers = [
        _entity_center(entity) for entity in entities if entity.category == "fixture"
    ]
    remaining = [
        point
        for point in fixture_centers
        if not bathrooms or min(_distance(point, bathroom) for bathroom in bathrooms) > 2_200
    ]
    if not remaining:
        return _point(round(width * 0.42), round(height * 0.13))
    bins = Counter(
        (round(point.x_mm / 1_500), round(point.y_mm / 1_500)) for point in remaining
    )
    grid_x, grid_y = bins.most_common(1)[0][0]
    seed = _point(grid_x * 1_500, grid_y * 1_500)
    nearby = [point for point in remaining if _distance(point, seed) <= 2_200]
    return _point(
        round(sum(point.x_mm for point in nearby) / len(nearby)),
        round(sum(point.y_mm for point in nearby) / len(nearby)),
    )


def _build_cad_mep_preview(
    spec: ProjectSpec, entities, width: int, height: int, wall_height: int
) -> MepPreview:
    light_entities = [
        entity
        for entity in entities
        if (
            "light" in entity.source_layer.casefold()
            or "照明" in entity.source_layer
            or "灯" in entity.source_layer
        )
        and "dim" not in entity.source_layer.casefold()
    ]
    light_clusters = _cluster_points(
        [_entity_center(entity) for entity in light_entities], 180
    )[:160]
    bathroom_count = max(1, spec.project_context.bathroom_count or 1)
    bathrooms = _bathroom_service_centers(entities, bathroom_count)
    kitchen = _kitchen_service_center(entities, bathrooms, width, height)

    riser_entities = [
        entity
        for entity in entities
        if "liguan" in (entity.source_block or "").casefold()
        or "立管" in (entity.source_block or "")
        or entity.source_layer.casefold().startswith("wp_")
    ]
    if riser_entities:
        riser = min(
            (_entity_center(entity) for entity in riser_entities),
            key=lambda point: min(
                (_distance(point, bathroom) for bathroom in bathrooms), default=0
            ),
        )
        riser_provenance = "source_drawing"
        riser_confidence = 0.82
    else:
        reference = bathrooms[0] if bathrooms else kitchen
        riser = _point(min(width - 300, reference.x_mm + 450), reference.y_mm)
        riser_provenance = "rule_generated"
        riser_confidence = 0.5

    all_light_points = [cluster[0] for cluster in light_clusters]
    if all_light_points:
        average_x = round(sum(point.x_mm for point in all_light_points) / len(all_light_points))
        average_y = round(sum(point.y_mm for point in all_light_points) / len(all_light_points))
    else:
        average_x, average_y = width // 2, height // 2
    panel_x = 700 if average_x <= width / 2 else width - 700
    panel = _point(panel_x, min(height - 500, max(500, average_y)))
    manifold = _point(min(width - 450, max(450, riser.x_mm - 420)), min(height - 450, riser.y_mm + 420))
    heater = _point(min(width - 450, kitchen.x_mm + 520), min(height - 450, kitchen.y_mm + 520))
    gas_source = _point(450 if kitchen.x_mm < width / 2 else width - 450, kitchen.y_mm)
    weak_point = _point(round(width * 0.68), round(height * 0.68))

    points: list[MepPoint] = [
        MepPoint(
            id="mep_cad_panel",
            system="power",
            label="建议配电箱（位置待确认）",
            position=panel,
            elevation_mm=1800,
            confidence=0.45,
            point_kind="distribution_panel",
        ),
        MepPoint(
            id="mep_cad_riser",
            system="drainage",
            label="源图立管" if riser_provenance == "source_drawing" else "建议排水立管",
            position=riser,
            elevation_mm=0,
            provenance=riser_provenance,
            confidence=riser_confidence,
            point_kind="riser",
            knowledge_refs=["CN.WATER.DRAIN.DN50.SLOPE", "CN.WATER.DRAIN.DN110.SLOPE"],
        ),
        MepPoint(
            id="mep_cad_manifold",
            system="cold_water",
            label="建议给水分水器",
            position=manifold,
            elevation_mm=500,
            confidence=0.5,
            point_kind="manifold",
            knowledge_refs=["PRACTICE.WATER.MANIFOLD"],
        ),
        MepPoint(
            id="mep_cad_heater",
            system="hot_water",
            label="建议热水器/热源（设备待选）",
            position=heater,
            elevation_mm=1500,
            confidence=0.45,
            point_kind="heat_source",
            knowledge_refs=["PRACTICE.WATER.MANIFOLD"],
        ),
        MepPoint(
            id="mep_cad_kitchen_power",
            system="power",
            label="厨房独立插座",
            position=_point(kitchen.x_mm - 300, kitchen.y_mm),
            elevation_mm=1200,
            confidence=0.72,
            point_kind="socket",
            circuit_id="E-KITCHEN-01",
            knowledge_refs=["CN.ELECTRIC.CIRCUIT.KITCHEN"],
        ),
        MepPoint(
            id="mep_cad_weak",
            system="weak_current",
            label="客厅弱电点位建议",
            position=weak_point,
            elevation_mm=300,
            confidence=0.45,
            point_kind="data_socket",
            circuit_id="ELV-LIVING-01",
        ),
        MepPoint(
            id="mep_cad_gas",
            system="gas",
            label="厨房燃气点位建议",
            position=_point(kitchen.x_mm + 300, kitchen.y_mm),
            elevation_mm=900,
            confidence=0.55,
            point_kind="gas_terminal",
        ),
    ]
    for index, (light, support) in enumerate(light_clusters, start=1):
        points.append(
            MepPoint(
                id=f"mep_source_light_{index}",
                system="power",
                label=f"源图灯具 {index:03d}",
                position=light,
                elevation_mm=max(2_400, wall_height - 200),
                provenance="source_drawing",
                confidence=min(0.98, 0.78 + support * 0.02),
                point_kind="light",
                circuit_id="E-LIGHT-SOURCE",
            )
        )

    wet_points: list[tuple[str, Point2D]] = [
        (f"卫生间湿区 {index}", center) for index, center in enumerate(bathrooms, start=1)
    ]
    wet_points.append(("厨房水槽", kitchen))
    drain_dn50_slope = float(knowledge_value("CN.WATER.DRAIN.DN50.SLOPE", "minimum_slope", 0.035))
    drain_dn110_slope = float(knowledge_value("CN.WATER.DRAIN.DN110.SLOPE", "minimum_slope", 0.020))
    cold_terminals: list[Point2D] = []
    hot_terminals: list[Point2D] = []
    drain_terminals: list[tuple[str, Point2D, bool]] = []
    routes: list[MepRoute] = []
    for index, (label, center) in enumerate(wet_points, start=1):
        cold = _point(center.x_mm - 240, center.y_mm)
        hot = _point(center.x_mm + 240, center.y_mm)
        drain = _point(center.x_mm, center.y_mm + 320)
        points.extend(
            [
                MepPoint(id=f"mep_cad_cold_{index}", system="cold_water", label=f"{label}冷水", position=cold, elevation_mm=450, confidence=0.68, point_kind="water_terminal", knowledge_refs=["PRACTICE.WATER.MANIFOLD"]),
                MepPoint(id=f"mep_cad_hot_{index}", system="hot_water", label=f"{label}热水", position=hot, elevation_mm=450, confidence=0.65, point_kind="water_terminal", knowledge_refs=["PRACTICE.WATER.MANIFOLD"]),
                MepPoint(id=f"mep_cad_drain_{index}", system="drainage", label=f"{label}排水", position=drain, elevation_mm=0, confidence=0.68, point_kind="drain_terminal", knowledge_refs=["CN.WATER.TRAP.SEAL"]),
            ]
        )
        is_kitchen = label == "厨房水槽"
        cold_terminals.append(cold)
        hot_terminals.append(hot)
        drain_terminals.append((label, drain, is_kitchen))

    service_x = round(sum(point.x_mm for point in cold_terminals) / len(cold_terminals))
    cold_spine_x = service_x - 140
    hot_spine_x = service_x + 140
    min_service_y = min(point.y_mm for point in cold_terminals)
    max_service_y = max(point.y_mm for point in cold_terminals)
    routes.extend(
        [
            MepRoute(id="route_cad_cold_trunk", system="cold_water", label="冷水主干建议 DN20", points=[manifold, _point(cold_spine_x, manifold.y_mm), _point(cold_spine_x, min_service_y), _point(cold_spine_x, max_service_y)], diameter_mm=20, confidence=0.58, route_kind="trunk", knowledge_refs=["PRACTICE.WATER.MANIFOLD", "PRACTICE.MEP.ROUTE_COORDINATION"]),
            MepRoute(id="route_cad_hot_trunk", system="hot_water", label="热水主干建议 DN20", points=[heater, _point(hot_spine_x, heater.y_mm), _point(hot_spine_x, min_service_y), _point(hot_spine_x, max_service_y)], diameter_mm=20, confidence=0.55, route_kind="trunk", knowledge_refs=["PRACTICE.WATER.MANIFOLD", "PRACTICE.MEP.ROUTE_COORDINATION"]),
        ]
    )
    for index, ((label, _), cold, hot) in enumerate(
        zip(wet_points, cold_terminals, hot_terminals, strict=False), start=1
    ):
        routes.extend(
            [
                MepRoute(id=f"route_cad_cold_{index}", system="cold_water", label=f"{label}冷水支管建议", points=[_point(cold_spine_x, cold.y_mm), cold], diameter_mm=20, confidence=0.58, route_kind="branch", knowledge_refs=["PRACTICE.WATER.MANIFOLD"]),
                MepRoute(id=f"route_cad_hot_{index}", system="hot_water", label=f"{label}热水支管建议", points=[_point(hot_spine_x, hot.y_mm), hot], diameter_mm=20, confidence=0.55, route_kind="branch", knowledge_refs=["PRACTICE.WATER.MANIFOLD"]),
            ]
        )

    drain_spine_x = riser.x_mm
    for index, (label, drain, is_kitchen) in enumerate(drain_terminals, start=1):
        slope = drain_dn50_slope if is_kitchen else drain_dn110_slope
        diameter = 50 if is_kitchen else 110
        ref = "CN.WATER.DRAIN.DN50.SLOPE" if is_kitchen else "CN.WATER.DRAIN.DN110.SLOPE"
        routes.append(
            MepRoute(
                id=f"route_cad_drain_{index}",
                system="drainage",
                label=f"{label}排水建议 DN{diameter} i={slope:.3f}",
                points=_route_via_x(drain, riser, drain_spine_x),
                diameter_mm=diameter,
                slope=slope,
                confidence=0.5,
                route_kind="branch",
                knowledge_refs=[ref, "CN.WATER.TRAP.SEAL", "PRACTICE.MEP.ROUTE_COORDINATION"],
            )
        )

    if all_light_points:
        split_x = sorted(point.x_mm for point in all_light_points)[len(all_light_points) // 2]
        split_y = sorted(point.y_mm for point in all_light_points)[len(all_light_points) // 2]
        quadrants = (
            ("西北", [point for point in all_light_points if point.x_mm <= split_x and point.y_mm <= split_y]),
            ("东北", [point for point in all_light_points if point.x_mm > split_x and point.y_mm <= split_y]),
            ("西南", [point for point in all_light_points if point.x_mm <= split_x and point.y_mm > split_y]),
            ("东南", [point for point in all_light_points if point.x_mm > split_x and point.y_mm > split_y]),
        )
        for index, (name, members) in enumerate(quadrants, start=1):
            if not members:
                continue
            target = _point(
                round(sum(point.x_mm for point in members) / len(members)),
                round(sum(point.y_mm for point in members) / len(members)),
            )
            routes.append(
                MepRoute(
                    id=f"route_cad_light_{index}",
                    system="power",
                    label=f"照明回路 {index}（{name}分区建议）",
                    points=_route_via_x(panel, target, panel.x_mm + (160 * index if panel.x_mm < width / 2 else -160 * index)),
                    confidence=0.55,
                    route_kind="circuit",
                    circuit_id=f"E-LIGHT-{index:02d}",
                )
            )
    routes.extend(
        [
            MepRoute(id="route_cad_kitchen_power", system="power", label="厨房独立回路建议 16A + RCD", points=_route_via_x(panel, _point(kitchen.x_mm - 300, kitchen.y_mm), panel.x_mm + (850 if panel.x_mm < width / 2 else -850)), confidence=0.6, route_kind="circuit", circuit_id="E-KITCHEN-01", knowledge_refs=["CN.ELECTRIC.CIRCUIT.KITCHEN"]),
            MepRoute(id="route_cad_weak", system="weak_current", label="弱电独立走线建议", points=_route_via_x(_point(panel.x_mm, panel.y_mm + 420), weak_point, panel.x_mm + (1100 if panel.x_mm < width / 2 else -1100)), confidence=0.45, route_kind="circuit", circuit_id="ELV-LIVING-01", knowledge_refs=["PRACTICE.MEP.ROUTE_COORDINATION"]),
            MepRoute(id="route_cad_gas", system="gas", label="厨房燃气支管建议", points=_route_via_x(gas_source, _point(kitchen.x_mm + 300, kitchen.y_mm), kitchen.x_mm + 650), diameter_mm=20, confidence=0.5, route_kind="connection"),
        ]
    )
    return MepPreview(points=points, routes=routes)


def _rectangle(identifier: str, name: str, room_type: str, x: int, y: int, width: int, height: int) -> PreviewRoom:
    return PreviewRoom(
        id=identifier,
        name=name,
        type=room_type,
        boundary=[_point(x, y), _point(x + width, y), _point(x + width, y + height), _point(x, y + height)],
    )


def _default_rooms(width: int, height: int, bathroom_count: int) -> list[PreviewRoom]:
    split_x = int(width * 0.60)
    split_y = int(height * 0.55)
    service_split = int(split_y * 0.62)
    rooms = [
        _rectangle("room_living", "客餐厅", "living_room", 0, 0, split_x, split_y),
        _rectangle("room_kitchen", "厨房", "kitchen", split_x, 0, width - split_x, service_split),
        _rectangle("room_bath", "卫生间", "bathroom", split_x, service_split, width - split_x, split_y - service_split),
        _rectangle("room_bed_1", "主卧", "bedroom", 0, split_y, width // 2, height - split_y),
        _rectangle("room_bed_2", "次卧", "bedroom", width // 2, split_y, width - width // 2, height - split_y),
    ]
    if bathroom_count > 1:
        rooms[-1].name = "次卧 / 客卫区"
    return rooms


def _room_edges(room: PreviewRoom) -> Iterable[tuple[Point2D, Point2D]]:
    points = room.boundary
    for index, start in enumerate(points):
        yield start, points[(index + 1) % len(points)]


def _walls(rooms: list[PreviewRoom]) -> list[PreviewLine]:
    unique: dict[tuple[tuple[int, int], tuple[int, int]], PreviewLine] = {}
    for room in rooms:
        for start, end in _room_edges(room):
            a = (start.x_mm, start.y_mm)
            b = (end.x_mm, end.y_mm)
            key = tuple(sorted((a, b)))
            if key not in unique:
                unique[key] = PreviewLine(
                    id=f"wall_{len(unique) + 1}",
                    start=start,
                    end=end,
                    kind="partition",
                    width_mm=160,
                )
    return list(unique.values())


def build_preview(
    spec: ProjectSpec,
    cad_ingestion: CadIngestion | None = None,
    cad_scene_ir: CadSceneIR | None = None,
) -> ProjectPreview:
    if (
        cad_ingestion is not None
        and cad_scene_ir is not None
        and cad_ingestion.status == "confirmed"
        and cad_ingestion.confirmed_candidate_id
    ):
        return _build_cad_import_preview(spec, cad_ingestion, cad_scene_ir)
    if spec.rooms and all(len(room.boundary) >= 4 for room in spec.rooms):
        rooms = [PreviewRoom(id=room.id, name=room.name, type=room.type, boundary=room.boundary) for room in spec.rooms]
        max_x = max(point.x_mm for room in rooms for point in room.boundary)
        max_y = max(point.y_mm for room in rooms for point in room.boundary)
        width, height = max(1000, max_x), max(1000, max_y)
    else:
        area = spec.project_context.area_max_m2 or spec.project_context.area_min_m2 or 90
        width = 10_000
        height = max(6_500, min(12_000, int(area * 1_000_000 / width)))
        rooms = _default_rooms(width, height, spec.project_context.bathroom_count or 1)

    split_x = int(width * 0.60)
    split_y = int(height * 0.55)
    construction_walls = _walls(rooms)
    openings = [
        PreviewOpening(id="door_entry", kind="door", position=_point(split_x // 2, 0), width_mm=1100, height_mm=2200, rotation_deg=0, is_entry=True),
        PreviewOpening(id="door_kitchen", kind="door", position=_point(split_x, int(split_y * 0.32)), width_mm=800, rotation_deg=90),
        PreviewOpening(id="door_bath", kind="door", position=_point(split_x, int(split_y * 0.78)), width_mm=750, rotation_deg=90),
        PreviewOpening(id="window_living", kind="window", position=_point(min(split_x - 1000, 4700), 0), width_mm=1800, height_mm=1420, rotation_deg=0),
        PreviewOpening(id="window_bed", kind="window", position=_point(1900, height), width_mm=1800, height_mm=1420, rotation_deg=0),
    ]
    for opening in openings:
        snapped = _snap_opening_to_wall_with_host(opening.position, construction_walls)
        if snapped:
            opening.position, opening.rotation_deg, opening.host_wall_id = snapped
    if _entry_requested(spec):
        entry_width, entry_height = _entry_dimensions(spec)
        openings[0].width_mm = entry_width
        openings[0].height_mm = entry_height

    kitchen = _point(int(width * 0.82), int(height * 0.19))
    bathroom = _point(int(width * 0.82), int(height * 0.45))
    panel = _point(650, 650)
    media = _point(int(width * 0.30), int(height * 0.24))
    kitchen_socket = _point(kitchen.x_mm - 520, kitchen.y_mm - 380)
    kitchen_hot = _point(kitchen.x_mm + 260, kitchen.y_mm)
    kitchen_gas = _point(kitchen.x_mm + 520, kitchen.y_mm + 420)
    manifold = _point(width - 650, max(650, bathroom.y_mm - 500))
    heater = _point(width - 650, min(height - 650, bathroom.y_mm + 500))
    riser = _point(width - 220, bathroom.y_mm)
    points = [
        MepPoint(id="mep_panel", system="power", label="配电箱", position=panel, elevation_mm=1800, point_kind="distribution_panel"),
        MepPoint(id="mep_kitchen_socket", system="power", label="厨房专用插座", position=kitchen_socket, elevation_mm=1200, point_kind="socket", circuit_id="E-KITCHEN-01", knowledge_refs=["CN.ELECTRIC.CIRCUIT.KITCHEN"]),
        MepPoint(id="mep_media", system="weak_current", label="弱电 / 电视", position=media, elevation_mm=300, point_kind="data_outlet", circuit_id="ELV-LIVING-01"),
        MepPoint(id="mep_manifold", system="cold_water", label="给水分水器", position=manifold, elevation_mm=500, point_kind="manifold", knowledge_refs=["PRACTICE.WATER.MANIFOLD"]),
        MepPoint(id="mep_heater", system="hot_water", label="热水器 / 热源建议位", position=heater, elevation_mm=1500, point_kind="heat_source", knowledge_refs=["PRACTICE.WATER.MANIFOLD"]),
        MepPoint(id="mep_sink_cold", system="cold_water", label="水槽冷水", position=kitchen, elevation_mm=450, point_kind="water_terminal", knowledge_refs=["PRACTICE.WATER.MANIFOLD"]),
        MepPoint(id="mep_sink_hot", system="hot_water", label="水槽热水", position=kitchen_hot, elevation_mm=450, point_kind="water_terminal", knowledge_refs=["PRACTICE.WATER.MANIFOLD"]),
        MepPoint(id="mep_floor_drain", system="drainage", label="地漏 DN50", position=bathroom, elevation_mm=0, point_kind="floor_drain", knowledge_refs=["CN.WATER.TRAP.SEAL", "CN.WATER.DRAIN.DN50.SLOPE"]),
        MepPoint(id="mep_riser", system="drainage", label="排水立管", position=riser, elevation_mm=0, point_kind="riser", knowledge_refs=["CN.WATER.DRAIN.DN50.SLOPE"]),
        MepPoint(id="mep_gas", system="gas", label="燃气点位", position=kitchen_gas, elevation_mm=900, point_kind="gas_terminal"),
    ]
    routes = [
        MepRoute(id="route_power", system="power", label="厨房独立回路 16A + RCD", points=[panel, _point(panel.x_mm, kitchen_socket.y_mm), kitchen_socket], route_kind="circuit", circuit_id="E-KITCHEN-01", knowledge_refs=["CN.ELECTRIC.CIRCUIT.KITCHEN"]),
        MepRoute(id="route_weak", system="weak_current", label="弱电独立走线", points=[_point(650, 950), _point(media.x_mm, 950), media], route_kind="circuit", circuit_id="ELV-LIVING-01", knowledge_refs=["PRACTICE.MEP.ROUTE_COORDINATION"]),
        MepRoute(id="route_cold_trunk", system="cold_water", label="冷水主干 DN20", points=[manifold, _point(bathroom.x_mm + 180, manifold.y_mm), _point(bathroom.x_mm + 180, kitchen.y_mm)], diameter_mm=20, route_kind="trunk", knowledge_refs=["PRACTICE.WATER.MANIFOLD"]),
        MepRoute(id="route_cold_branch", system="cold_water", label="水槽冷水支管", points=[_point(bathroom.x_mm + 180, kitchen.y_mm), kitchen], diameter_mm=20, route_kind="branch", knowledge_refs=["PRACTICE.WATER.MANIFOLD"]),
        MepRoute(id="route_hot_trunk", system="hot_water", label="热水主干 DN20", points=[heater, _point(bathroom.x_mm - 180, heater.y_mm), _point(bathroom.x_mm - 180, kitchen_hot.y_mm)], diameter_mm=20, route_kind="trunk", knowledge_refs=["PRACTICE.WATER.MANIFOLD"]),
        MepRoute(id="route_hot_branch", system="hot_water", label="水槽热水支管", points=[_point(bathroom.x_mm - 180, kitchen_hot.y_mm), kitchen_hot], diameter_mm=20, route_kind="branch", knowledge_refs=["PRACTICE.WATER.MANIFOLD"]),
        MepRoute(id="route_drain", system="drainage", label="排水 DN50 i=0.035", points=[bathroom, riser], diameter_mm=50, slope=0.035, route_kind="branch", knowledge_refs=["CN.WATER.DRAIN.DN50.SLOPE", "CN.WATER.TRAP.SEAL"]),
        MepRoute(id="route_gas", system="gas", label="燃气支管", points=[_point(width, kitchen_gas.y_mm), kitchen_gas], diameter_mm=20, route_kind="connection"),
    ]
    wall_height = max(2400, spec.project_context.floor_height_mm or 2800)
    render_assets = _apply_object_intents(
        _room_render_assets(rooms), spec, rooms, openings, width, height
    )
    ceiling_zones = _render_ceiling_zones(render_assets, wall_height)
    light_fixtures = _render_light_fixtures(
        MepPreview(points=points, routes=routes), ceiling_zones, wall_height
    )
    return ProjectPreview(
        project_id=spec.project_id,
        spec_version=spec.spec_version,
        width_mm=width,
        height_mm=height,
        construction=ConstructionPreview(rooms=rooms, walls=construction_walls, openings=openings),
        mep=MepPreview(points=points, routes=routes),
        render=RenderPreview(
            wall_height_mm=wall_height,
            rooms=rooms,
            assets=render_assets,
            camera_views=_camera_views(width, height, render_assets, construction_walls),
            ceiling_zones=ceiling_zones,
            light_fixtures=light_fixtures,
            floor_slabs=[RenderFloorSlab(width_mm=width, depth_mm=height)],
            material_ids=[str(item["id"]) for item in load_asset_catalog()["materials"]],
        ),
    )


def _build_cad_import_preview(
    spec: ProjectSpec,
    ingestion: CadIngestion,
    scene_ir: CadSceneIR,
) -> ProjectPreview:
    candidate_id = ingestion.confirmed_candidate_id
    candidate_meta = next(
        candidate for candidate in ingestion.candidates if candidate.id == candidate_id
    )
    candidate_scene = next(
        candidate for candidate in scene_ir.candidates if candidate.candidate_id == candidate_id
    )
    entities = [
        entity.model_copy(update={"category": "dimension"})
        if "dim" in entity.source_layer.casefold()
        else entity
        for entity in candidate_scene.entities
        if entity.category != "ignore" and not _is_nonprinting_cad_entity(entity)
    ]
    walls: list[PreviewLine] = []
    for entity in entities:
        # Structural beams and stair linework are not full-height partitions.
        # Keep their original 2D entities, but exclude them from the 3D wall mesh.
        if entity.category != "wall":
            continue
        for index in range(len(entity.points) - 1):
            start, end = entity.points[index], entity.points[index + 1]
            if start == end:
                continue
            walls.append(
                PreviewLine(
                    id=f"cad_wall_{len(walls) + 1}",
                    start=start,
                    end=end,
                    kind=entity.category,
                    width_mm=120,
                    renderable=_distance(start, end) >= 300,
                )
            )
            if len(walls) >= 1_800:
                break
        if len(walls) >= 1_800:
            break
    openings: list[PreviewOpening] = []
    for kind, maximum_width, cluster_gap in (
        ("door", 4_200, 80),
        ("window", 6_000, 50),
    ):
        source_entities = [entity for entity in entities if entity.category == kind]
        for group in _cluster_opening_entities(source_entities, gap_mm=cluster_gap):
            bounds = [_entity_bounds(entity) for entity in group]
            min_x = min(item[0] for item in bounds)
            min_y = min(item[1] for item in bounds)
            max_x = max(item[2] for item in bounds)
            max_y = max(item[3] for item in bounds)
            fallback_width = max(max_x - min_x, max_y - min_y)
            axis, recovered_host_wall_id, recovered_issues = _recover_opening_axis(
                group,
                walls,
                kind=kind,
                maximum_width_mm=maximum_width,
            )
            if axis is None:
                if not 300 <= fallback_width <= maximum_width:
                    continue
                source_position = _point(
                    round((min_x + max_x) / 2), round((min_y + max_y) / 2)
                )
                width, rotation_deg = fallback_width, 0
                host_wall_id = None
                validation_issues = recovered_issues
            else:
                source_position, width, rotation_deg = axis
                host_wall_id = recovered_host_wall_id
                validation_issues = recovered_issues

            knowledge_refs = ["CN.RES.DOOR.OPENING.MIN"] if kind == "door" else [
                "CN.RES.WINDOW.SILL.GUARD"
            ]
            minimum_width = (
                int(
                    knowledge_value(
                        "CN.RES.DOOR.OPENING.MIN", "bathroom_width_mm", 700
                    )
                )
                if kind == "door"
                else 300
            )
            dimension_failed = not minimum_width <= width <= maximum_width
            if dimension_failed:
                validation_issues.append(
                    f"洞口宽度 {width} mm 超出当前候选校核范围 {minimum_width}-{maximum_width} mm。"
                )
            height = spec.defaults.door_height_mm if kind == "door" else 1_420
            validation_issues.append(
                f"洞口高度 {height} mm 来自项目默认值，须与立面或门窗表复核。"
            )
            sill_height = None
            if kind == "window":
                sill_height = int(
                    knowledge_value(
                        "CN.RES.WINDOW.SILL.GUARD",
                        "candidate_sill_height_mm",
                        spec.defaults.window_sill_height_mm,
                    )
                )
                validation_issues.append(
                    f"窗台按知识库候选值 {sill_height} mm 建模，须按楼层、可踏面和防护复核。"
                )
            unresolved = host_wall_id is None or axis is None
            hard_geometry_issue = any(
                "未找到" in issue or "两侧未识别" in issue or "多个同等" in issue
                for issue in validation_issues
            )
            eligible = not unresolved and not dimension_failed and not hard_geometry_issue
            status = (
                "unresolved"
                if unresolved
                else "fail"
                if dimension_failed or hard_geometry_issue
                else "warning"
            )
            openings.append(
                PreviewOpening(
                    id=f"cad_opening_{len(openings) + 1}",
                    kind=kind,
                    position=source_position,
                    source_position=source_position,
                    width_mm=width,
                    height_mm=height,
                    rotation_deg=rotation_deg,
                    source_rotation_deg=rotation_deg,
                    host_wall_id=host_wall_id,
                    sill_height_mm=sill_height,
                    eligible_for_blender=eligible,
                    validation_status=status,
                    validation_issues=validation_issues,
                    knowledge_refs=knowledge_refs,
                    source_entity_ids=sorted(entity.id for entity in group),
                )
            )
    _validate_opening_conflicts(openings)
    wall_height = max(2400, spec.project_context.floor_height_mm or 2800)
    mep = _build_cad_mep_preview(
        spec,
        entities,
        max(1000, candidate_meta.width_mm),
        max(1000, candidate_meta.height_mm),
        wall_height,
    )
    preview_width = max(1000, candidate_meta.width_mm)
    preview_height = max(1000, candidate_meta.height_mm)
    render_assets = _apply_object_intents(
        _cad_render_assets(entities), spec, [], openings, preview_width, preview_height
    )
    staircases = _cad_staircases(entities, wall_height)
    camera_views = _camera_views(preview_width, preview_height, render_assets, walls)
    ceiling_zones = _render_ceiling_zones(render_assets, wall_height)
    light_fixtures = _render_light_fixtures(mep, ceiling_zones, wall_height)
    if staircases:
        stair = staircases[0]
        camera_views.insert(
            -1,
            RenderCameraView(
                id="camera_stair",
                label="双跑楼梯结构视角",
                position=Point3D(
                    x_mm=min(preview_width - 500, max(500, stair.center.x_mm + 3_600)),
                    y_mm=2_100,
                    z_mm=min(preview_height - 500, max(500, stair.center.y_mm - 3_600)),
                ),
                target=Point3D(
                    x_mm=stair.center.x_mm,
                    y_mm=round(stair.floor_height_mm * 0.48),
                    z_mm=stair.center.y_mm,
                ),
                lens_mm=30,
            ),
        )
    return ProjectPreview(
        project_id=spec.project_id,
        spec_version=spec.spec_version,
        width_mm=preview_width,
        height_mm=preview_height,
        construction=ConstructionPreview(
            rooms=[],
            walls=walls,
            openings=openings,
            source="cad_import",
            source_file_id=ingestion.file_id,
            cad_entities=entities,
        ),
        mep=mep,
        render=RenderPreview(
            wall_height_mm=wall_height,
            rooms=[],
            assets=render_assets,
            staircases=staircases,
            camera_views=camera_views,
            ceiling_zones=ceiling_zones,
            light_fixtures=light_fixtures,
            floor_slabs=[RenderFloorSlab(width_mm=preview_width, depth_mm=preview_height)],
            floor_zones=_render_floor_zones(render_assets, preview_width, preview_height),
            material_ids=[str(item["id"]) for item in load_asset_catalog()["materials"]],
        ),
    )
