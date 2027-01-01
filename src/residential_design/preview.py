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

# --- v0.4.0 clipping / clearance contract ---------------------------------
# The workbench builds several procedural parts that protrude beyond the
# nominal catalog box. Placement and the offline clipping audit
# (scripts/audit_clipping.py) share these numbers so a piece is never seated
# on its nominal box while its visible geometry sinks into a wall.
# WC tank lid: centred at +0.40·depth, 230 mm deep → back edge at depth/2 + 43
# for the 720 mm deep catalog pan; tank body alone is +28.
WC_TANK_BACK_OVERHANG_MM = 43
WC_WALL_GAP_MM = 60  # tank lid back stays 17 mm clear of the wall face
CABINET_WORKTOP_OVERHANG_RATIO = 0.01  # stone top depth × 1.02 → +1 % each side
AC_BACKPLATE_LOCAL_Z_MM = 0.34 * 210 + 15  # workbench backplate at +0.34·depth, 30 mm thick
DINING_CHAIR_INNER_MM = 80.0  # seat front edge beyond depth/2
DINING_CHAIR_OUTER_MM = 542.5  # backrest outer face beyond depth/2
DINING_CHAIR_HALF_WIDTH_MM = 220.0
DINING_SET_CLEARANCE_MM = 20
SIDE_TABLE_WIDTH_MM = 550
SIDE_TABLE_DEPTH_MM = 450
SIDE_TABLE_ROTATION_OFFSET_DEG = -8
SIDE_TABLE_SIDE_OFFSET_MM = 420  # + sofa width/2 along the sofa's local +x
SIDE_TABLE_FRONT_OFFSET_MM = -20  # + sofa depth/2 along the sofa's local +z
WINDOW_DEFAULT_SILL_MM = 900
WINDOW_BLOCK_CLEARANCE_MM = 100  # taller-than-sill furniture within 100 mm of a window wall
CEILING_ZONE_MIN_MM = 600


def _wb_rotate(offset_x_mm: float, offset_z_mm: float, angle_deg: float) -> tuple[float, float]:
    """Plan rotation matching the workbench (three.js ``rotation.y = +angle``)."""
    angle = math.radians(angle_deg % 360)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    return (
        offset_x_mm * cos_a + offset_z_mm * sin_a,
        -offset_x_mm * sin_a + offset_z_mm * cos_a,
    )


def _oriented_asset_polygon(asset: RenderAsset):
    """Oriented plan footprint (shapely Polygon) using the catalog rotation."""
    from shapely.geometry import Polygon

    half_w = asset.width_mm / 2.0
    half_d = asset.depth_mm / 2.0
    angle = math.radians(asset.rotation_deg % 360)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    corners = [(half_w, half_d), (-half_w, half_d), (-half_w, -half_d), (half_w, -half_d)]
    return Polygon(
        [
            (
                asset.position.x_mm + local_x * cos_a - local_y * sin_a,
                asset.position.y_mm + local_x * sin_a + local_y * cos_a,
            )
            for local_x, local_y in corners
        ]
    )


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
    low_x = math.ceil(min_x + margin_mm + half_w)
    high_x = math.floor(max_x - margin_mm - half_w)
    low_y = math.ceil(min_y + margin_mm + half_d)
    high_y = math.floor(max_y - margin_mm - half_d)
    if low_x > high_x or low_y > high_y:
        return None
    # Dense deterministic sweep (100 mm, then 50 mm) from the room centre
    # outwards. The old 600 mm coarse spiral could miss narrow but usable
    # pockets between the sofa group and the dining set in a 90 m² living room.
    for grid_step in (100, 50):
        candidates = [
            (x, y)
            for x in range(low_x, high_x + 1, grid_step)
            for y in range(low_y, high_y + 1, grid_step)
        ]
        candidates.sort(key=lambda item: ((item[0] - cx0) ** 2 + (item[1] - cy0) ** 2, item[0], item[1]))
        # First pass asks for 300 mm of lateral breathing room on each side so
        # the placed piece can still be nudged by a typical drag step without
        # hitting a neighbour; second pass accepts any collision-free spot.
        for extra_width in (600, 0):
            for x, y in candidates:
                if extra_width and x - half_w - extra_width / 2 < min_x + margin_mm - 1:
                    continue
                if extra_width and x + half_w + extra_width / 2 > max_x - margin_mm + 1:
                    continue
                probe = RenderAsset(
                    id="__probe__",
                    catalog_id="__probe__",
                    label="__probe__",
                    category="sofa",
                    position=_point(x, y),
                    width_mm=int(eff_w + extra_width),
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


def _ceiling_zone_aabb(
    center_x: float, center_y: float, width: float, depth: float, rotation_deg: float
) -> tuple[float, float, float, float]:
    angle = math.radians(rotation_deg % 360)
    cos_a, sin_a = abs(math.cos(angle)), abs(math.sin(angle))
    half_x = (width * cos_a + depth * sin_a) / 2.0
    half_y = (width * sin_a + depth * cos_a) / 2.0
    return (center_x - half_x, center_y - half_y, center_x + half_x, center_y + half_y)


def _fit_ceiling_zone(
    center_x: float,
    center_y: float,
    width: float,
    depth: float,
    rotation_deg: float,
    bounds: tuple[float, float, float, float],
) -> tuple[int, int] | None:
    """Shrink a dropped-ceiling panel so it stays inside the room's clear faces.

    The anchor (asset centre) is kept; the panel is scaled down uniformly when
    it would cross a wall. Returns ``None`` when the remaining bay is too small
    to carry a soffit at all.
    """
    left, right, bottom, top = bounds
    avail_x = min(center_x - left, right - center_x) - 1.0
    avail_y = min(center_y - bottom, top - center_y) - 1.0
    if avail_x <= 0 or avail_y <= 0:
        return None
    angle = math.radians(rotation_deg % 360)
    cos_a, sin_a = abs(math.cos(angle)), abs(math.sin(angle))
    half_x = (width * cos_a + depth * sin_a) / 2.0
    half_y = (width * sin_a + depth * cos_a) / 2.0
    if half_x <= 0 or half_y <= 0:
        return None
    factor = min(1.0, avail_x / half_x, avail_y / half_y)
    fitted_w = math.floor(width * factor)
    fitted_d = math.floor(depth * factor)
    if fitted_w < CEILING_ZONE_MIN_MM or fitted_d < CEILING_ZONE_MIN_MM:
        return None
    return fitted_w, fitted_d


def _zone_from_rect(
    template: RenderCeilingZone, rect: tuple[float, float, float, float] | None
) -> RenderCeilingZone | None:
    """Rebuild an orthogonal ceiling zone from its axis-aligned rectangle."""
    if rect is None:
        return None
    x0, y0, x1, y1 = rect
    span_x, span_y = x1 - x0, y1 - y0
    rotation = template.rotation_deg % 360
    if rotation in (90, 270):
        width, depth = span_y, span_x
    elif rotation == 0 or rotation == 180:
        width, depth = span_x, span_y
    else:
        return None
    width_mm, depth_mm = math.floor(width), math.floor(depth)
    if width_mm < CEILING_ZONE_MIN_MM or depth_mm < CEILING_ZONE_MIN_MM:
        return None
    return template.model_copy(
        update={
            "center": _point(round((x0 + x1) / 2.0), round((y0 + y1) / 2.0)),
            "width_mm": int(width_mm),
            "depth_mm": int(depth_mm),
        }
    )


def _trim_rect_to_clear(
    rect: tuple[float, float, float, float],
    other: tuple[float, float, float, float],
) -> tuple[float, float, float, float] | None:
    """Cut ``rect`` along the cheaper axis so it clears ``other`` by a 1 mm seam.

    The 1 mm seam survives the integer rounding of centre/size in
    :func:`_zone_from_rect`, so adjacent soffits never share a sub-mm sliver.
    """
    seam = 1.0
    overlap_w = min(rect[2], other[2]) - max(rect[0], other[0])
    overlap_h = min(rect[3], other[3]) - max(rect[1], other[1])
    if overlap_w <= 0.0 or overlap_h <= 0.0:
        return rect
    options: list[tuple[float, tuple[float, float, float, float]]] = []
    if (other[0] + other[2]) >= (rect[0] + rect[2]):
        candidate = (rect[0], rect[1], other[0] - seam, rect[3])
    else:
        candidate = (other[2] + seam, rect[1], rect[2], rect[3])
    if candidate[2] - candidate[0] >= CEILING_ZONE_MIN_MM:
        options.append((overlap_w, candidate))
    if (other[1] + other[3]) >= (rect[1] + rect[3]):
        candidate = (rect[0], rect[1], rect[2], other[1] - seam)
    else:
        candidate = (rect[0], other[3] + seam, rect[2], rect[3])
    if candidate[3] - candidate[1] >= CEILING_ZONE_MIN_MM:
        options.append((overlap_h, candidate))
    if not options:
        return None
    options.sort(key=lambda item: (item[0], item[1]))
    return options[0][1]


def _zone_rect(zone: RenderCeilingZone) -> tuple[float, float, float, float]:
    return _ceiling_zone_aabb(
        float(zone.center.x_mm), float(zone.center.y_mm), zone.width_mm, zone.depth_mm, zone.rotation_deg
    )


def _resolve_ceiling_overlap(
    candidate: RenderCeilingZone, accepted: list[RenderCeilingZone]
) -> RenderCeilingZone | None:
    """Make dropped-ceiling panels disjoint; pendant-anchored dining panels keep their centre."""
    current: RenderCeilingZone | None = candidate
    for _ in range(len(accepted) + 2):
        if current is None:
            return None
        rect = _zone_rect(current)
        conflict = next(
            (zone for zone in accepted if _rect_overlap_area(rect, _zone_rect(zone)) > 0.0),
            None,
        )
        if conflict is None:
            return current
        if "餐" in current.label and "餐" not in conflict.label:
            trimmed = _trim_rect_to_clear(_zone_rect(conflict), rect)
            replacement = _zone_from_rect(conflict, trimmed)
            if replacement is not None:
                accepted[accepted.index(conflict)] = replacement
                continue
        trimmed = _trim_rect_to_clear(rect, _zone_rect(conflict))
        current = _zone_from_rect(current, trimmed)
    return current


def _render_ceiling_zones(
    assets: list[RenderAsset],
    wall_height_mm: int,
    rooms: list[PreviewRoom] | None = None,
    walls: list[PreviewLine] | None = None,
) -> list[RenderCeilingZone]:
    """Dropped-ceiling panels above the main pieces.

    When the room geometry is supplied, every panel is clipped to the room's
    clear faces (no soffit may run into a wall or out of the building) and
    overlapping panels are trimmed deterministically so no two boxes occupy the
    same ceiling layer.
    """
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
    rooms_by_name = {room.name: room for room in rooms or []}
    for asset in preferred:
        if len(zones) >= 6:
            break
        if any(_distance(asset.position, zone.center) < 2600 for zone in zones):
            continue
        width, depth = category_sizes.get(asset.category, (3600, 3000))
        center_x, center_y = float(asset.position.x_mm), float(asset.position.y_mm)
        room = rooms_by_name.get(asset.room_name or "")
        if room is not None:
            left, right, bottom, top = _room_clear_faces(room, walls or [])
            fitted = _fit_ceiling_zone(center_x, center_y, width, depth, asset.rotation_deg, (left, right, bottom, top))
            if fitted is None:
                continue
            width, depth = fitted
        candidate = RenderCeilingZone(
            id=f"ceiling_{asset.id}",
            label=f"{asset.label}上方吊顶",
            center=_point(round(center_x), round(center_y)),
            width_mm=int(width),
            depth_mm=int(depth),
            elevation_mm=wall_height_mm,
            drop_mm=120,
            rotation_deg=asset.rotation_deg,
        )
        resolved = _resolve_ceiling_overlap(candidate, zones)
        if resolved is not None:
            zones.append(resolved)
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


FURNITURE_WALL_GAP_MM = 20
FURNITURE_SLIDE_STEP_MM = 50


def _room_clear_faces(
    room: PreviewRoom, walls: list[PreviewLine]
) -> tuple[float, float, float, float]:
    """Inner wall faces of an orthogonal room: (left, right, bottom, top) in mm."""
    xs = [point.x_mm for point in room.boundary]
    ys = [point.y_mm for point in room.boundary]
    min_x, max_x, min_y, max_y = min(xs), max(xs), min(ys), max(ys)
    left = right = bottom = top = 0.0
    for wall in walls:
        if not wall.renderable:
            continue
        half = wall.width_mm / 2.0
        if wall.start.x_mm == wall.end.x_mm:
            x = wall.start.x_mm
            low, high = sorted((wall.start.y_mm, wall.end.y_mm))
            if min(high, max_y) - max(low, min_y) > 1:
                if abs(x - min_x) <= 1:
                    left = max(left, half)
                if abs(x - max_x) <= 1:
                    right = max(right, half)
        elif wall.start.y_mm == wall.end.y_mm:
            y = wall.start.y_mm
            low, high = sorted((wall.start.x_mm, wall.end.x_mm))
            if min(high, max_x) - max(low, min_x) > 1:
                if abs(y - min_y) <= 1:
                    bottom = max(bottom, half)
                if abs(y - max_y) <= 1:
                    top = max(top, half)
    return (min_x + left, max_x - right, min_y + bottom, max_y - top)


def _wall_solid_bounds(walls: list[PreviewLine]) -> list[tuple[str, tuple[float, float, float, float]]]:
    bounds: list[tuple[str, tuple[float, float, float, float]]] = []
    for wall in walls:
        if not wall.renderable:
            continue
        polygon = _wall_render_polygon(
            wall.start,
            wall.end,
            wall.width_mm,
            wall.trim_start_mm,
            wall.trim_end_mm,
        )
        if polygon is not None and polygon.area > 0:
            bounds.append((wall.id, polygon.bounds))
    return bounds


def _door_approach_zones(
    openings: list[PreviewOpening], walls: list[PreviewLine]
) -> list[tuple[str, int, tuple[float, float, float, float]]]:
    """Door swing / approach squares on both sides of every hosted door.

    Mirrors the QA clearance definition: opening width × one leaf depth from
    the wall face. Bounds are axis-aligned because generated layouts are
    orthogonal; the polygon itself is kept exact for future non-orthogonal use.
    """
    from shapely.geometry import Polygon

    walls_by_id = {wall.id: wall for wall in walls}
    zones: list[tuple[str, int, tuple[float, float, float, float]]] = []
    for opening in openings:
        if opening.kind != "door":
            continue
        host = walls_by_id.get(opening.host_wall_id or "")
        if host is None:
            continue
        dx = host.end.x_mm - host.start.x_mm
        dy = host.end.y_mm - host.start.y_mm
        length = math.hypot(dx, dy)
        if length <= 0:
            continue
        ux, uy = dx / length, dy / length
        nx, ny = -uy, ux
        centre = (opening.position.x_mm - host.start.x_mm) * ux + (
            opening.position.y_mm - host.start.y_mm
        ) * uy
        width = float(opening.width_mm)
        half_thickness = host.width_mm / 2.0
        low, high = centre - width / 2.0, centre + width / 2.0
        for side in (1, -1):
            inner = side * half_thickness
            outer = side * (half_thickness + width)
            corners = [
                (
                    host.start.x_mm + ux * along + nx * across,
                    host.start.y_mm + uy * along + ny * across,
                )
                for along, across in ((low, inner), (high, inner), (high, outer), (low, outer))
            ]
            polygon = Polygon(corners)
            if polygon.is_valid and polygon.area > 0:
                zones.append((opening.id, side, polygon.bounds))
    return zones


def _rect_overlap_area(
    first: tuple[float, float, float, float], second: tuple[float, float, float, float]
) -> float:
    width = min(first[2], second[2]) - max(first[0], second[0])
    depth = min(first[3], second[3]) - max(first[1], second[1])
    return width * depth if width > 0 and depth > 0 else 0.0


def _asset_axis_box(asset: RenderAsset) -> tuple[float, float, float, float]:
    angle = math.radians(asset.rotation_deg % 360)
    cos_a, sin_a = abs(math.cos(angle)), abs(math.sin(angle))
    half_x = (asset.width_mm * cos_a + asset.depth_mm * sin_a) / 2.0
    half_y = (asset.width_mm * sin_a + asset.depth_mm * cos_a) / 2.0
    return (
        asset.position.x_mm - half_x,
        asset.position.y_mm - half_y,
        asset.position.x_mm + half_x,
        asset.position.y_mm + half_y,
    )


def _placement_is_clear(
    asset: RenderAsset,
    wall_bounds: list[tuple[str, tuple[float, float, float, float]]],
    door_zones: list[tuple[str, int, tuple[float, float, float, float]]],
    existing: list[RenderAsset],
) -> bool:
    box = _asset_axis_box(asset)
    for _, wall_box in wall_bounds:
        if _rect_overlap_area(box, wall_box) > 1.0:
            return False
    for _, _, zone_box in door_zones:
        if _rect_overlap_area(box, zone_box) > 1.0:
            return False
    return find_asset_conflict(existing, asset) is None


def _slide_positions(low: float, high: float, step: int, from_high: bool = False) -> list[int]:
    if low > high + 1e-6:
        return []
    low_int, high_int = math.ceil(low), math.floor(high)
    if low_int > high_int:
        return []
    if from_high:
        return list(range(high_int, low_int - 1, -step))
    centre = (low_int + high_int) // 2
    positions = [centre]
    distance = step
    while centre + distance <= high_int or centre - distance >= low_int:
        if centre + distance <= high_int:
            positions.append(centre + distance)
        if centre - distance >= low_int:
            positions.append(centre - distance)
        distance += step
    return positions


def _wall_slot_positions(
    faces: tuple[float, float, float, float],
    width_mm: int,
    depth_mm: int,
    rotation_deg: int,
    wall: str,
    *,
    gap_mm: int = FURNITURE_WALL_GAP_MM,
    step_mm: int = FURNITURE_SLIDE_STEP_MM,
    from_high: bool = False,
) -> list[tuple[int, int]]:
    left, right, bottom, top = faces
    angle = math.radians(rotation_deg % 360)
    cos_a, sin_a = abs(math.cos(angle)), abs(math.sin(angle))
    half_x = (width_mm * cos_a + depth_mm * sin_a) / 2.0
    half_y = (width_mm * sin_a + depth_mm * cos_a) / 2.0
    if wall in ("north", "south"):
        positions = _slide_positions(
            left + gap_mm + half_x, right - gap_mm - half_x, step_mm, from_high
        )
        y = bottom + gap_mm + half_y if wall == "north" else top - gap_mm - half_y
        return [(x, round(y)) for x in positions]
    positions = _slide_positions(
        bottom + gap_mm + half_y, top - gap_mm - half_y, step_mm, from_high
    )
    x = left + gap_mm + half_x if wall == "west" else right - gap_mm - half_x
    return [(round(x), y) for y in positions]


def side_table_plan_box(sofa: RenderAsset) -> tuple[float, float, float, float]:
    """Plan AABB of the workbench side table that stands beside ``sofa``.

    Mirrors ``addSideTableVignette``: local offset (width/2 + 420, depth/2 − 20),
    rotated with the sofa, table yaw = sofa yaw − 8°, 550 × 450 mm top.
    """
    offset_x, offset_y = _wb_rotate(
        sofa.width_mm / 2.0 + SIDE_TABLE_SIDE_OFFSET_MM,
        sofa.depth_mm / 2.0 + SIDE_TABLE_FRONT_OFFSET_MM,
        sofa.rotation_deg,
    )
    center_x = sofa.position.x_mm + offset_x
    center_y = sofa.position.y_mm + offset_y
    return _ceiling_zone_aabb(
        center_x,
        center_y,
        SIDE_TABLE_WIDTH_MM,
        SIDE_TABLE_DEPTH_MM,
        sofa.rotation_deg + SIDE_TABLE_ROTATION_OFFSET_DEG,
    )


def dining_chair_boxes(table: RenderAsset) -> list[tuple[float, float, float, float]]:
    """Plan AABBs of the six procedural chairs the workbench builds around a dining table.

    Workbench geometry: chairs at local x ∈ {-0.30w, 0, +0.30w}, local
    z = ±(depth/2 + 300 mm); the backrest reaches depth/2 + 542.5 mm and the
    seat is 440–500 mm wide. For 90° table rotations each AABB is exact.
    """
    chair_w = max(440.0, min(500.0, table.width_mm * 0.20))
    boxes: list[tuple[float, float, float, float]] = []
    for index in (-1, 0, 1):
        along = index * table.width_mm * 0.30
        for side in (-1, 1):
            z_inner = side * (table.depth_mm / 2.0 + DINING_CHAIR_INNER_MM)
            z_outer = side * (table.depth_mm / 2.0 + DINING_CHAIR_OUTER_MM)
            corners = [
                _wb_rotate(along + dx, z_local, table.rotation_deg)
                for dx in (-chair_w / 2.0, chair_w / 2.0)
                for z_local in (z_inner, z_outer)
            ]
            xs = [table.position.x_mm + corner[0] for corner in corners]
            ys = [table.position.y_mm + corner[1] for corner in corners]
            boxes.append((min(xs), min(ys), max(xs), max(ys)))
    return boxes


def _rect_is_clear_of(
    rect: tuple[float, float, float, float],
    wall_bounds: list[tuple[str, tuple[float, float, float, float]]],
    door_zones: list[tuple[str, int, tuple[float, float, float, float]]],
    *,
    clearance_mm: float = 0.0,
) -> bool:
    padded = (
        rect[0] - clearance_mm,
        rect[1] - clearance_mm,
        rect[2] + clearance_mm,
        rect[3] + clearance_mm,
    )
    for _, wall_box in wall_bounds:
        if _rect_overlap_area(padded, wall_box) > 1.0:
            return False
    return all(_rect_overlap_area(padded, zone_box) <= 1.0 for _, _, zone_box in door_zones)


def _dining_set_is_clear(
    table: RenderAsset,
    wall_bounds: list[tuple[str, tuple[float, float, float, float]]],
    door_zones: list[tuple[str, int, tuple[float, float, float, float]]],
) -> bool:
    """Table plus its six pulled-out chairs must clear wall solids and door swing zones."""
    boxes = [_asset_axis_box(table), *dining_chair_boxes(table)]
    return all(
        _rect_is_clear_of(item, wall_bounds, door_zones, clearance_mm=DINING_SET_CLEARANCE_MM)
        for item in boxes
    )


def _window_prism_bounds(opening: PreviewOpening, host: PreviewLine) -> tuple[float, float, float, float]:
    dx = host.end.x_mm - host.start.x_mm
    dy = host.end.y_mm - host.start.y_mm
    length = math.hypot(dx, dy)
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    half_t = host.width_mm / 2.0 + WINDOW_BLOCK_CLEARANCE_MM
    centre = (opening.position.x_mm - host.start.x_mm) * ux + (
        opening.position.y_mm - host.start.y_mm
    ) * uy
    low, high = centre - opening.width_mm / 2.0, centre + opening.width_mm / 2.0
    xs: list[float] = []
    ys: list[float] = []
    for along, across in ((low, -half_t), (high, -half_t), (high, half_t), (low, half_t)):
        xs.append(host.start.x_mm + ux * along + nx * across)
        ys.append(host.start.y_mm + uy * along + ny * across)
    return (min(xs), min(ys), max(xs), max(ys))


def asset_blocks_window(
    asset: RenderAsset, openings: list[PreviewOpening], walls: list[PreviewLine]
) -> bool:
    """True when a floor piece stands in a window's reveal zone and rises above the sill."""
    walls_by_id = {wall.id: wall for wall in walls}
    footprint = _oriented_asset_polygon(asset)
    for opening in openings:
        if opening.kind != "window" or not opening.eligible_for_blender:
            continue
        host = walls_by_id.get(opening.host_wall_id or "")
        if host is None:
            continue
        sill = (
            opening.sill_height_mm
            if opening.sill_height_mm is not None
            else WINDOW_DEFAULT_SILL_MM
        )
        if asset.height_mm <= sill + 1:
            continue
        from shapely.geometry import box as shapely_box

        prism = shapely_box(*_window_prism_bounds(opening, host))
        if footprint.intersection(prism).area > 1.0:
            return True
    return False


def _bed_candidate(
    template: RenderAsset,
    rotation_deg: int,
    min_x: int,
    max_x: int,
    min_y: int,
    max_y: int,
    gap_mm: int,
) -> RenderAsset:
    """Headboard against a wall: rot 0 top, 90 right, 180 bottom, 270 left."""
    bed = template.model_copy(update={"rotation_deg": rotation_deg})
    if rotation_deg == 0:
        position = _point((min_x + max_x) // 2, max_y - bed.depth_mm // 2 - 120)
    elif rotation_deg == 90:
        position = _point(max_x - bed.depth_mm // 2 - 120, (min_y + max_y) // 2)
    elif rotation_deg == 180:
        position = _point((min_x + max_x) // 2, min_y + bed.depth_mm // 2 + 120)
    else:
        position = _point(min_x + bed.depth_mm // 2 + 120, (min_y + max_y) // 2)
    return bed.model_copy(update={"position": position})


def _room_render_assets(
    rooms: list[PreviewRoom],
    walls: list[PreviewLine] | None = None,
    openings: list[PreviewOpening] | None = None,
) -> list[RenderAsset]:
    """Furnish generated rooms while respecting wall solids and door approach zones.

    Wall-backed pieces are offset from the inner wall face by half the wall
    thickness plus a small shadow gap; pieces that would block a door swing are
    slid along their wall (or moved to another wall) deterministically.
    """
    walls = walls or []
    openings = openings or []
    wall_bounds = _wall_solid_bounds(walls)
    door_zones = _door_approach_zones(openings, walls)
    gap = FURNITURE_WALL_GAP_MM
    assets: list[RenderAsset] = []
    for room in rooms:
        xs = [point.x_mm for point in room.boundary]
        ys = [point.y_mm for point in room.boundary]
        min_x, max_x, min_y, max_y = min(xs), max(xs), min(ys), max(ys)
        width, depth = max_x - min_x, max_y - min_y
        left, right, bottom, top = _room_clear_faces(room, walls)
        if room.type == "living_room":
            # Media wall = the far (+y) side. Sofa sits on the seating axis;
            # its back is pushed clear of the north wall and the entry-door
            # approach square, and it slides toward the TV if the viewing
            # distance would exceed the comfortable 4.5 m.
            # The workbench stands a 550×450 side table at the sofa's local +x
            # (sofa width/2 + 420 mm, yaw − 8°). With the 180° media-wall sofa
            # that lands on the −x side, so the sofa must leave room for the
            # rotated table (AABB half-width ≈ 303.6 mm) plus the shadow gap.
            sofa_template = _catalog_asset(
                "sofa_3seat_modern",
                instance_id=f"asset_{room.id}_sofa",
                position=_point(0, 0),
                rotation_deg=180,
                room_name=room.name,
            )
            table_half_x = _ceiling_zone_aabb(
                0.0, 0.0, SIDE_TABLE_WIDTH_MM, SIDE_TABLE_DEPTH_MM, 180 + SIDE_TABLE_ROTATION_OFFSET_DEG
            )[2]
            side_table_reach = sofa_template.width_mm / 2.0 + SIDE_TABLE_SIDE_OFFSET_MM + table_half_x
            living_x = max(min_x + round(width * 0.34), math.ceil(left + gap + side_table_reach))
            knee_mm = 400
            tv_cabinet = _catalog_asset(
                "tv_cabinet_1800",
                instance_id=f"asset_{room.id}_tvcabinet",
                position=_point(living_x, round(top - gap - 190)),
                room_name=room.name,
            )
            tv_cabinet.position = _point(
                living_x, round(top - gap - tv_cabinet.depth_mm / 2)
            )
            tv = _catalog_asset(
                "tv_wall_65",
                instance_id=f"asset_{room.id}_tv",
                position=_point(living_x, round(top - 5 - 45)),
                room_name=room.name,
            )
            tv.position = _point(living_x, round(top - 5 - tv.depth_mm / 2))
            ac = _catalog_asset(
                "ac_wall_mounted",
                instance_id=f"asset_{room.id}_ac",
                position=_point(0, 0),
                rotation_deg=180,
                room_name=room.name,
            )
            ac.position = _point(
                round(left + gap + ac.width_mm / 2),
                round(bottom + 0.34 * ac.depth_mm + 15),
            )
            sofa_template = sofa_template.model_copy(update={"position": _point(living_x, 0)})
            half_y = sofa_template.depth_mm / 2.0
            sofa_max_y = top - gap - half_y
            sofa_y = max(min_y + round(depth * 0.28), round(bottom + gap + half_y))

            sofa = None
            for cand_y in range(int(sofa_y), int(sofa_max_y) + 1, 20):
                candidate = sofa_template.model_copy(
                    update={"position": _point(living_x, cand_y)}
                )
                if _placement_is_clear(candidate, wall_bounds, door_zones, []) and _rect_is_clear_of(
                    side_table_plan_box(candidate), wall_bounds, door_zones
                ):
                    sofa = candidate
                    break
            if sofa is None:
                sofa = sofa_template.model_copy(
                    update={"position": _point(living_x, int(sofa_y))}
                )
            coffee_template = _catalog_asset(
                "coffee_table_stone",
                instance_id=f"asset_{room.id}_coffee",
                position=_point(living_x, 0),
                room_name=room.name,
            )
            coffee_y = (
                sofa.position.y_mm
                + round(sofa.depth_mm / 2.0 + coffee_template.depth_mm / 2.0 + knee_mm)
            )
            coffee = _catalog_asset(
                "coffee_table_stone",
                instance_id=f"asset_{room.id}_coffee",
                position=_point(living_x, coffee_y),
                room_name=room.name,
            )
            seating = [sofa, coffee, tv_cabinet, tv, ac]
            dining = None
            preferred_dining = (
                (min_x + round(width * 0.80), min_y + round(depth * 0.50), 90),
                (min_x + round(width * 0.80), min_y + round(depth * 0.25), 0),
                (min_x + round(width * 0.15), max_y - round(depth * 0.15), 90),
            )
            offsets_x = [0] + [
                sign * FURNITURE_SLIDE_STEP_MM * step
                for step in range(1, 33)
                for sign in (-1, 1)
            ]
            offsets_y = [0] + [
                sign * FURNITURE_SLIDE_STEP_MM * step
                for step in range(1, 25)
                for sign in (-1, 1)
            ]
            for base_x, base_y, base_rotation in preferred_dining:
                if dining is not None:
                    break
                for dx in offsets_x:
                    if dining is not None:
                        break
                    for dy in offsets_y:
                        cand_x, cand_y = base_x + dx, base_y + dy
                        candidate = _catalog_asset(
                            "dining_table_6",
                            instance_id=f"asset_{room.id}_dining",
                            position=_point(cand_x, cand_y),
                            rotation_deg=base_rotation,
                            room_name=room.name,
                        )
                        box = _asset_axis_box(candidate)
                        if (
                            box[0] < left + gap
                            or box[2] > right - gap
                            or box[1] < bottom + gap
                            or box[3] > top - gap
                        ):
                            continue
                        if _placement_is_clear(candidate, wall_bounds, door_zones, seating) and _dining_set_is_clear(
                            candidate, wall_bounds, door_zones
                        ):
                            dining = candidate
                            break
            if dining is None:
                spot = first_free_placement(
                    seating,
                    width_mm=1800,
                    depth_mm=900,
                    room_bounds=(int(left), int(bottom), int(right), int(top)),
                    rotation_deg=90,
                    margin_mm=gap,
                    slack_mm=380,
                )
                if spot is not None:
                    candidate = _catalog_asset(
                        "dining_table_6",
                        instance_id=f"asset_{room.id}_dining",
                        position=spot,
                        rotation_deg=90,
                        room_name=room.name,
                    )
                    if _placement_is_clear(candidate, wall_bounds, door_zones, seating) and _dining_set_is_clear(
                        candidate, wall_bounds, door_zones
                    ):
                        dining = candidate
            if dining is not None:
                seating.append(dining)
            assets.extend(seating)
        elif room.type == "bedroom":
            # Headboard against a solid wall: rot 0 → +y wall, 90 → +x wall,
            # 180 → −y wall, 270 → −x wall. The aspect-preferred orientation is
            # tried first, then the others; a wall that hosts a window the bed
            # would cover above the sill is skipped so no headboard sits in a
            # window reveal.
            bed_template = _catalog_asset(
                "bed_queen_soft",
                instance_id=f"asset_{room.id}_bed",
                position=_point((min_x + max_x) // 2, (min_y + max_y) // 2),
                room_name=room.name,
            )
            preferred_rotation = 0 if depth >= width else 90
            rotations = [preferred_rotation] + [
                angle for angle in (0, 90, 180, 270) if angle != preferred_rotation
            ]
            bed = None
            for rotation in rotations:
                candidate = _bed_candidate(bed_template, rotation, min_x, max_x, min_y, max_y, gap)
                if not _placement_is_clear(candidate, wall_bounds, door_zones, []):
                    continue
                if asset_blocks_window(candidate, openings, walls):
                    continue
                bed = candidate
                break
            if bed is None:
                bed = _bed_candidate(
                    bed_template, preferred_rotation, min_x, max_x, min_y, max_y, gap
                )
            assets.append(bed)
        elif room.type == "kitchen":
            counter_template = _catalog_asset(
                "kitchen_base_1800",
                instance_id=f"asset_{room.id}_counter",
                position=_point(0, 0),
                room_name=room.name,
            )
            placed_counter = None
            for wall, rotation, from_high in (
                ("north", 180, False),
                ("east", 90, False),
                ("south", 0, False),
                ("west", 270, False),
            ):
                for x, y in _wall_slot_positions(
                    (left, right, bottom, top),
                    counter_template.width_mm,
                    counter_template.depth_mm,
                    rotation,
                    wall,
                    gap_mm=gap,
                    from_high=from_high,
                ):
                    candidate = _catalog_asset(
                        "kitchen_base_1800",
                        instance_id=f"asset_{room.id}_counter",
                        position=_point(x, y),
                        rotation_deg=rotation,
                        room_name=room.name,
                    )
                    if _placement_is_clear(candidate, wall_bounds, door_zones, assets):
                        placed_counter = candidate
                        break
                if placed_counter is not None:
                    break
            if placed_counter is None:
                placed_counter = _catalog_asset(
                    "kitchen_base_1800",
                    instance_id=f"asset_{room.id}_counter",
                    position=_point(round(left + gap + counter_template.depth_mm / 2), (min_y + max_y) // 2),
                    rotation_deg=270,
                    room_name=room.name,
                )
            assets.append(placed_counter)
        elif room.type == "bathroom":
            # Vanity backs onto the north wall when it fits; narrow three-bath
            # rooms shrink the cabinet to the clear bay width instead of
            # letting it sink into both side walls.
            clear_width = right - left
            vanity_width = max(
                300,
                min(900, int((clear_width - 2 * gap) // 10) * 10),
            )
            vanity_template = _catalog_asset(
                "bath_vanity_900",
                instance_id=f"asset_{room.id}_vanity",
                position=_point(0, 0),
                width_mm=vanity_width,
                room_name=room.name,
            )
            placed_vanity = None
            for wall, rotation, from_high in (
                ("north", 180, False),
                ("south", 0, False),
                ("east", 90, False),
                ("west", 270, False),
            ):
                for x, y in _wall_slot_positions(
                    (left, right, bottom, top),
                    vanity_template.width_mm,
                    vanity_template.depth_mm,
                    rotation,
                    wall,
                    gap_mm=gap,
                    from_high=from_high,
                ):
                    candidate = _catalog_asset(
                        "bath_vanity_900",
                        instance_id=f"asset_{room.id}_vanity",
                        position=_point(x, y),
                        rotation_deg=rotation,
                        width_mm=vanity_width,
                        room_name=room.name,
                    )
                    if _placement_is_clear(candidate, wall_bounds, door_zones, assets):
                        placed_vanity = candidate
                        break
                if placed_vanity is not None:
                    break
            if placed_vanity is None:
                placed_vanity = _catalog_asset(
                    "bath_vanity_900",
                    instance_id=f"asset_{room.id}_vanity",
                    position=_point(min_x + 450, round(bottom + gap + vanity_template.depth_mm / 2)),
                    rotation_deg=180,
                    width_mm=vanity_width,
                    room_name=room.name,
                )
            assets.append(placed_vanity)
            wc_template = _catalog_asset(
                "wc_one_piece",
                instance_id=f"asset_{room.id}_wc",
                position=_point(0, 0),
                room_name=room.name,
            )
            placed_wc = None
            for wall, rotation, from_high in (
                ("south", 0, True),
                ("east", 90, False),
                ("west", 270, False),
                ("north", 180, False),
            ):
                for x, y in _wall_slot_positions(
                    (left, right, bottom, top),
                    wc_template.width_mm,
                    wc_template.depth_mm,
                    rotation,
                    wall,
                    gap_mm=WC_WALL_GAP_MM,
                    from_high=from_high,
                ):
                    candidate = _catalog_asset(
                        "wc_one_piece",
                        instance_id=f"asset_{room.id}_wc",
                        position=_point(x, y),
                        rotation_deg=rotation,
                        room_name=room.name,
                    )
                    if _placement_is_clear(candidate, wall_bounds, door_zones, assets):
                        placed_wc = candidate
                        break
                if placed_wc is not None:
                    break
            if placed_wc is None:
                placed_wc = _catalog_asset(
                    "wc_one_piece",
                    instance_id=f"asset_{room.id}_wc",
                    position=_point(max_x - 450, round(top - WC_WALL_GAP_MM - wc_template.depth_mm / 2)),
                    rotation_deg=0,
                    room_name=room.name,
                )
            assets.append(placed_wc)
    return assets


def _room_bounds(room: PreviewRoom) -> tuple[int, int, int, int]:
    xs = [point.x_mm for point in room.boundary]
    ys = [point.y_mm for point in room.boundary]
    return min(xs), max(xs), min(ys), max(ys)


def _room_name_matches(requested: str, actual: str) -> bool:
    if not requested or not actual:
        return False
    if requested in actual or actual in requested:
        return True
    aliases = {
        "客厅": {"客餐厅", "起居室"},
        "餐厅": {"客餐厅", "餐区"},
        "卧室": {"主卧", "次卧", "客房"},
    }
    return actual in aliases.get(requested, set())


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
        if action == "remove":
            requested_id = str(parameters.get("asset_id") or "")
            if requested_id:
                # Agent operations address pieces by stable id: remove exactly
                # that piece instead of the first category match.
                target = next((asset for asset in result if asset.id == requested_id), None)
                if target is not None:
                    result.remove(target)
                continue
            candidates = [asset for asset in result if asset.category == category]
            requested_room = str(parameters.get("room_name") or intent.room_name or "")
            if requested_room:
                room_matches = [
                    asset
                    for asset in candidates
                    if asset.room_name and _room_name_matches(requested_room, asset.room_name)
                ]
                candidates = room_matches or candidates
            if candidates:
                result.remove(candidates[0])
            continue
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
                room_matches = [
                    asset
                    for asset in candidates
                    if asset.room_name and _room_name_matches(requested_room, asset.room_name)
                ]
                candidates = room_matches or candidates
            if not candidates:
                continue
            if len(candidates) > 1:
                # The user said "the sofa", not which sofa. Do not move an
                # arbitrary one; the assistant should ask for a target.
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
            room = next((item for item in rooms if requested_room and _room_name_matches(requested_room, item.name)), None)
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
        elif action == "add" and str(parameters.get("source")) == "agent_modeled":
            # Agent-authored parametric piece: rebuilt from the intent itself,
            # no catalog entry involved, any catalog-missing category.  The id
            # derives from the intent position, so every replay rebuilds the
            # same asset.
            result.append(
                RenderAsset(
                    id=f"asset_modeled_{intent_index:03d}",
                    catalog_id=f"agent:{parameters.get('model_kind', 'generic_appliance')}",
                    label=str(parameters.get("label") or "家具"),
                    category=str(parameters.get("category") or "appliance"),
                    position=_point(
                        _coerce_int(parameters.get("x_mm", 0), 0),
                        _coerce_int(parameters.get("y_mm", 0), 0),
                    ),
                    width_mm=max(40, _coerce_int(parameters.get("width_mm", 600), 600)),
                    depth_mm=max(40, _coerce_int(parameters.get("depth_mm", 600), 600)),
                    height_mm=max(40, _coerce_int(parameters.get("height_mm", 900), 900)),
                    rotation_deg=_coerce_int(parameters.get("rotation_deg", 0), 0) % 360,
                    material_id="mat_cabinet_white",
                    room_name=intent.room_name,
                    movable=True,
                    provenance="custom_match",
                    confidence=0.9,
                    custom_params={
                        "agent_model": str(parameters.get("model_kind", "generic_appliance")),
                        "under_clearance_mm": 0,
                    },
                )
            )
            continue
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
            room = next(
                (
                    item
                    for item in rooms
                    if intent.room_name and _room_name_matches(intent.room_name, item.name)
                ),
                None,
            )
            requested_depth = _coerce_int(parameters.get("depth_mm", 0) or 0, 0)
            placement = str(parameters.get("placement", ""))
            if room:
                min_x, max_x, min_y, max_y = _room_bounds(room)
                position = _point((min_x + max_x) // 2, (min_y + max_y) // 2)
                if "x_mm" not in parameters and "y_mm" not in parameters:
                    margin_x = max(250, requested_width // 2 + 100) if requested_width else 1_000
                    margin_y = max(250, requested_depth // 2 + 100) if requested_depth else 600
                    if placement in {"靠墙", "贴墙", "against_wall"}:
                        position = _point((min_x + max_x) // 2, min_y + margin_y)
                    elif placement in {"左侧", "left"}:
                        position = _point(min_x + margin_x, (min_y + max_y) // 2)
                    elif placement in {"右侧", "right"}:
                        position = _point(max_x - margin_x, (min_y + max_y) // 2)
                    elif placement in {"靠窗", "window"}:
                        window = min(
                            (opening for opening in openings if opening.kind == "window"),
                            key=lambda opening: _distance(opening.position, position),
                            default=None,
                        )
                        if window:
                            position = _point(window.position.x_mm, window.position.y_mm)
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
            default_rotation = 180 if placement in {"靠墙", "贴墙", "against_wall"} else 0
            for quantity_index in range(quantity):
                offset = _coerce_int(parameters.get("spacing_mm", 650), 650) * quantity_index
                instance = _catalog_asset(
                    identifier,
                    instance_id=(
                        f"asset_chat_{category}_{intent_index}_{quantity_index + 1}"
                    ),
                    position=_point(position.x_mm + offset, position.y_mm),
                    rotation_deg=_coerce_int(parameters.get("rotation_deg", default_rotation), default_rotation),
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


HUMAN_CAMERA_LENS_MM = 24
HUMAN_CAMERA_HEIGHT_MM = 1550
CAMERA_WALL_CLEARANCE_MM = 500
CAMERA_FURNITURE_CLEARANCE_MM = 450
CAMERA_FOREGROUND_RADIUS_MM = 900
CAMERA_CLUTTER_RADIUS_MM = 2200
CAMERA_PREFERRED_DISTANCE_MM = 4200
CAMERA_RADII_MM = (2600, 3000, 3400, 3800, 4200, 4600, 5000, 5400, 5800, 6200)
CAMERA_SENSOR_WIDTH_MM = 36.0


def _horizontal_fov_deg(lens_mm: int | float) -> float:
    """Horizontal field of view for a 36 mm sensor; shared by WebGL and Blender."""
    return math.degrees(2 * math.atan(CAMERA_SENSOR_WIDTH_MM / (2 * lens_mm)))


def _point_in_polygon(point: Point2D, boundary: list[Point2D]) -> bool:
    inside = False
    count = len(boundary)
    for index in range(count):
        first = boundary[index]
        second = boundary[(index + 1) % count]
        if (first.y_mm > point.y_mm) != (second.y_mm > point.y_mm):
            crossing_x = first.x_mm + (point.y_mm - first.y_mm) * (
                second.x_mm - first.x_mm
            ) / (second.y_mm - first.y_mm)
            if point.x_mm < crossing_x:
                inside = not inside
    return inside


def _point_to_box_distance(px: float, py: float, box: tuple[float, float, float, float]) -> float:
    min_x, min_y, max_x, max_y = box
    dx = max(min_x - px, 0.0, px - max_x)
    dy = max(min_y - py, 0.0, py - max_y)
    return math.hypot(dx, dy)


def _segment_box_entry_fraction(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    box: tuple[float, float, float, float],
) -> float | None:
    """Parameter t in [0, 1] where the segment first enters an axis-aligned box."""
    min_x, min_y, max_x, max_y = box
    dx, dy = x1 - x0, y1 - y0
    enter, leave = 0.0, 1.0
    for origin, delta, low, high in (
        (x0, dx, min_x, max_x),
        (y0, dy, min_y, max_y),
    ):
        if abs(delta) < 1e-9:
            if origin < low or origin > high:
                return None
            continue
        first = (low - origin) / delta
        second = (high - origin) / delta
        if first > second:
            first, second = second, first
        enter = max(enter, first)
        leave = min(leave, second)
        if enter > leave:
            return None
    return enter if enter <= 1.0 and leave >= 0.0 else None


def _is_dining_table(asset: RenderAsset) -> bool:
    catalog_id = str(asset.catalog_id).lower()
    label = str(asset.label)
    if "coffee" in catalog_id or "茶几" in label:
        return False
    return "dining" in catalog_id or "餐桌" in label or "餐" in (asset.room_name or "")


def _camera_anchor_sort_key(asset: RenderAsset) -> tuple:
    catalog_id = str(asset.catalog_id).lower()
    label = str(asset.label)
    if asset.category == "sofa":
        category_rank = 0
        specific = 0 if catalog_id == "sofa_case_modular_2800" else 1
        dining = False
    elif asset.category == "bed":
        category_rank = 1
        specific = (
            0
            if asset.room_name == "主卧" or catalog_id == "bed_case_master_2300"
            else 1
        )
        dining = False
    elif asset.category == "table":
        category_rank = 2
        dining = _is_dining_table(asset)
        if dining:
            specific = 0
        elif "coffee" in catalog_id or "茶几" in label:
            specific = 2
        else:
            specific = 1
    else:
        category_rank = 9
        specific = 1
        dining = False
    # Dining tables outrank coffee tables even when the coffee table was
    # user-selected: the "dining" camera must frame the dining area.
    return (
        asset.provenance != "user_selected" and not dining,
        category_rank,
        specific,
        asset.id,
    )


def _camera_room_for_asset(asset: RenderAsset, rooms: list[PreviewRoom] | None) -> PreviewRoom | None:
    if not rooms:
        return None
    if asset.room_name:
        for room in rooms:
            if room.name == asset.room_name and _point_in_polygon(asset.position, room.boundary):
                return room
    for room in rooms:
        if _point_in_polygon(asset.position, room.boundary):
            return room
    return None


def _camera_target_height(asset: RenderAsset) -> int:
    return max(1_000, min(1_250, round(asset.height_mm * 0.55 + 400)))


def _rotated_asset_box(
    asset: RenderAsset, half_width: float, half_depth: float
) -> tuple[float, float, float, float]:
    angle = math.radians(asset.rotation_deg % 360)
    cos_a, sin_a = abs(math.cos(angle)), abs(math.sin(angle))
    half_x = half_width * cos_a + half_depth * sin_a
    half_y = half_width * sin_a + half_depth * cos_a
    return (
        asset.position.x_mm - half_x,
        asset.position.y_mm - half_y,
        asset.position.x_mm + half_x,
        asset.position.y_mm + half_y,
    )


def _camera_obstacle_boxes(asset: RenderAsset) -> list[tuple[tuple[float, float, float, float], int]]:
    """Plan boxes that visually occupy space around an asset (incl. dining chairs)."""
    boxes: list[tuple[tuple[float, float, float, float], int]] = [
        (_rotated_asset_box(asset, asset.width_mm / 2.0, asset.depth_mm / 2.0), asset.height_mm)
    ]
    if "dining" in str(asset.catalog_id).lower():
        width, depth = asset.width_mm, asset.depth_mm
        chair_width = max(440, min(500, round(width * 0.20)))
        angle = math.radians(asset.rotation_deg % 360)
        cos_a, sin_a = math.cos(angle), math.sin(angle)
        for side in (-1, 1):
            for index in (-1, 0, 1):
                local_x = index * width * 0.30
                local_z = side * (depth / 2.0 + 300.0)
                center_x = asset.position.x_mm + local_x * cos_a - local_z * sin_a
                center_y = asset.position.y_mm + local_x * sin_a + local_z * cos_a
                half_w = chair_width * 0.95 / 2.0 + 20.0
                half_d = 260.0
                half_x = half_w * abs(cos_a) + half_d * abs(sin_a)
                half_y = half_w * abs(sin_a) + half_d * abs(cos_a)
                boxes.append(
                    (
                        (center_x - half_x, center_y - half_y, center_x + half_x, center_y + half_y),
                        900,
                    )
                )
    return boxes


def _box_in_view_cone(
    px: float,
    py: float,
    box: tuple[float, float, float, float],
    view_ux: float,
    view_uy: float,
    half_angle: float,
    radius: float,
) -> bool:
    nearest_x = min(max(px, box[0]), box[2])
    nearest_y = min(max(py, box[1]), box[3])
    xs = (box[0], (box[0] + box[2]) / 2.0, box[2], nearest_x)
    ys = (box[1], (box[1] + box[3]) / 2.0, box[3], nearest_y)
    points = [(qx, qy) for qx in xs for qy in ys]
    points.append((nearest_x, nearest_y))
    cos_limit = math.cos(half_angle)
    for qx, qy in points:
        dx, dy = qx - px, qy - py
        distance = math.hypot(dx, dy)
        if distance <= 1e-6:
            return True
        if distance <= radius and (dx * view_ux + dy * view_uy) / distance >= cos_limit:
            return True
    return False


def _near_wall_in_view_penalty(
    candidate: Point2D,
    view_ux: float,
    view_uy: float,
    half_fov: float,
    walls: list[PreviewLine],
    cutaway_radius_mm: float = 1_500.0,
) -> int:
    """Walls closer than the renderer cutaway radius that fall inside the frame.

    WebGL/Blender hide wall meshes within 1.5 m of the eye; if such a wall is
    visible in frame the background opens into a void. Penalise that.
    """
    cosine_limit = math.cos(half_fov)
    penalty = 0
    for wall in walls:
        if _point_to_segment_distance(candidate, wall) >= cutaway_radius_mm:
            continue
        for fraction in (0.0, 0.25, 0.5, 0.75, 1.0):
            qx = wall.start.x_mm + (wall.end.x_mm - wall.start.x_mm) * fraction
            qy = wall.start.y_mm + (wall.end.y_mm - wall.start.y_mm) * fraction
            dx, dy = qx - candidate.x_mm, qy - candidate.y_mm
            distance = math.hypot(dx, dy)
            if distance <= 1e-6 or (dx * view_ux + dy * view_uy) / distance >= cosine_limit:
                penalty += 1
                break
    return penalty


def _solve_human_camera(
    anchor: RenderAsset,
    width: int,
    height: int,
    assets: list[RenderAsset],
    walls: list[PreviewLine],
    rooms: list[PreviewRoom] | None,
    seed: int,
) -> tuple[Point2D, int]:
    """Pick an interior eye-level camera for `anchor`.

    Hard constraints: inside the plan, inside the anchor's room, at least
    CAMERA_WALL_CLEARANCE_MM from every wall face, and no wall between camera
    and target. Soft ranking avoids furniture in the near foreground and
    sightline occlusion, then prefers a 30° front diagonal at ~4.2 m (24 mm
    lens) with generous clearances. Falls back to the legacy wall-aware
    heuristic when no room polygon is available or nothing qualifies.
    """
    render_walls = [wall for wall in walls if wall.renderable]
    room = _camera_room_for_asset(anchor, rooms)
    target = anchor.position
    target_height = _camera_target_height(anchor)
    lens = HUMAN_CAMERA_LENS_MM
    half_fov = math.radians(_horizontal_fov_deg(lens) / 2.0)
    is_table = anchor.category == "table"
    base_angle = math.radians(-anchor.rotation_deg - 90)
    obstacles: list[tuple[tuple[float, float, float, float], int]] = []
    for other in assets:
        if other.id == anchor.id or not is_floor_asset(other):
            continue
        obstacles.extend(_camera_obstacle_boxes(other))
    best_score: tuple | None = None
    best_position: Point2D | None = None

    for radius in CAMERA_RADII_MM:
        for offset_step in range(72):
            offset_deg = -180 + offset_step * 5
            angle = base_angle + math.radians(offset_deg)
            px = round(target.x_mm + math.cos(angle) * radius)
            py = round(target.y_mm + math.sin(angle) * radius)
            if room is None and not (300 <= px <= width - 300 and 300 <= py <= height - 300):
                continue
            if not (0 <= px <= width and 0 <= py <= height):
                continue
            candidate = _point(px, py)
            if room is not None and not _point_in_polygon(candidate, room.boundary):
                continue
            wall_clearance = min(
                (
                    _point_to_segment_distance(candidate, wall) - wall.width_mm / 2.0
                    for wall in render_walls
                ),
                default=2_000.0,
            )
            if wall_clearance < CAMERA_WALL_CLEARANCE_MM:
                continue
            crossings = sum(
                1
                for wall in render_walls
                if _segments_intersect(candidate, target, wall.start, wall.end)
            )
            view_dx = target.x_mm - px
            view_dy = target.y_mm - py
            view_length = math.hypot(view_dx, view_dy)
            if view_length <= 0:
                continue
            view_ux, view_uy = view_dx / view_length, view_dy / view_length
            foreground = 0
            clutter = 0
            enclosure = _near_wall_in_view_penalty(
                candidate, view_ux, view_uy, half_fov, render_walls
            )
            occluded = 0
            min_furniture = 2_000.0
            for footprint, other_height in obstacles:
                box_distance = _point_to_box_distance(px, py, footprint)
                min_furniture = min(min_furniture, box_distance)
                if box_distance < CAMERA_FURNITURE_CLEARANCE_MM:
                    foreground += 1_000
                if other_height >= 600 and box_distance < CAMERA_FOREGROUND_RADIUS_MM and _box_in_view_cone(
                    px, py, footprint, view_ux, view_uy, half_fov, CAMERA_FOREGROUND_RADIUS_MM
                ):
                    foreground += 1
                if other_height >= 600 and box_distance < CAMERA_CLUTTER_RADIUS_MM and _box_in_view_cone(
                    px,
                    py,
                    footprint,
                    view_ux,
                    view_uy,
                    half_fov + math.radians(2.0),
                    CAMERA_CLUTTER_RADIUS_MM,
                ):
                    clutter += 1
                hit = _segment_box_entry_fraction(
                    px, py, target.x_mm, target.y_mm, footprint
                )
                if hit is not None and 0.02 < hit < 0.98:
                    ray_height = HUMAN_CAMERA_HEIGHT_MM + hit * (
                        target_height - HUMAN_CAMERA_HEIGHT_MM
                    )
                    if ray_height < other_height + 80:
                        occluded += 1
            absolute_offset = abs(offset_deg)
            alignment_penalty = 0.0 if is_table else abs(absolute_offset - 30.0)
            plan_margin = min(px, width - px, py, height - py)
            score = (
                foreground,
                occluded,
                clutter,
                enclosure,
                crossings,
                abs(radius - CAMERA_PREFERRED_DISTANCE_MM),
                round(alignment_penalty, 3),
                -round(min(wall_clearance, min_furniture, 1_200.0), 1),
                -round(plan_margin, 1),
                absolute_offset,
                radius,
                px,
                py,
            )
            if best_score is None or score < best_score:
                best_score = score
                best_position = candidate
    if best_position is None:
        best_position = _asset_camera_position(anchor, width, height, render_walls, seed)
    return best_position, target_height


def _camera_views(
    width: int,
    height: int,
    assets: list[RenderAsset],
    walls: list[PreviewLine],
    rooms: list[PreviewRoom] | None = None,
) -> list[RenderCameraView]:
    preferred = sorted(assets, key=_camera_anchor_sort_key)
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
        position, target_height = _solve_human_camera(
            asset, width, height, assets, walls, rooms, index
        )
        views.append(
            RenderCameraView(
                id=f"camera_human_{index + 1}",
                label=labels[index],
                position=Point3D(
                    x_mm=position.x_mm,
                    y_mm=HUMAN_CAMERA_HEIGHT_MM,
                    z_mm=position.y_mm,
                ),
                target=Point3D(
                    x_mm=asset.position.x_mm,
                    y_mm=target_height,
                    z_mm=asset.position.y_mm,
                ),
                lens_mm=HUMAN_CAMERA_LENS_MM,
                fov_deg=round(_horizontal_fov_deg(HUMAN_CAMERA_LENS_MM), 2),
            )
        )
    views.append(
        RenderCameraView(
            id="camera_overview",
            label="全屋鸟瞰",
            position=Point3D(x_mm=width // 2, y_mm=max(width, height), z_mm=-max(width, height) // 3),
            target=Point3D(x_mm=width // 2, y_mm=0, z_mm=height // 2),
            lens_mm=34,
            fov_deg=round(_horizontal_fov_deg(34), 2),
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
    """Generate a compact plan with a light well and split wet zone.

    The wet zone is split into shared / master bathrooms when two or more bathrooms are
    requested; the master bath sits next to the east bedroom. A narrow
    courtyard (light well) separates the living room from the kitchen so the plan
    has a real light/vent shaft instead of a blind interior bathroom.
    """
    split_x = max(900, round(width * 0.60))
    courtyard_x2 = max(split_x + 700, round(width * 0.71))
    split_y = max(1_500, round(height * 0.55))
    service_y = max(900, round(height * 0.34))
    rooms = [
        _rectangle("room_living", "客餐厅", "living_room", 0, 0, split_x, split_y),
        _rectangle(
            "room_kitchen",
            "厨房",
            "kitchen",
            split_x,
            0,
            width - split_x,
            service_y,
        ),
        _rectangle(
            "room_courtyard",
            "天井",
            "courtyard",
            split_x,
            service_y,
            courtyard_x2 - split_x,
            split_y - service_y,
        ),
    ]

    bath_count = max(0, min(4, bathroom_count))
    if bath_count:
        zone_width = width - courtyard_x2
        step = zone_width / bath_count
        for index in range(bath_count):
            x0 = round(courtyard_x2 + index * step)
            x1 = round(courtyard_x2 + (index + 1) * step)
            if bath_count == 1:
                name = "卫生间"
            elif index == 0:
                name = "公卫"
            elif index == bath_count - 1:
                name = "主卫"
            else:
                name = f"次卫{index + 1}"
            rooms.append(
                _rectangle(
                    f"room_bath_{index + 1}",
                    name,
                    "bathroom",
                    x0,
                    service_y,
                    max(700, x1 - x0),
                    split_y - service_y,
                )
            )
    else:
        rooms.append(
            _rectangle(
                "room_storage",
                "储藏",
                "other",
                courtyard_x2,
                service_y,
                width - courtyard_x2,
                split_y - service_y,
            )
        )

    rooms.extend(
        [
            _rectangle("room_bed_1", "次卧", "bedroom", 0, split_y, width // 2, height - split_y),
            _rectangle(
                "room_bed_2",
                "主卧",
                "bedroom",
                width // 2,
                split_y,
                width - width // 2,
                height - split_y,
            ),
        ]
    )
    return rooms


def _room_center(room: PreviewRoom) -> Point2D:
    xs = [point.x_mm for point in room.boundary]
    ys = [point.y_mm for point in room.boundary]
    return _point((min(xs) + max(xs)) // 2, (min(ys) + max(ys)) // 2)


def _room_edges(room: PreviewRoom) -> Iterable[tuple[Point2D, Point2D]]:
    points = room.boundary
    for index, start in enumerate(points):
        yield start, points[(index + 1) % len(points)]


EXTERIOR_WALL_THICKNESS_MM = 240
INTERIOR_WALL_THICKNESS_MM = 120
WALL_NODE_SNAP_MM = 25
MIN_RENDERABLE_WALL_LENGTH_MM = 40
WALL_KIND_EXTERIOR = "exterior"
WALL_KIND_INTERIOR = "partition"
WALL_RENDER_EXTENT_CONVENTION = (
    "render_start = start + u * trim_start_mm; render_end = end - u * trim_end_mm; "
    "u = (end - start) / |end - start|; positive trim pulls back to the node face, "
    "negative trim runs past the node to close an outside corner"
)


def _canonical_direction(dx: int, dy: int) -> tuple[int, int]:
    divisor = math.gcd(abs(dx), abs(dy)) or 1
    ux, uy = dx // divisor, dy // divisor
    if ux < 0 or (ux == 0 and uy < 0):
        ux, uy = -ux, -uy
    return ux, uy


def _point_from_line_parameter(ux: int, uy: int, offset: int, parameter: int) -> tuple[int, int]:
    norm = ux * ux + uy * uy
    return (
        round((ux * parameter - uy * offset) / norm),
        round((uy * parameter + ux * offset) / norm),
    )


def _room_polygon(room: PreviewRoom):
    from shapely.geometry import Polygon

    polygon = Polygon([(point.x_mm, point.y_mm) for point in room.boundary])
    if not polygon.is_valid:
        polygon = polygon.buffer(0)
    return polygon


def _legacy_piece_order(
    raw: list[tuple[Point2D, Point2D, int]], anchors: list[Point2D]
) -> list[tuple[tuple[int, int], tuple[int, int]]]:
    """Reproduce the historical wall numbering order for stable public ids."""
    order: list[tuple[tuple[int, int], tuple[int, int]]] = []
    for start, end, _ in raw:
        if start.y_mm == end.y_mm:
            low, high = sorted((start.x_mm, end.x_mm))
            cuts = sorted(
                {
                    point.x_mm
                    for point in anchors
                    if point.y_mm == start.y_mm and low <= point.x_mm <= high
                }
                | {low, high}
            )
            for index in range(len(cuts) - 1):
                if cuts[index] != cuts[index + 1]:
                    order.append(((cuts[index], start.y_mm), (cuts[index + 1], start.y_mm)))
        elif start.x_mm == end.x_mm:
            low, high = sorted((start.y_mm, end.y_mm))
            cuts = sorted(
                {
                    point.y_mm
                    for point in anchors
                    if point.x_mm == start.x_mm and low <= point.y_mm <= high
                }
                | {low, high}
            )
            for index in range(len(cuts) - 1):
                if cuts[index] != cuts[index + 1]:
                    order.append(((start.x_mm, cuts[index]), (start.x_mm, cuts[index + 1])))
        else:
            order.append(((start.x_mm, start.y_mm), (end.x_mm, end.y_mm)))
    return order


def _wall_render_polygon(
    start: Point2D,
    end: Point2D,
    thickness_mm: int,
    trim_start_mm: int = 0,
    trim_end_mm: int = 0,
):
    """Plan-view solid of one wall extruded around its (trimmed) centreline."""
    from shapely.geometry import Polygon

    dx = end.x_mm - start.x_mm
    dy = end.y_mm - start.y_mm
    length = math.hypot(dx, dy)
    if length <= 0:
        return None
    ux, uy = dx / length, dy / length
    render_start = (start.x_mm + ux * trim_start_mm, start.y_mm + uy * trim_start_mm)
    render_end = (end.x_mm - ux * trim_end_mm, end.y_mm - uy * trim_end_mm)
    rdx = render_end[0] - render_start[0]
    rdy = render_end[1] - render_start[1]
    render_length = math.hypot(rdx, rdy)
    if render_length <= 0:
        return None
    rx, ry = rdx / render_length, rdy / render_length
    half = thickness_mm / 2.0
    nx, ny = -ry * half, rx * half
    return Polygon(
        [
            (render_start[0] + nx, render_start[1] + ny),
            (render_start[0] - nx, render_start[1] - ny),
            (render_end[0] - nx, render_end[1] - ny),
            (render_end[0] + nx, render_end[1] + ny),
        ]
    )


def _wall_overlap_report(
    walls: list[PreviewLine], *, use_trim: bool
) -> tuple[list[tuple[str, str, float]], float]:
    """Pairwise volumetric conflicts between extruded wall solids (plan area > 1 mm²)."""
    solids: list[tuple[str, object]] = []
    for wall in walls:
        if not wall.renderable:
            continue
        polygon = _wall_render_polygon(
            wall.start,
            wall.end,
            wall.width_mm,
            wall.trim_start_mm if use_trim else 0,
            wall.trim_end_mm if use_trim else 0,
        )
        if polygon is not None and polygon.area > 0:
            solids.append((wall.id, polygon))
    conflicts: list[tuple[str, str, float]] = []
    total_area = 0.0
    for index, (first_id, first_polygon) in enumerate(solids):
        for second_id, second_polygon in solids[index + 1 :]:
            if not first_polygon.envelope.intersects(second_polygon.envelope):
                continue
            area = first_polygon.intersection(second_polygon).area
            if area > 1.0:
                conflicts.append((first_id, second_id, round(area, 1)))
                total_area += area
    return conflicts, round(total_area, 1)


def _collinear_overlap_pairs(walls: list[PreviewLine]) -> list[tuple[str, str]]:
    """Pairs of walls whose centreline intervals overlap on the same infinite line."""
    intervals: list[tuple[tuple[int, int, int], int, int, str]] = []
    for wall in walls:
        dx = wall.end.x_mm - wall.start.x_mm
        dy = wall.end.y_mm - wall.start.y_mm
        if dx == 0 and dy == 0:
            continue
        ux, uy = _canonical_direction(dx, dy)
        offset = ux * wall.start.y_mm - uy * wall.start.x_mm
        t0 = ux * wall.start.x_mm + uy * wall.start.y_mm
        t1 = ux * wall.end.x_mm + uy * wall.end.y_mm
        intervals.append(((ux, uy, offset), min(t0, t1), max(t0, t1), wall.id))
    pairs: list[tuple[str, str]] = []
    for index, (line_key, low, high, identifier) in enumerate(intervals):
        for other_key, other_low, other_high, other_id in intervals[index + 1 :]:
            if line_key != other_key:
                continue
            if min(high, other_high) - max(low, other_low) > 0:
                pairs.append((identifier, other_id))
    return pairs


def _junction_label(arms: list[dict]) -> str:
    groups: dict[tuple[float, float], int] = {}
    for arm in arms:
        groups[arm["axis"]] = groups.get(arm["axis"], 0) + 1
    counts = sorted(groups.values())
    if len(groups) == 1:
        return "straight" if counts == [2] else "dangling"
    if len(groups) == 2:
        if counts == [1, 1]:
            return "L"
        if counts == [1, 2]:
            return "T"
        if counts == [2, 2]:
            return "cross"
    return "multi"


def _solve_wall_trims(pieces: list[dict]) -> tuple[list[tuple[int, int]], dict[str, int]]:
    """Trim every wall arm at its junction so extruded solids never overlap.

    At each node one primary arm owns the corner: it runs through the node and,
    when the collinear continuation is thinner/absent, extends past the node to
    close the outside corner. Every other arm is pulled back to the primary
    wall's face. Collinear continuations of equal rank both run through.
    """
    nodes: dict[tuple[int, int], list[dict]] = {}
    for index, piece in enumerate(pieces):
        sx, sy = piece["start"]
        ex, ey = piece["end"]
        length = math.hypot(ex - sx, ey - sy)
        ux, uy = (ex - sx) / length, (ey - sy) / length
        piece["ux"], piece["uy"], piece["length"] = ux, uy, length
        base = {
            "idx": index,
            "thickness": piece["thickness"],
            "is_exterior": piece["exterior"],
            "length": length,
        }
        nodes.setdefault((sx, sy), []).append({**base, "end": "start", "ux": ux, "uy": uy})
        nodes.setdefault((ex, ey), []).append({**base, "end": "end", "ux": -ux, "uy": -uy})

    trims: list[list[int]] = [[0, 0] for _ in pieces]
    junction_counts: Counter[str] = Counter()

    for arms in nodes.values():
        for arm in arms:
            ax, ay = arm["ux"], arm["uy"]
            if ax < -1e-9 or (abs(ax) <= 1e-9 and ay < 0):
                ax, ay = -ax, -ay
            ax = 0.0 if abs(ax) < 1e-9 else round(ax, 9)
            ay = 0.0 if abs(ay) < 1e-9 else round(ay, 9)
            arm["axis"] = (ax, ay)
        label = _junction_label(arms)
        junction_counts[label] += 1
        if len(arms) < 2:
            continue
        orthogonal = all(arm["axis"] in {(1.0, 0.0), (0.0, 1.0)} for arm in arms)

        def priority(arm: dict) -> tuple[int, int, int, float, int]:
            return (
                1 if arm["is_exterior"] else 0,
                arm["thickness"],
                1 if arm["axis"] == (1.0, 0.0) else 0,
                arm["length"],
                -arm["idx"],
            )

        primary = max(arms, key=priority)
        opposite = None
        for arm in arms:
            if arm is primary or arm["axis"] != primary["axis"]:
                continue
            if arm["ux"] * primary["ux"] + arm["uy"] * primary["uy"] < 0:
                opposite = arm
        others = [arm for arm in arms if arm["axis"] != primary["axis"]]
        extension = 0.0
        if others:
            dominates = (
                opposite is None
                or (primary["is_exterior"] and not opposite["is_exterior"])
                or primary["thickness"] > opposite["thickness"]
            )
            if dominates:
                if orthogonal:
                    extension = max(arm["thickness"] / 2.0 for arm in others)
                else:
                    extension = max(
                        (arm["thickness"] / 2.0)
                        / max(1e-6, abs(primary["ux"] * arm["uy"] - primary["uy"] * arm["ux"]))
                        for arm in others
                    )

        def assign(arm: dict, value: float) -> None:
            trims[arm["idx"]][0 if arm["end"] == "start" else 1] = round(value)

        assign(primary, -extension)
        if opposite is not None:
            assign(opposite, extension)
        for arm in others:
            if orthogonal:
                value = primary["thickness"] / 2.0
            else:
                sine = max(1e-6, abs(primary["ux"] * arm["uy"] - primary["uy"] * arm["ux"]))
                value = primary["thickness"] / (2.0 * sine)
            assign(arm, value)

    return [(first, second) for first, second in trims], dict(junction_counts)


def _normalize_generated_walls(
    rooms: list[PreviewRoom],
) -> tuple[list[PreviewLine], dict, list[dict]]:
    """Deterministic wall topology normalisation for generated layouts.

    1. Snap room-boundary vertices to canonical nodes and drop duplicates.
    2. Classify every unique edge as exterior (on the outer contour of the
       room union) or interior partition.
    3. Merge collinear touching/overlapping edges of equal class into maximal
       continuous centreline runs.
    4. Split runs only at real junctions (L / T / cross), never at spurious
       collinear vertices, yielding one unambiguous host per wall segment.
    5. Solve junction trims so extruded wall solids butt instead of overlapping.
    """
    from shapely.geometry import Point as ShapelyPoint
    from shapely.ops import unary_union

    anchors: list[Point2D] = []

    def snap(point: Point2D) -> Point2D:
        for anchor in anchors:
            if (
                abs(anchor.x_mm - point.x_mm) <= WALL_NODE_SNAP_MM
                and abs(anchor.y_mm - point.y_mm) <= WALL_NODE_SNAP_MM
            ):
                return anchor
        anchors.append(point)
        return point

    raw: list[tuple[Point2D, Point2D, int]] = []
    for room_index, room in enumerate(rooms):
        for start, end in _room_edges(room):
            snapped_start = snap(start)
            snapped_end = snap(end)
            if snapped_start != snapped_end:
                raw.append((snapped_start, snapped_end, room_index))

    anchor_directions: dict[tuple[int, int], set[tuple[int, int]]] = {}
    unique_edges: dict[
        tuple[tuple[int, int], tuple[int, int]], tuple[Point2D, Point2D]
    ] = {}
    for start, end, _ in raw:
        a = (start.x_mm, start.y_mm)
        b = (end.x_mm, end.y_mm)
        direction = _canonical_direction(end.x_mm - start.x_mm, end.y_mm - start.y_mm)
        anchor_directions.setdefault(a, set()).add(direction)
        anchor_directions.setdefault(b, set()).add(direction)
        key = (a, b) if a <= b else (b, a)
        if key not in unique_edges:
            unique_edges[key] = (start, end)

    polygons = [_room_polygon(room) for room in rooms if len(room.boundary) >= 3]
    union = unary_union(polygons) if polygons else None
    union_boundary = union.boundary if union is not None and not union.is_empty else None

    # Split every infinite line at all of its endpoints first, then classify
    # each elementary interval. Classifying a whole raw edge would mislabel a
    # partially shared edge (e.g. an L-shaped pair of rooms).
    line_points: dict[tuple[int, int, int], set[int]] = {}
    for start, end in unique_edges.values():
        ux, uy = _canonical_direction(end.x_mm - start.x_mm, end.y_mm - start.y_mm)
        offset = ux * start.y_mm - uy * start.x_mm
        t0 = ux * start.x_mm + uy * start.y_mm
        t1 = ux * end.x_mm + uy * end.y_mm
        line_points.setdefault((ux, uy, offset), set()).update((t0, t1))

    # (ux, uy, offset, exterior) -> list of (t_low, t_high)
    grouped_intervals: dict[tuple[int, int, int, bool], list[tuple[int, int]]] = {}
    for (ux, uy, offset), parameters in line_points.items():
        ordered = sorted(parameters)
        norm = ux * ux + uy * uy
        for index in range(len(ordered) - 1):
            low, high = ordered[index], ordered[index + 1]
            if low == high:
                continue
            middle = (low + high) / 2.0
            mid_x = (ux * middle - uy * offset) / norm
            mid_y = (uy * middle + ux * offset) / norm
            exterior = False
            if union_boundary is not None:
                exterior = bool(union_boundary.distance(ShapelyPoint(mid_x, mid_y)) <= 1.0)
            grouped_intervals.setdefault((ux, uy, offset, exterior), []).append((low, high))

    runs: list[dict] = []
    for (ux, uy, offset, exterior), intervals in sorted(grouped_intervals.items()):
        intervals.sort()
        merged: list[list[int]] = []
        for low, high in intervals:
            if merged and low <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], high)
            else:
                merged.append([low, high])
        for low, high in merged:
            if low == high:
                continue
            runs.append(
                {
                    "ux": ux,
                    "uy": uy,
                    "offset": offset,
                    "t0": low,
                    "t1": high,
                    "exterior": exterior,
                    "thickness": EXTERIOR_WALL_THICKNESS_MM
                    if exterior
                    else INTERIOR_WALL_THICKNESS_MM,
                    "kind": WALL_KIND_EXTERIOR if exterior else WALL_KIND_INTERIOR,
                }
            )
    runs.sort(key=lambda run: (run["ux"], run["uy"], run["offset"], run["t0"]))
    for index, run in enumerate(runs, start=1):
        run["run_id"] = f"run_{index}"

    pieces: list[dict] = []
    for run in runs:
        ux, uy, offset = run["ux"], run["uy"], run["offset"]
        cuts = {run["t0"], run["t1"]}
        for (x, y), directions in anchor_directions.items():
            if ux * y - uy * x != offset:
                continue
            parameter = ux * x + uy * y
            if not run["t0"] < parameter < run["t1"]:
                continue
            if any(direction != (ux, uy) for direction in directions):
                cuts.add(parameter)
        ordered_cuts = sorted(cuts)
        for index in range(len(ordered_cuts) - 1):
            low, high = ordered_cuts[index], ordered_cuts[index + 1]
            if low == high:
                continue
            start_xy = _point_from_line_parameter(ux, uy, offset, low)
            end_xy = _point_from_line_parameter(ux, uy, offset, high)
            if start_xy == end_xy:
                continue
            pieces.append(
                {
                    "start": start_xy,
                    "end": end_xy,
                    "exterior": run["exterior"],
                    "thickness": run["thickness"],
                    "kind": run["kind"],
                    "run_id": run["run_id"],
                    "renderable": True,
                }
            )

    # Stable public ids: replay the historical traversal order where possible.
    lookup: dict[tuple[tuple[int, int], tuple[int, int]], dict] = {}
    for piece in pieces:
        a, b = piece["start"], piece["end"]
        lookup[(a, b) if a <= b else (b, a)] = piece
    assigned: list[dict] = []
    for a, b in _legacy_piece_order(raw, anchors):
        piece = lookup.get((a, b) if a <= b else (b, a))
        if piece is not None and "id" not in piece:
            piece["id"] = f"wall_{len(assigned) + 1}"
            assigned.append(piece)
    for piece in sorted(pieces, key=lambda item: (item["start"], item["end"])):
        if "id" not in piece:
            piece["id"] = f"wall_{len(assigned) + 1}"
            assigned.append(piece)
    pieces = assigned

    trims, junction_counts = _solve_wall_trims(pieces)
    for index, piece in enumerate(pieces):
        piece["trim_start"], piece["trim_end"] = trims[index]
        sx, sy = piece["start"]
        ex, ey = piece["end"]
        length = math.hypot(ex - sx, ey - sy)
        render_length = length - piece["trim_start"] - piece["trim_end"]
        if render_length < MIN_RENDERABLE_WALL_LENGTH_MM:
            piece["renderable"] = False

    walls = [
        PreviewLine(
            id=piece["id"],
            start=_point(*piece["start"]),
            end=_point(*piece["end"]),
            kind=piece["kind"],
            width_mm=piece["thickness"],
            renderable=piece["renderable"],
            is_exterior=piece["exterior"],
            thickness_mm=piece["thickness"],
            trim_start_mm=piece["trim_start"],
            trim_end_mm=piece["trim_end"],
            run_id=piece["run_id"],
        )
        for piece in pieces
    ]

    trimmed_conflicts, trimmed_area = _wall_overlap_report(walls, use_trim=True)
    untrimmed_conflicts, untrimmed_area = _wall_overlap_report(walls, use_trim=False)
    collinear_pairs = _collinear_overlap_pairs(walls)
    run_members: dict[str, list[str]] = {}
    for wall in walls:
        run_members.setdefault(str(wall.run_id), []).append(wall.id)
    continuous_runs = []
    for run in runs:
        members = run_members.get(run["run_id"], [])
        start_xy = _point_from_line_parameter(run["ux"], run["uy"], run["offset"], run["t0"])
        end_xy = _point_from_line_parameter(run["ux"], run["uy"], run["offset"], run["t1"])
        continuous_runs.append(
            {
                "run_id": run["run_id"],
                "kind": run["kind"],
                "is_exterior": run["exterior"],
                "thickness_mm": run["thickness"],
                "start": {"x_mm": start_xy[0], "y_mm": start_xy[1]},
                "end": {"x_mm": end_xy[0], "y_mm": end_xy[1]},
                "length_mm": round(math.hypot(end_xy[0] - start_xy[0], end_xy[1] - start_xy[1]), 1),
                "wall_ids": members,
                "segments": len(members),
            }
        )

    exterior_count = sum(1 for wall in walls if wall.is_exterior)
    audit = {
        "schema_version": 1,
        "source": "generated",
        "normalization_applied": True,
        "cad_facts_preserved": None,
        "walls_before": len(raw),
        "walls_after": len(walls),
        "deduplicated_edges": len(unique_edges),
        "merged_runs": len(runs),
        "merged_away_segments": len(raw) - len(walls),
        "duplicate_walls": len(walls) - len({(min(w.start.x_mm, w.end.x_mm), max(w.start.x_mm, w.end.x_mm), min(w.start.y_mm, w.end.y_mm), max(w.start.y_mm, w.end.y_mm)) for w in walls}) if False else 0,
        "zero_length_walls": sum(
            1 for wall in walls if wall.start.x_mm == wall.end.x_mm and wall.start.y_mm == wall.end.y_mm
        ),
        "collinear_overlap_pairs": len(collinear_pairs),
        "overlap_conflicts": len(trimmed_conflicts),
        "overlap_conflicts_after": len(trimmed_conflicts),
        "overlap_area_mm2": trimmed_area,
        "untrimmed_overlap_pairs": len(untrimmed_conflicts),
        "untrimmed_overlap_area_mm2": untrimmed_area,
        "exterior_walls": exterior_count,
        "interior_walls": len(walls) - exterior_count,
        "exterior_thickness_mm": EXTERIOR_WALL_THICKNESS_MM,
        "interior_thickness_mm": INTERIOR_WALL_THICKNESS_MM,
        "renderable_walls": sum(1 for wall in walls if wall.renderable),
        "suppressed_short_walls": [wall.id for wall in walls if not wall.renderable],
        "junction_count": sum(junction_counts.values()),
        "junction_types": {
            key: junction_counts.get(key, 0)
            for key in ("L", "T", "cross", "straight", "multi", "dangling")
        },
        "continuous_runs": continuous_runs,
        "render_extent_convention": WALL_RENDER_EXTENT_CONVENTION,
        "overlap_check": "plan-view extruded solids of renderable walls, pairwise intersection area > 1 mm^2",
    }
    # Exact duplicate count: same canonical centreline key appearing more than once.
    centreline_keys = [
        ((min(w.start.x_mm, w.end.x_mm), min(w.start.y_mm, w.end.y_mm)),
         (max(w.start.x_mm, w.end.x_mm), max(w.start.y_mm, w.end.y_mm)))
        for w in walls
    ]
    audit["duplicate_walls"] = len(centreline_keys) - len(set(centreline_keys))
    return walls, audit, continuous_runs


def _audit_cad_walls(walls: list[PreviewLine]) -> dict:
    """Read-only audit of CAD-import walls: source facts are never rewritten."""
    trimmed_conflicts, _ = _wall_overlap_report(walls, use_trim=True)
    untrimmed_conflicts, untrimmed_area = _wall_overlap_report(walls, use_trim=False)
    collinear_pairs = _collinear_overlap_pairs(walls)
    centreline_keys = [
        ((min(w.start.x_mm, w.end.x_mm), min(w.start.y_mm, w.end.y_mm)),
         (max(w.start.x_mm, w.end.x_mm), max(w.start.y_mm, w.end.y_mm)))
        for w in walls
    ]
    return {
        "schema_version": 1,
        "source": "cad_import",
        "normalization_applied": False,
        "cad_facts_preserved": True,
        "walls_before": len(walls),
        "walls_after": len(walls),
        "deduplicated_edges": len(walls),
        "merged_runs": None,
        "merged_away_segments": 0,
        "duplicate_walls": len(centreline_keys) - len(set(centreline_keys)),
        "zero_length_walls": sum(
            1 for wall in walls if wall.start.x_mm == wall.end.x_mm and wall.start.y_mm == wall.end.y_mm
        ),
        "collinear_overlap_pairs": len(collinear_pairs),
        "overlap_conflicts": len(trimmed_conflicts),
        "overlap_conflicts_after": len(trimmed_conflicts),
        "overlap_area_mm2": 0.0,
        "untrimmed_overlap_pairs": len(untrimmed_conflicts),
        "untrimmed_overlap_area_mm2": untrimmed_area,
        "exterior_walls": sum(1 for wall in walls if wall.is_exterior),
        "interior_walls": sum(1 for wall in walls if not wall.is_exterior),
        "exterior_thickness_mm": None,
        "interior_thickness_mm": None,
        "renderable_walls": sum(1 for wall in walls if wall.renderable),
        "suppressed_short_walls": [],
        "junction_count": None,
        "junction_types": {},
        "continuous_runs": [],
        "render_extent_convention": WALL_RENDER_EXTENT_CONVENTION,
        "overlap_check": "plan-view extruded solids of renderable CAD walls, pairwise intersection area > 1 mm^2",
        "note": "CAD 导入墙体保持源图纸事实，不应用生成式合并/裁剪/分类规则；本报告仅做只读测量。",
    }


def _audit_generated_openings(
    walls: list[PreviewLine], openings: list[PreviewOpening]
) -> dict:
    by_id = {wall.id: wall for wall in walls}
    valid_hosts = 0
    outside: list[str] = []
    projected: list[tuple[PreviewOpening, PreviewLine, float]] = []
    for opening in openings:
        host = by_id.get(opening.host_wall_id or "")
        if host is None:
            continue
        valid_hosts += 1
        dx = host.end.x_mm - host.start.x_mm
        dy = host.end.y_mm - host.start.y_mm
        length = math.hypot(dx, dy)
        if length <= 0:
            continue
        ux, uy = dx / length, dy / length
        center = (opening.position.x_mm - host.start.x_mm) * ux + (
            opening.position.y_mm - host.start.y_mm
        ) * uy
        projected.append((opening, host, center))
        half = opening.width_mm / 2.0
        render_low = host.trim_start_mm
        render_high = length - host.trim_end_mm
        if center - half < render_low - 1.0 or center + half > render_high + 1.0:
            outside.append(opening.id)
    conflicts: list[list[str]] = []
    for index, (first, host, first_center) in enumerate(projected):
        for second, other_host, second_center in projected[index + 1 :]:
            if host.id != other_host.id:
                continue
            if abs(first_center - second_center) < (first.width_mm + second.width_mm) / 2.0 + 100 - 1e-6:
                conflicts.append([first.id, second.id])
    return {
        "total": len(openings),
        "with_valid_host": valid_hosts,
        "missing_host": [opening.id for opening in openings if opening.host_wall_id not in by_id],
        "outside_render_extent": outside,
        "conflicts": conflicts,
    }


def _wall_topology_summary(audit: dict) -> dict:
    keys = (
        "schema_version",
        "source",
        "normalization_applied",
        "cad_facts_preserved",
        "walls_before",
        "walls_after",
        "deduplicated_edges",
        "merged_runs",
        "merged_away_segments",
        "duplicate_walls",
        "zero_length_walls",
        "collinear_overlap_pairs",
        "overlap_conflicts",
        "overlap_conflicts_after",
        "overlap_area_mm2",
        "untrimmed_overlap_pairs",
        "untrimmed_overlap_area_mm2",
        "exterior_walls",
        "interior_walls",
        "exterior_thickness_mm",
        "interior_thickness_mm",
        "renderable_walls",
        "suppressed_short_walls",
        "junction_count",
        "junction_types",
        "ok",
        "continuous_centerlines",
        "render_extent_convention",
        "openings",
    )
    summary = {key: audit.get(key) for key in keys if key in audit}
    summary["continuous_centerlines"] = audit.get("continuous_runs", [])
    return summary


def _walls(rooms: list[PreviewRoom]) -> list[PreviewLine]:
    """Normalised wall segments for generated layouts (see _normalize_generated_walls)."""
    walls, _, _ = _normalize_generated_walls(rooms)
    return walls


WET_FIXTURE_SYSTEMS = {
    "toilet": (
        ("cold_water", "马桶冷水角阀", 250, 20),
        ("drainage", "马桶排污支管", 0, 110),
    ),
    "bath_vanity": (
        ("cold_water", "台盆冷水角阀", 450, 20),
        ("hot_water", "台盆热水角阀", 450, 20),
        ("drainage", "台盆排水支管", 0, 50),
    ),
    "kitchen_base": (
        ("cold_water", "水槽冷水角阀", 450, 20),
        ("hot_water", "水槽热水角阀", 450, 20),
        ("drainage", "水槽排水支管", 0, 50),
    ),
}

DRAIN_SLOPES = {110: 0.02, 50: 0.035}


def _fixture_system(asset: RenderAsset) -> str | None:
    catalog_id = str(asset.catalog_id or "")
    if asset.category == "toilet":
        return "toilet"
    if catalog_id.startswith("bath_vanity"):
        return "bath_vanity"
    if catalog_id.startswith("kitchen_base"):
        return "kitchen_base"
    return None


def _append_fixture_connection_lines(
    points: list[MepPoint],
    routes: list[MepRoute],
    assets: list[RenderAsset],
) -> None:
    """Plumbing lines for sanitary fixtures: generate branch pipes and angle-valve points
    from each toilet/basin/sink to the nearest point on the same system.

    Deterministic derivation: hot/cold water connects to the nearest supply point
    on the same system (angle valve / manifold / heat source); drainage connects to
    the nearest drain point (floor drain / stack). Pipes and points feed the CAD MEP
    view, the 3D viewport and pipe focus mode; IDs are named after fixture asset IDs
    for traceability.
    """
    for asset in assets:
        fixture_key = _fixture_system(asset)
        if fixture_key is None:
            continue
        position = asset.position
        for index, (system, label, elevation, diameter) in enumerate(
            WET_FIXTURE_SYSTEMS[fixture_key], start=1
        ):
            candidates = [
                point
                for point in points
                if point.system == system
                and point.point_kind
                in {"water_terminal", "manifold", "heat_source", "floor_drain", "riser"}
            ]
            if not candidates:
                continue
            source = min(
                candidates,
                key=lambda point: _distance(point.position, position),
            )
            point_id = f"mep_{asset.id}_{system}_{index}"
            points.append(
                MepPoint(
                    id=point_id,
                    system=system,
                    label=label,
                    position=position,
                    elevation_mm=elevation,
                    point_kind="water_terminal" if system != "drainage" else "drain_terminal",
                    knowledge_refs=["PRACTICE.WATER.MANIFOLD", "CN.WATER.TRAP.SEAL"]
                    if system == "drainage"
                    else ["PRACTICE.WATER.MANIFOLD"],
                )
            )
            slope = DRAIN_SLOPES.get(diameter) if system == "drainage" else None
            routes.append(
                MepRoute(
                    id=f"route_{asset.id}_{system}_{index}",
                    system=system,
                    label=f"{label}（{asset.label}）",
                    points=[source.position, position],
                    diameter_mm=diameter,
                    slope=slope,
                    route_kind="branch",
                    knowledge_refs=["PRACTICE.WATER.MANIFOLD", "CN.WATER.TRAP.SEAL"]
                    if system == "drainage"
                    else ["PRACTICE.WATER.MANIFOLD"],
                )
            )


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

    construction_walls, wall_audit, _wall_runs = _normalize_generated_walls(rooms)
    living_room = next(room for room in rooms if room.type == "living_room")
    kitchen_room = next(room for room in rooms if room.type == "kitchen")
    courtyard_room = next((room for room in rooms if room.type == "courtyard"), None)
    master_bed = next(room for room in rooms if room.name == "主卧")
    baths = [room for room in rooms if room.type == "bathroom"]
    living_x0, living_x1, living_y0, _ = _room_bounds(living_room)
    kitchen_x0, _, kitchen_y0, kitchen_y1 = _room_bounds(kitchen_room)
    courtyard_bounds = _room_bounds(courtyard_room) if courtyard_room is not None else None
    master_x0, master_x1, _, master_y1 = _room_bounds(master_bed)
    living_center = _point((living_x0 + living_x1) // 2, living_y0)
    entry_width, entry_height = (
        _entry_dimensions(spec) if _entry_requested(spec) else (1100, 2200)
    )
    window_half = 900
    door_right_edge = living_center.x_mm + entry_width // 2
    window_min_center = door_right_edge + 150 + window_half
    window_max_center = living_x1 - 150 - window_half
    window_center_x = min(max(living_x0 + 4300, window_min_center), window_max_center)
    if window_min_center > window_max_center:
        window_center_x = max(living_x0 + window_half, window_max_center)
    openings = [
        PreviewOpening(
            id="door_entry",
            kind="door",
            position=living_center,
            width_mm=entry_width,
            height_mm=entry_height,
            rotation_deg=0,
            is_entry=True,
        ),
        PreviewOpening(
            id="door_kitchen",
            kind="door",
            position=_point(kitchen_x0, (kitchen_y0 + kitchen_y1) // 2),
            width_mm=800,
            rotation_deg=90,
        ),
        PreviewOpening(
            id="window_living",
            kind="window",
            position=_point(window_center_x, living_y0),
            width_mm=1800,
            height_mm=1420,
            rotation_deg=0,
        ),
        PreviewOpening(
            id="window_bed",
            kind="window",
            position=_point((master_x0 + master_x1) // 2, master_y1),
            width_mm=1800,
            height_mm=1420,
            rotation_deg=0,
        ),
    ]
    if courtyard_bounds is not None:
        courtyard_x0, _, courtyard_y0, courtyard_y1 = courtyard_bounds
        openings.append(
            PreviewOpening(
                id="door_courtyard",
                kind="door",
                position=_point(courtyard_x0, (courtyard_y0 + courtyard_y1) // 2),
                width_mm=800,
                rotation_deg=90,
            )
        )
    for index, bath in enumerate(baths):
        bath_x0, bath_x1, bath_y0, bath_y1 = _room_bounds(bath)
        if index == 0:
            position = _point(bath_x0, (bath_y0 + bath_y1) // 2)
            rotation = 90
        else:
            position = _point((bath_x0 + bath_x1) // 2, bath_y1)
            rotation = 0
        openings.append(
            PreviewOpening(
                id=f"door_bath_{index + 1}",
                kind="door",
                position=position,
                width_mm=700 if len(baths) > 1 else 750,
                rotation_deg=rotation,
            )
        )
    for opening in openings:
        snapped = _snap_opening_to_wall_with_host(opening.position, construction_walls)
        if snapped:
            opening.position, opening.rotation_deg, opening.host_wall_id = snapped
    # Generated openings go through the same hard checks as CAD openings:
    # overlapping / too-close openings on one host become fail + non-renderable.
    _validate_opening_conflicts(openings)
    wall_audit["openings"] = _audit_generated_openings(construction_walls, openings)
    wall_audit["ok"] = (
        wall_audit["overlap_conflicts"] == 0
        and wall_audit["duplicate_walls"] == 0
        and wall_audit["zero_length_walls"] == 0
        and wall_audit["collinear_overlap_pairs"] == 0
        and not wall_audit["openings"]["outside_render_extent"]
        and not wall_audit["openings"]["missing_host"]
    )

    kitchen = _point(int(width * 0.82), int(height * 0.19))
    bath_centers = [_room_center(room) for room in rooms if room.type == "bathroom"]
    bathroom = bath_centers[-1] if bath_centers else _point(int(width * 0.82), int(height * 0.45))
    secondary_baths = bath_centers[:-1]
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
        *[
            MepPoint(
                id=f"mep_floor_drain_{index + 2}",
                system="drainage",
                label=f"地漏 DN50（{index + 2}）",
                position=center,
                elevation_mm=0,
                point_kind="floor_drain",
                knowledge_refs=["CN.WATER.TRAP.SEAL", "CN.WATER.DRAIN.DN50.SLOPE"],
            )
            for index, center in enumerate(secondary_baths)
        ],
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
        *[
            MepRoute(
                id=f"route_drain_{index + 2}",
                system="drainage",
                label="公卫排水 DN50 i=0.035",
                points=[center, riser],
                diameter_mm=50,
                slope=0.035,
                route_kind="branch",
                knowledge_refs=["CN.WATER.DRAIN.DN50.SLOPE", "CN.WATER.TRAP.SEAL"],
            )
            for index, center in enumerate(secondary_baths)
        ],
        MepRoute(id="route_gas", system="gas", label="燃气支管", points=[_point(width, kitchen_gas.y_mm), kitchen_gas], diameter_mm=20, route_kind="connection"),
    ]
    wall_height = max(2400, spec.project_context.floor_height_mm or 2800)
    render_assets = _apply_object_intents(
        _room_render_assets(rooms, construction_walls, openings),
        spec,
        rooms,
        openings,
        width,
        height,
    )
    _append_fixture_connection_lines(points, routes, render_assets)
    # User/agent-added plumbing terminals ride on the spec and merge here, so
    # the review and appliance placement see them on every rebuild.
    points = [*points, *spec.user_mep_points]
    ceiling_zones = _render_ceiling_zones(render_assets, wall_height, rooms, construction_walls)
    light_fixtures = _render_light_fixtures(
        MepPreview(points=points, routes=routes), ceiling_zones, wall_height
    )
    return ProjectPreview(
        project_id=spec.project_id,
        spec_version=spec.spec_version,
        width_mm=width,
        height_mm=height,
        construction=ConstructionPreview(
            rooms=rooms,
            walls=construction_walls,
            openings=openings,
            wall_audit=wall_audit,
        ),
        mep=MepPreview(points=points, routes=routes),
        render=RenderPreview(
            wall_height_mm=wall_height,
            rooms=rooms,
            assets=render_assets,
            camera_views=_camera_views(width, height, render_assets, construction_walls, rooms),
            ceiling_zones=ceiling_zones,
            light_fixtures=light_fixtures,
            floor_slabs=[RenderFloorSlab(width_mm=width, depth_mm=height)],
            material_ids=[str(item["id"]) for item in load_asset_catalog()["materials"]],
            wall_topology=_wall_topology_summary(wall_audit),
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
    cad_wall_audit = _audit_cad_walls(walls)
    cad_wall_audit["openings"] = _audit_generated_openings(walls, openings)
    cad_wall_audit["ok"] = (
        cad_wall_audit["duplicate_walls"] == 0
        and cad_wall_audit["zero_length_walls"] == 0
        and cad_wall_audit["overlap_conflicts"] == 0
    )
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
                fov_deg=round(_horizontal_fov_deg(30), 2),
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
            wall_audit=cad_wall_audit,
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
            wall_topology=_wall_topology_summary(cad_wall_audit),
        ),
    )
