"""Physics-lite simulations behind the design review.

Every model here is deliberately simple and transparent.  They are meant to
*rank* design choices and expose problems before construction, not to replace
a certified calculation, and each result says which model produced it:

* lighting – inverse-square from every ceiling fixture with a ``cos^m`` beam
  (``m`` derived from the beam angle); no inter-reflection, a flat bounce
  factor stands in for it.  Compared against GB 50034 targets.
* airflow – free-turbulent-jet centreline decay (``U_c = U0·k·√A / s``) for
  split / floor-standing AC units with a fixed downward tilt for cooling
  mode; a jet, not CFD.  Enough to see where the jet lands and where it
  never reaches.
* robot vacuum – obstacle lattice inflated by the robot radius plus a flood
  fill from the dock.  Under-furniture pass-through is only assumed when the
  asset carries a measured ``under_clearance_mm``.
* utilities – occupancy and rating bookkeeping; every assumption is spelled
  out in the payload.

All grids are numpy arrays over a regular mm lattice so the workbench can paint
them as a heat map and the detectors can read scalar summaries.  Lattice
resolution is 50 mm, so every width reported here carries a ±1 cell tolerance.
"""
from __future__ import annotations

import heapq
import math
import re
from typing import Any

import numpy as np
from pydantic import Field
from shapely.geometry import Point, Polygon

from ..models import (
    Point2D,
    PreviewLine,
    PreviewOpening,
    ProjectPreview,
    RenderAsset,
    RenderLightFixture,
    StrictModel,
)
from ..preview import WALL_MOUNTED_CATEGORIES, asset_footprint, is_floor_asset

# Categories that never block a floor lattice: hung on walls, sit on tables, or
# are openings that are open whenever something drives through.
_NON_BLOCKING = {"door", "table_lamp", "tv"} | set(WALL_MOUNTED_CATEGORIES)
_AC_HP_RE = re.compile(r"(\d+(?:\.\d+)?)\s*匹")
# Nominal cooling capacity by 匹 (W).  1 匹 ≈ 2500 W is the convention; the
# common sizes are rounded the way Chinese datasheets round them.
_AC_CAPACITY_W = {1.0: 2600, 1.5: 3500, 2.0: 5100, 3.0: 7200, 5.0: 12000}
_LANDING_RAMP_MM = 400.0


class ScalarGrid(StrictModel):
    """Regular lattice of one scalar over the plan, row-major (y then x).

    Cell (i, j) centre is ``(x0 + step_mm·(j + ½), y0 + step_mm·(i + ½))``.
    """

    x0: int
    y0: int
    step_mm: int
    nx: int
    ny: int
    unit: str = ""
    label: str = ""
    model: str = ""
    values: list[list[float]]

    @classmethod
    def from_array(
        cls,
        array: np.ndarray,
        *,
        x0: int,
        y0: int,
        step_mm: int,
        unit: str,
        label: str,
        model: str,
        decimals: int = 1,
    ) -> ScalarGrid:
        rounded = np.round(np.asarray(array, dtype=float), decimals)
        rounded[~np.isfinite(rounded)] = 0.0
        ny, nx = rounded.shape
        return cls(
            x0=x0,
            y0=y0,
            step_mm=step_mm,
            nx=nx,
            ny=ny,
            unit=unit,
            label=label,
            model=model,
            values=rounded.tolist(),
        )

    def value_at(self, x_mm: float, y_mm: float) -> float:
        """Nearest-cell sample; outside the lattice reads as 0."""
        j = int((x_mm - self.x0) // self.step_mm)
        i = int((y_mm - self.y0) // self.step_mm)
        if 0 <= i < self.ny and 0 <= j < self.nx:
            return float(self.values[i][j])
        return 0.0


# ---------------------------------------------------------------------------
# lattice helpers
# ---------------------------------------------------------------------------
def _lattice(bounds: tuple[float, float, float, float], step_mm: int) -> tuple[np.ndarray, np.ndarray]:
    """Cell-centre coordinates (x, y) covering ``bounds`` = (min_x, min_y, max_x, max_y)."""
    min_x, min_y, max_x, max_y = bounds
    nx = max(1, math.ceil((max_x - min_x) / step_mm))
    ny = max(1, math.ceil((max_y - min_y) / step_mm))
    xs = min_x + step_mm * (np.arange(nx) + 0.5)
    ys = min_y + step_mm * (np.arange(ny) + 0.5)
    return xs, ys


def _window(xs: np.ndarray, low: float, high: float) -> tuple[int, int]:
    """Index range [j0, j1) of cell centres inside ``[low, high)``."""
    j0 = int(np.searchsorted(xs, low))
    j1 = int(np.searchsorted(xs, high))
    return max(j0, 0), max(j1, j0)


def _stamp_segment(
    blocked: np.ndarray, xs: np.ndarray, ys: np.ndarray, start: Point2D, end: Point2D, half_width: float
) -> None:
    """Rasterise a thick wall segment as the union of squares along its length."""
    length = math.hypot(end.x_mm - start.x_mm, end.y_mm - start.y_mm)
    step = float(xs[1] - xs[0]) if len(xs) > 1 else 100.0
    samples = max(1, int(length / max(step / 2.0, 1.0)) + 1)
    for index in range(samples):
        t = index / samples
        px = start.x_mm + (end.x_mm - start.x_mm) * t
        py = start.y_mm + (end.y_mm - start.y_mm) * t
        j0, j1 = _window(xs, px - half_width, px + half_width)
        i0, i1 = _window(ys, py - half_width, py + half_width)
        if j1 > j0 and i1 > i0:
            blocked[i0:i1, j0:j1] = True


def _stamp_asset(blocked: np.ndarray, xs: np.ndarray, ys: np.ndarray, asset: RenderAsset) -> None:
    """Rasterise the rotated rectangle of one asset."""
    angle = math.radians(asset.rotation_deg % 360)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    min_x, min_y, max_x, max_y = asset_footprint(asset)
    j0, j1 = _window(xs, min_x, max_x)
    i0, i1 = _window(ys, min_y, max_y)
    if j1 <= j0 or i1 <= i0:
        return
    dx = xs[j0:j1][None, :] - asset.position.x_mm
    dy = ys[i0:i1][:, None] - asset.position.y_mm
    u = dx * cos_a + dy * sin_a
    v = -dx * sin_a + dy * cos_a
    inside = (np.abs(u) <= asset.width_mm / 2.0) & (np.abs(v) <= asset.depth_mm / 2.0)
    blocked[i0:i1, j0:j1] |= inside


def _dilate4(mask: np.ndarray) -> np.ndarray:
    """One-cell 4-neighbour dilation without wrap-around."""
    out = mask.copy()
    out[1:, :] |= mask[:-1, :]
    out[:-1, :] |= mask[1:, :]
    out[:, 1:] |= mask[:, :-1]
    out[:, :-1] |= mask[:, 1:]
    return out


def _inflate(mask: np.ndarray, radius_cells: float) -> np.ndarray:
    """Disk dilation by ``radius_cells`` (Minkowski sum with a disc)."""
    out = mask.copy()
    r = math.ceil(radius_cells)
    rows, cols = mask.shape
    for di in range(-r, r + 1):
        for dj in range(-r, r + 1):
            if (di or dj) and di * di + dj * dj <= radius_cells * radius_cells:
                shifted = np.zeros_like(mask)
                shifted[max(di, 0) : rows - max(-di, 0), max(dj, 0) : cols - max(-dj, 0)] = mask[
                    max(-di, 0) : rows - max(di, 0), max(-dj, 0) : cols - max(dj, 0)
                ]
                out |= shifted
    return out


def _single(shape: tuple[int, int], seed: tuple[int, int]) -> np.ndarray:
    mask = np.zeros(shape, dtype=bool)
    mask[seed] = True
    return mask


def flood(free: np.ndarray, seeds: np.ndarray) -> np.ndarray:
    """All ``free`` cells 4-connected to any ``seeds`` cell (iterative numpy dilation)."""
    reach = seeds & free
    while True:
        grown = _dilate4(reach) & free & ~reach
        if not grown.any():
            return reach
        reach |= grown


def _edt_1d(f: np.ndarray) -> np.ndarray:
    """Exact 1-D squared Euclidean distance transform (Felzenszwalb & Huttenlocher)."""
    n = f.shape[0]
    d = np.zeros(n)
    if n == 1:
        return f
    v = np.zeros(n, dtype=int)
    z = np.zeros(n + 1)
    k = 0
    z[0] = -np.inf
    z[1] = np.inf
    for q in range(1, n):
        s = ((f[q] + q * q) - (f[v[k]] + v[k] * v[k])) / (2 * q - 2 * v[k])
        while s <= z[k]:
            k -= 1
            s = ((f[q] + q * q) - (f[v[k]] + v[k] * v[k])) / (2 * q - 2 * v[k])
        k += 1
        v[k] = q
        z[k] = s
        z[k + 1] = np.inf
    k = 0
    for q in range(n):
        while z[k + 1] < q:
            k += 1
        d[q] = (q - v[k]) ** 2 + f[v[k]]
    return d


def distance_transform(blocked: np.ndarray) -> np.ndarray:
    """Euclidean distance (in cells) from every cell to the nearest blocked cell centre."""
    f = np.where(blocked, 0.0, 1e12)
    for i in range(f.shape[0]):
        f[i] = _edt_1d(f[i])
    for j in range(f.shape[1]):
        f[:, j] = _edt_1d(f[:, j])
    return np.sqrt(f)


def widest_from_source(free: np.ndarray, clearance: np.ndarray, source: tuple[int, int]) -> np.ndarray:
    """Bottleneck (max-min) clearance from ``source`` to every reachable cell.

    Dijkstra with ``max``/``min`` in place of ``min``/``+``: the value at a
    cell is the widest clearance any path from the source can keep at its
    narrowest point.  Unreachable cells read 0.  Values are in cells.
    """
    ny, nx = free.shape
    best = np.zeros((ny, nx))
    si, sj = source
    if not free[si, sj]:
        return best
    best[si, sj] = clearance[si, sj]
    heap: list[tuple[float, int, int]] = [(-best[si, sj], si, sj)]
    done = np.zeros((ny, nx), dtype=bool)
    while heap:
        negative, i, j = heapq.heappop(heap)
        value = -negative
        if done[i, j] or value < best[i, j]:
            continue
        done[i, j] = True
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ni, nj = i + di, j + dj
            if ni < 0 or nj < 0 or ni >= ny or nj >= nx or not free[ni, nj] or done[ni, nj]:
                continue
            candidate = min(value, clearance[ni, nj])
            if candidate > best[ni, nj]:
                best[ni, nj] = candidate
                heapq.heappush(heap, (-candidate, ni, nj))
    return best


def _nearest_free(free: np.ndarray, i: int, j: int, max_radius: int = 60) -> tuple[int, int] | None:
    """Spiral out from (i, j) to the closest free cell."""
    ny, nx = free.shape
    i = min(max(i, 0), ny - 1)
    j = min(max(j, 0), nx - 1)
    if free[i, j]:
        return (i, j)
    for radius in range(1, max_radius + 1):
        for di in range(-radius, radius + 1):
            for dj in (-radius, radius):
                ni, nj = i + di, j + dj
                if 0 <= ni < ny and 0 <= nj < nx and free[ni, nj]:
                    return (ni, nj)
        for dj in range(-radius + 1, radius):
            for di in (-radius, radius):
                ni, nj = i + di, j + dj
                if 0 <= ni < ny and 0 <= nj < nx and free[ni, nj]:
                    return (ni, nj)
    return None


def most_open_cell(candidates: np.ndarray, openness: np.ndarray) -> tuple[int, int] | None:
    """The candidate cell with the most clearance around it, or None.

    A stable stand-in for "where a person would stand in this room": unlike
    the mean of the free cells it is not pulled towards corners by the bulk of
    the furniture.
    """
    scores = np.where(candidates, openness, -1.0)
    index = int(np.argmax(scores))
    if scores.flat[index] < 0:
        return None
    return divmod(index, scores.shape[1])


def _contains(polygon: Polygon, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """Mask of cell centres inside the polygon (shapely 2 vectorised, bounds fallback)."""
    try:
        import shapely

        gx, gy = np.meshgrid(xs, ys)
        return np.asarray(shapely.contains_xy(polygon, gx, gy), dtype=bool)
    except (ImportError, AttributeError):  # pragma: no cover - shapely 1.x fallback
        min_x, min_y, max_x, max_y = polygon.bounds
        return (xs[None, :] >= min_x) & (xs[None, :] <= max_x) & (ys[:, None] >= min_y) & (ys[:, None] <= max_y)


# ---------------------------------------------------------------------------
# plan lattice
# ---------------------------------------------------------------------------
class RoomZone:
    """One room on the plan lattice."""

    def __init__(self, room: Any, xs: np.ndarray, ys: np.ndarray) -> None:
        self.room = room
        self.polygon = Polygon([(p.x_mm, p.y_mm) for p in room.boundary])
        if not self.polygon.is_valid:
            self.polygon = self.polygon.buffer(0)
        b = self.polygon.bounds
        self.bounds = (float(b[0]), float(b[1]), float(b[2]), float(b[3]))
        self.mask = _contains(self.polygon, xs, ys)

    @property
    def id(self) -> str:
        return self.room.id

    @property
    def name(self) -> str:
        return self.room.name

    @property
    def type(self) -> str:
        return self.room.type

    @property
    def area_m2(self) -> float:
        return max(float(self.polygon.area), 0.0) / 1e6


class PlanGrid:
    """Occupancy, clearance and room masks for one project preview.

    ``walls`` is architecture only (door leaves carved open), ``assets`` adds
    every floor asset, and the ``robot_*`` members are the same inflated by the
    robot radius.  Clearances are Euclidean distances to the nearest blocked
    cell centre, measured in cells.
    """

    def __init__(
        self,
        preview: ProjectPreview,
        *,
        step_mm: int = 50,
        robot_diameter_mm: int = 350,
        robot_height_mm: int = 97,
    ) -> None:
        self.preview = preview
        self.step_mm = step_mm
        self.robot_diameter_mm = robot_diameter_mm
        self.robot_height_mm = robot_height_mm
        self.bounds = (0.0, 0.0, float(preview.width_mm), float(preview.height_mm))
        self.xs, self.ys = _lattice(self.bounds, step_mm)
        shape = (len(self.ys), len(self.xs))
        self.walls = np.zeros(shape, dtype=bool)
        self.door_cells: list[tuple[int, int]] = []
        self._rasterise_walls(preview.construction.walls, preview.construction.openings)
        self.assets = np.zeros(shape, dtype=bool)
        self.passable_under = np.zeros(shape, dtype=bool)
        for asset in preview.render.assets:
            if not is_floor_asset(asset) or asset.category in _NON_BLOCKING:
                continue
            if self.under_clearance(asset) >= robot_height_mm:
                _stamp_asset(self.passable_under, self.xs, self.ys, asset)
                continue
            _stamp_asset(self.assets, self.xs, self.ys, asset)
        radius = robot_diameter_mm / 2.0 / step_mm
        self.robot_walls = _inflate(self.walls, radius)
        self.robot_blocked = _inflate(self.walls | self.assets, radius)
        self.rooms = [RoomZone(room, self.xs, self.ys) for room in preview.construction.rooms]
        self.clearance = distance_transform(self.walls | self.assets)
        self.robot_clearance = distance_transform(self.robot_blocked)
        self.openings = list(preview.construction.openings)

    def _rasterise_walls(self, walls: list[PreviewLine], openings: list[PreviewOpening]) -> None:
        for wall in walls:
            _stamp_segment(self.walls, self.xs, self.ys, wall.start, wall.end, wall.width_mm / 2.0)
        walls_by_id = {wall.id: wall for wall in walls}
        # Doors are open whenever something walks or drives through, so carve
        # the leaf opening out of the whole wall band and remember its centre.
        step = self.step_mm
        for opening in openings:
            if opening.kind != "door":
                continue
            host = walls_by_id.get(opening.host_wall_id or "")
            if host is None:
                continue
            ux, uy = host.end.x_mm - host.start.x_mm, host.end.y_mm - host.start.y_mm
            length = math.hypot(ux, uy)
            if length <= 0:
                continue
            ux, uy = ux / length, uy / length
            across = host.width_mm / 2.0 + step * 0.5
            horizontal = abs(ux) >= abs(uy)
            for along in np.arange(-opening.width_mm / 2.0, opening.width_mm / 2.0 + step * 0.5, step / 2.0):
                px = opening.position.x_mm + ux * along
                py = opening.position.y_mm + uy * along
                if horizontal:
                    j0, j1 = _window(self.xs, px - step / 2.0, px + step / 2.0)
                    i0, i1 = _window(self.ys, py - across, py + across)
                else:
                    j0, j1 = _window(self.xs, px - across, px + across)
                    i0, i1 = _window(self.ys, py - step / 2.0, py + step / 2.0)
                if j1 > j0 and i1 > i0:
                    self.walls[i0:i1, j0:j1] = False
                    self.door_cells.append(((i0 + i1) // 2, (j0 + j1) // 2))

    @staticmethod
    def under_clearance(asset: RenderAsset) -> int:
        """Measured floor-to-underside clearance if the asset carries one, else −1."""
        value = (asset.custom_params or {}).get("under_clearance_mm")
        try:
            parsed = int(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return -1
        return parsed if parsed >= 0 else -1

    # -- coordinate helpers --------------------------------------------------
    def index(self, x_mm: float, y_mm: float) -> tuple[int, int]:
        return (
            min(max(int((y_mm - self.bounds[1]) // self.step_mm), 0), len(self.ys) - 1),
            min(max(int((x_mm - self.bounds[0]) // self.step_mm), 0), len(self.xs) - 1),
        )

    def point(self, i: int, j: int) -> tuple[float, float]:
        return float(self.xs[j]), float(self.ys[i])

    def room_at(self, x_mm: float, y_mm: float) -> RoomZone | None:
        point = Point(x_mm, y_mm)
        for zone in self.rooms:
            if zone.polygon.contains(point):
                return zone
        return None

    def room_named(self, name: str | None) -> RoomZone | None:
        if not name:
            return None
        for zone in self.rooms:
            if name in zone.name or zone.name in name:
                return zone
        return None

    def room_of_asset(self, asset: RenderAsset) -> RoomZone | None:
        return self.room_at(asset.position.x_mm, asset.position.y_mm) or self.room_named(asset.room_name)

    def free(self, zone: RoomZone) -> np.ndarray:
        return zone.mask & ~self.walls & ~self.assets

    def free_robot(self, zone: RoomZone) -> np.ndarray:
        return zone.mask & ~self.robot_blocked

    def seed_near_door(self, opening: PreviewOpening, free: np.ndarray) -> tuple[int, int] | None:
        """A free cell just inside the plan next to ``opening``."""
        i, j = self.index(opening.position.x_mm, opening.position.y_mm)
        return _nearest_free(free, i, j)

    def entry_seed(self, free: np.ndarray) -> tuple[int, int] | None:
        doors = [opening for opening in self.openings if opening.kind == "door"]
        doors.sort(key=lambda opening: not opening.is_entry)
        for opening in doors:
            seed = self.seed_near_door(opening, free)
            if seed is not None:
                return seed
        if not self.rooms:
            return None
        biggest = max(self.rooms, key=lambda zone: zone.area_m2)
        centre = biggest.polygon.centroid
        i, j = self.index(centre.x, centre.y)
        return _nearest_free(free, i, j)


# ---------------------------------------------------------------------------
# lighting
# ---------------------------------------------------------------------------
_LIGHT_EXPONENT = {"downlight": 5.0, "pendant": 1.0, "track": 3.0}


def lighting_grid(
    bounds: tuple[float, float, float, float],
    fixtures: list[RenderLightFixture],
    *,
    step_mm: int = 100,
    plane_mm: int = 750,
    target_lx: float = 100.0,
    lumen_per_watt: float = 90.0,
    bounce: float = 1.25,
) -> tuple[ScalarGrid, dict[str, Any]]:
    """Lux on a horizontal plane from point fixtures with ``cos^m`` beams.

    ``m`` is set so the half-intensity beam matches the fixture kind (downlight
    ≈ 60° beam, pendant near-Lambertian, track in between).  The ``bounce``
    factor stands in for inter-reflection; real rooms add 20–40 %.
    """
    xs, ys = _lattice(bounds, step_mm)
    gx, gy = np.meshgrid(xs / 1000.0, ys / 1000.0)
    lux = np.zeros(gx.shape)
    for fixture in fixtures:
        m = _LIGHT_EXPONENT.get(fixture.kind, 4.0)
        height_mm = fixture.elevation_mm - (500 if fixture.kind == "pendant" else 0)
        h = max(height_mm - plane_mm, 300) / 1000.0
        i0 = fixture.power_w * lumen_per_watt * (m + 2.0) / (2.0 * math.pi)
        dx = gx - fixture.position.x_mm / 1000.0
        dy = gy - fixture.position.y_mm / 1000.0
        dist2 = dx * dx + dy * dy + h * h
        cos_t = np.clip(h / np.sqrt(dist2), 0.0, 1.0)
        lux += i0 * np.power(cos_t, m + 1.0) / dist2
    lux = np.minimum(lux * bounce, 5000.0)
    grid = ScalarGrid.from_array(
        lux,
        x0=int(bounds[0]),
        y0=int(bounds[1]),
        step_mm=step_mm,
        unit="lx",
        label="照度",
        model=f"点光源平方反比 + cos^m 光束，bounce×{bounce:.2f}，评估平面 {plane_mm} mm（非专业照明计算）",
    )
    # The 300 mm border along the walls is excluded: a ceiling fixture is not
    # expected to deliver the target into the corner.
    border = max(1, int(300 / step_mm))
    interior = np.zeros_like(lux, dtype=bool)
    interior[border:-border, border:-border] = True
    inner = lux[interior]
    mean_inner = float(inner.mean()) if inner.size else 0.0
    summary = {
        "target_lx": target_lx,
        "mean_lx": round(float(lux.mean()), 1),
        "interior_mean_lx": round(mean_inner, 1),
        "coverage_pct": round(100.0 * float((inner >= target_lx).mean()), 1) if inner.size else 0.0,
        "uniformity": round(float(inner.min()) / mean_inner, 2) if inner.size and mean_inner > 0 else 0.0,
        "fixture_count": len(fixtures),
    }
    return grid, summary


def daylight_ratio(windows: list[PreviewOpening], area_m2: float) -> float:
    """Glazed-to-floor area ratio for one room (GB 50096 asks ≥ 1/7 ≈ 0.143)."""
    if area_m2 <= 0:
        return 0.0
    glazed = sum(opening.width_mm * opening.height_mm for opening in windows) / 1e6
    return glazed / area_m2


# ---------------------------------------------------------------------------
# airflow
# ---------------------------------------------------------------------------
class JetUnit:
    """One AC indoor unit as a jet source on the occupied plane."""

    def __init__(
        self,
        *,
        x_mm: float,
        y_mm: float,
        dir_x: float,
        dir_y: float,
        z0_mm: float,
        u0: float,
        area_m2: float,
        tilt_deg: float,
        label: str,
        asset_id: str,
        capacity_w: float,
        capacity_known: bool,
    ) -> None:
        self.x_mm, self.y_mm = x_mm, y_mm
        self.dir_x, self.dir_y = dir_x, dir_y
        self.z0_mm, self.u0, self.area_m2 = z0_mm, u0, area_m2
        self.tilt_deg = tilt_deg
        self.label, self.asset_id = label, asset_id
        self.capacity_w, self.capacity_known = capacity_w, capacity_known

    def local(self, x_mm: float, y_mm: float) -> tuple[float, float]:
        """(along-jet, lateral) coordinates in metres."""
        dx, dy = (x_mm - self.x_mm) / 1000.0, (y_mm - self.y_mm) / 1000.0
        return dx * self.dir_x + dy * self.dir_y, -dx * self.dir_y + dy * self.dir_x

    @property
    def landing_mm(self) -> float:
        """Horizontal distance at which the tilted jet reaches the floor jet."""
        return (self.z0_mm - 300.0) / math.tan(math.radians(self.tilt_deg))


def ac_capacity_w(label: str) -> tuple[float | None, bool]:
    """Cooling capacity in W parsed from a ``匹`` label; ``known`` is False when absent."""
    match = _AC_HP_RE.search(label or "")
    if not match:
        return None, False
    hp = float(match.group(1))
    return float(_AC_CAPACITY_W.get(hp, round(2500 * hp))), True


def jet_units_for(zone: RoomZone, assets: list[RenderAsset], plan: PlanGrid) -> list[JetUnit]:
    """Jet sources for the AC units inside ``zone``.

    The blow direction points at the centroid of the room's free floor: a
    split unit hangs on a wall and is always aimed into the room it serves.
    """
    free = plan.free(zone)
    if not free.any():
        return []
    rows, cols = np.nonzero(free)
    cx, cy = float(plan.xs[cols].mean()), float(plan.ys[rows].mean())
    units: list[JetUnit] = []
    for asset in assets:
        if asset.category != "ac" or plan.room_of_asset(asset) is not zone:
            continue
        standing = asset.height_mm > 1200
        dx, dy = cx - asset.position.x_mm, cy - asset.position.y_mm
        norm = math.hypot(dx, dy) or 1.0
        capacity, known = ac_capacity_w(asset.label)
        units.append(
            JetUnit(
                x_mm=asset.position.x_mm,
                y_mm=asset.position.y_mm,
                dir_x=dx / norm,
                dir_y=dy / norm,
                z0_mm=1750.0 if standing else 2250.0,
                u0=4.0 if standing else 4.5,
                area_m2=0.06 if standing else 0.08,
                tilt_deg=25.0,
                label=asset.label,
                asset_id=asset.id,
                capacity_w=capacity or 3500.0,
                capacity_known=known,
            )
        )
    return units


_JET_K = 3.5  # centreline decay constant of a turbulent free jet
_FLOOR_JET_Z_M = 0.3  # after landing the jet creeps along the floor at ~30 cm
_OUTLET_DEADZONE_M = 0.05  # no speed is reported within 50 mm of the outlet plane


def jet_speed_at(unit: JetUnit, along_m: float, lateral_m: float, z_m: float) -> float:
    """Speed at one point (jet-local metres) of a downward-tilted jet that lands and creeps."""
    if along_m <= _OUTLET_DEADZONE_M:
        return 0.0
    tilt = math.radians(unit.tilt_deg)
    z0 = unit.z0_mm / 1000.0
    land = unit.landing_mm / 1000.0
    descend = min(along_m, land)
    # Phase 1: descending centreline.  Phase 2: attached to the floor jet.
    s1 = descend / math.cos(tilt)
    r1_sq = lateral_m**2 + (z_m - (z0 - descend * math.tan(tilt))) ** 2
    s2 = land / math.cos(tilt) + max(along_m - land, 0.0)
    r2_sq = lateral_m**2 + (z_m - _FLOOR_JET_Z_M) ** 2
    if r1_sq <= r2_sq:
        s, r_sq = s1, r1_sq
    else:
        s, r_sq = s2, r2_sq
    core = _JET_K * math.sqrt(unit.area_m2)
    uc = unit.u0 * core / max(s, core)
    sigma = 0.075 * s
    return uc * math.exp(-r_sq / (2.0 * sigma * sigma))


def _impingement_ramp(zone: RoomZone, unit: JetUnit, along: np.ndarray) -> np.ndarray:
    """Fade the jet out over the last 400 mm before the wall it hits."""
    min_x, min_y, max_x, max_y = zone.bounds
    if abs(unit.dir_x) >= abs(unit.dir_y):
        to_edge = abs((max_x if unit.dir_x > 0 else min_x) - unit.x_mm) / 1000.0
    else:
        to_edge = abs((max_y if unit.dir_y > 0 else min_y) - unit.y_mm) / 1000.0
    return np.clip((to_edge - along) / (_LANDING_RAMP_MM / 1000.0), 0.0, 1.0)


def airflow_grid(
    zone: RoomZone, units: list[JetUnit], *, step_mm: int = 100, plane_mm: int = 1000
) -> tuple[ScalarGrid, dict[str, Any]]:
    """Air speed (m/s) on the occupied plane (default 1.0 m – seated torso)."""
    xs, ys = _lattice(zone.bounds, step_mm)
    gx, gy = np.meshgrid(xs, ys)
    speed = np.zeros(gx.shape)
    tilt = math.radians(units[0].tilt_deg) if units else 0.0
    for unit in units:
        along = ((gx - unit.x_mm) * unit.dir_x + (gy - unit.y_mm) * unit.dir_y) / 1000.0
        lateral = (-(gx - unit.x_mm) * unit.dir_y + (gy - unit.y_mm) * unit.dir_x) / 1000.0
        tilt = math.radians(unit.tilt_deg)
        z0 = unit.z0_mm / 1000.0
        land = unit.landing_mm / 1000.0
        descend = np.minimum(along, land)
        s1 = descend / math.cos(tilt)
        r1_sq = lateral**2 + (plane_mm / 1000.0 - (z0 - descend * math.tan(tilt))) ** 2
        s2 = land / math.cos(tilt) + np.maximum(along - land, 0.0)
        r2_sq = lateral**2 + (plane_mm / 1000.0 - _FLOOR_JET_Z_M) ** 2
        take1 = r1_sq <= r2_sq
        s = np.where(take1, s1, s2)
        r_sq = np.where(take1, r1_sq, r2_sq)
        core = _JET_K * math.sqrt(unit.area_m2)
        uc = unit.u0 * core / np.maximum(s, core)
        sigma = 0.075 * s
        with np.errstate(divide="ignore", invalid="ignore"):
            field = np.where(along > _OUTLET_DEADZONE_M, uc * np.exp(-np.divide(r_sq, 2.0 * sigma * sigma, where=sigma > 0, out=np.full_like(sigma, 1.0))), 0.0)
        field = field * _impingement_ramp(zone, unit, along)
        speed = np.maximum(speed, field)
    grid = ScalarGrid.from_array(
        speed,
        x0=int(zone.bounds[0]),
        y0=int(zone.bounds[1]),
        step_mm=step_mm,
        unit="m/s",
        label="风速",
        model=f"自由湍流射流中心线衰减 U0·k·√A/s，制冷下倾 25°，落地贴附；评估平面 {plane_mm} mm（非 CFD）",
    )
    room = _contains(zone.polygon, xs, ys)
    values = speed[room]
    return grid, {
        "mean_mps": round(float(values.mean()), 3) if values.size else 0.0,
        "coverage_pct": round(100.0 * float((values >= 0.15).mean()), 1) if values.size else 0.0,
        "dead_pct": round(100.0 * float((values < 0.05).mean()), 1) if values.size else 0.0,
        "landing_mm": round(units[0].landing_mm) if units else 0,
        "unit_count": len(units),
        "plane_mm": plane_mm,
    }


# ---------------------------------------------------------------------------
# robot vacuum
# ---------------------------------------------------------------------------
class RobotPocket(StrictModel):
    room_id: str
    room_name: str
    area_m2: float
    x_mm: float
    y_mm: float


class RobotRoom(StrictModel):
    room_id: str
    room_name: str
    free_m2: float
    reached_pct: float
    passage_mm: int


class RobotReport(StrictModel):
    grid: ScalarGrid
    coverage_pct: float
    free_m2: float
    dock: Point2D | None = None
    rooms: list[RobotRoom] = Field(default_factory=list)
    pockets: list[RobotPocket] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


def robot_reachability(plan: PlanGrid, *, dock: Point2D | None = None) -> RobotReport:
    """Flood fill from the dock over the lattice inflated by the robot radius.

    Grid values: 1 reachable, 0 free but cut off, −1 blocked for the robot.
    Pockets smaller than 0.25 m² are ignored (they are corners, not rooms).
    """
    free = ~plan.robot_blocked
    seed: tuple[int, int] | None = None
    if dock is not None:
        seed = _nearest_free(free, *plan.index(dock.x_mm, dock.y_mm))
    if seed is None:
        seed = plan.entry_seed(free)
    empty = ScalarGrid.from_array(
        np.full(plan.robot_blocked.shape, -1.0), x0=0, y0=0, step_mm=plan.step_mm, unit="", label="扫地机可达", model="", decimals=0
    )
    if seed is None:
        return RobotReport(grid=empty, coverage_pct=0.0, free_m2=0.0, assumptions=["没有可用起点：既无基站也未找到入户门"])
    reach = flood(free, _single(free.shape, seed))
    values = np.where(plan.robot_blocked, -1.0, np.where(reach, 1.0, 0.0))
    grid = ScalarGrid.from_array(
        values,
        x0=0,
        y0=0,
        step_mm=plan.step_mm,
        unit="",
        label="扫地机可达",
        model="障碍按机身半径膨胀后从基站泛洪；家具底部仅在量得净高时按可进入计算",
        decimals=0,
    )
    cell_area = (plan.step_mm / 1000.0) ** 2
    free_total = int(free.sum())
    pockets: list[RobotPocket] = []
    leftover = free & ~reach
    while leftover.any():
        rows, cols = np.nonzero(leftover)
        component = flood(leftover, _single(leftover.shape, (int(rows[0]), int(cols[0]))))
        leftover &= ~component
        area = float(component.sum()) * cell_area
        if area < 0.25:
            continue
        r, c = np.nonzero(component)
        ci, cj = int(r.mean()), int(c.mean())
        zone = plan.room_at(float(plan.xs[cj]), float(plan.ys[ci]))
        pockets.append(
            RobotPocket(
                room_id=zone.id if zone else "",
                room_name=zone.name if zone else "公共区域",
                area_m2=round(area, 2),
                x_mm=float(plan.xs[cj]),
                y_mm=float(plan.ys[ci]),
            )
        )
    rooms: list[RobotRoom] = []
    bottleneck = widest_from_source(free, plan.robot_clearance, seed)
    for zone in plan.rooms:
        room_free = free & zone.mask
        free_cells = int(room_free.sum())
        if free_cells == 0:
            continue
        room_reach = reach & zone.mask
        anchor = most_open_cell(room_free & room_reach, plan.robot_clearance)
        if anchor is None:
            # Nothing in this room connects to the dock: nothing to measure.
            rooms.append(
                RobotRoom(
                    room_id=zone.id,
                    room_name=zone.name,
                    free_m2=round(free_cells * cell_area, 2),
                    reached_pct=0.0,
                    passage_mm=0,
                )
            )
            continue
        # Clearances on the inflated lattice measure the corridor left for the
        # robot centre; the physical opening is that corridor plus the body.
        passage = 2.0 * bottleneck[anchor] * plan.step_mm + plan.robot_diameter_mm
        rooms.append(
            RobotRoom(
                room_id=zone.id,
                room_name=zone.name,
                free_m2=round(free_cells * cell_area, 2),
                reached_pct=round(100.0 * float(room_reach.sum()) / free_cells, 1),
                passage_mm=round(passage),
            )
        )
    sx, sy = plan.point(*seed)
    return RobotReport(
        grid=grid,
        coverage_pct=round(100.0 * reach.sum() / free_total, 1) if free_total else 0.0,
        free_m2=round(free_total * cell_area, 2),
        dock=Point2D(x_mm=int(sx), y_mm=int(sy)),
        rooms=rooms,
        pockets=sorted(pockets, key=lambda pocket: -pocket.area_m2),
        assumptions=[
            f"机身直径 {plan.robot_diameter_mm} mm；障碍按半径膨胀后再连通",
            "基站默认放在入户门内侧；实际位置可在面板指定" if dock is None else "基站按指定位置",
            "床/沙发/电视柜底部净高未知时按不可进入计算；量得后写入素材参数 under_clearance_mm",
            "门槛、线缆、地毯阻力未建模",
        ],
    )


# ---------------------------------------------------------------------------
# utilities
# ---------------------------------------------------------------------------
class UtilityTariff(StrictModel):
    electricity_yuan_per_kwh: float = 0.55
    water_yuan_per_m3: float = 3.5
    gas_yuan_per_m3: float = 2.8
    climate: str = "south"
    occupants: int = 2


_ROOM_LIGHT_HOURS = {
    "living_room": 5.0,
    "dining_room": 2.5,
    "bedroom": 3.0,
    "kitchen": 4.0,
    "bathroom": 2.5,
    "corridor": 2.0,
}
_DEFAULT_LIGHT_HOURS = 2.0
_AC_COP = 3.4  # seasonal COP of an inverter split, EER 3.4 → input watts


def estimate_utilities(preview: ProjectPreview, tariff: UtilityTariff, plan: PlanGrid) -> dict[str, Any]:
    """Yearly lighting + AC electricity, water and gas with every assumption listed."""
    lighting_kwh = 0.0
    for fixture in preview.render.light_fixtures:
        zone = plan.room_at(fixture.position.x_mm, fixture.position.y_mm)
        hours = _ROOM_LIGHT_HOURS.get(zone.type if zone else "", _DEFAULT_LIGHT_HOURS)
        lighting_kwh += fixture.power_w / 1000.0 * hours * 365.0
    cool_days, heat_days = (150, 60) if tariff.climate == "south" else (60, 150)
    ac_kwh = 0.0
    ac_units: list[dict[str, Any]] = []
    for asset in preview.render.assets:
        if asset.category != "ac":
            continue
        capacity, known = ac_capacity_w(asset.label)
        watts = capacity or 3500.0
        ac_kwh += watts / 1000.0 / _AC_COP * (cool_days * 8.0 + heat_days * 6.0)
        ac_units.append({"asset_id": asset.id, "label": asset.label, "capacity_w": watts, "capacity_known": known})
    other_kwh = 800.0 * tariff.occupants + 300.0  # fridge + standby per person
    water_m3 = 100.0 * tariff.occupants * 365.0 / 1000.0
    has_gas = any(point.system == "gas" for point in preview.mep.points)
    has_bathroom = any(zone.type == "bathroom" for zone in plan.rooms)
    gas_m3 = 0.3 * 365.0 if has_gas else 0.0  # cooking
    gas_m3 += 1.2 * 365.0 if has_gas and has_bathroom else 0.0  # gas water heater
    kwh_total = lighting_kwh + ac_kwh + other_kwh
    electricity_month = kwh_total / 12.0 * tariff.electricity_yuan_per_kwh
    water_month = water_m3 / 12.0 * tariff.water_yuan_per_m3
    gas_month = gas_m3 / 12.0 * tariff.gas_yuan_per_m3
    return {
        "lighting_kwh_year": round(lighting_kwh, 1),
        "ac_kwh_year": round(ac_kwh, 1),
        "other_kwh_year": round(other_kwh, 1),
        "electricity_kwh_year": round(kwh_total, 1),
        "water_m3_year": round(water_m3, 1),
        "gas_m3_year": round(gas_m3, 1),
        "electricity_yuan_month": round(electricity_month, 1),
        "water_yuan_month": round(water_month, 1),
        "gas_yuan_month": round(gas_month, 1),
        "total_yuan_month": round(electricity_month + water_month + gas_month, 1),
        "ac_units": ac_units,
        "assumptions": [
            f"灯具 LED 约 90 lm/W，按房间类型每天 {min(_ROOM_LIGHT_HOURS.values()):.0f}–{max(_ROOM_LIGHT_HOURS.values()):.0f} 小时",
            f"空调输入功率 = 制冷量 ÷ COP {_AC_COP:.1f}；{tariff.climate} 气候 制冷 {cool_days} 天×8h、制热 {heat_days} 天×6h",
            "其它电器（冰箱/电视/待机）按每人 800 kWh/年 + 冰箱 300 kWh/年",
            "用水按每人每天 100 L（含热水）",
            "燃气：做饭 0.3 m³/天；有燃气点位且有卫生间时按燃气热水器再加 1.2 m³/天" if has_gas else "无燃气点位，燃气按 0 计",
            f"电价 {tariff.electricity_yuan_per_kwh:.2f} ¥/kWh、水费 {tariff.water_yuan_per_m3:.2f} ¥/m³、燃气 {tariff.gas_yuan_per_m3:.2f} ¥/m³、{tariff.occupants} 人",
        ],
    }
