"""Design review orchestration: preview → simulations → detectors → report.

``review_design`` is the single entry point used by the API (「找问题」panel),
by the agent runtime (pre-turn health check + post-turn coupling check) and by
the simulation scripts.  It is pure: same preview + thresholds → same report.
"""
from __future__ import annotations

import time
from typing import Any

from shapely.geometry import Point

from ..models import ProjectPreview
from .detectors import DETECTORS, ReviewContext
from .models import (
    ReviewDiff,
    ReviewFinding,
    ReviewReport,
    RoomMetric,
    ReviewThresholds,
    severity_rank,
)
from .simulation import (
    PlanGrid,
    UtilityTariff,
    airflow_grid,
    estimate_utilities,
    jet_units_for,
    lighting_grid,
    robot_reachability,
)


def review_design(
    preview: ProjectPreview,
    thresholds: ReviewThresholds | None = None,
    *,
    with_grids: bool = True,
    with_utilities: bool = True,
    tariff: UtilityTariff | None = None,
) -> ReviewReport:
    """Run every simulation and detector over one project preview."""
    started = time.perf_counter()
    thresholds = thresholds or ReviewThresholds()
    plan = PlanGrid(
        preview,
        step_mm=thresholds.plan_step_mm,
        robot_diameter_mm=thresholds.robot_diameter_mm,
        robot_height_mm=thresholds.robot_height_mm,
    )
    ctx = ReviewContext(preview=preview, plan=plan, thresholds=thresholds)
    assets = preview.render.assets
    step = thresholds.grid_step_mm
    for zone in plan.rooms:
        # Ceiling points may sit within a wall band; a 120 mm tolerance keeps
        # a fixture that was placed on a room edge with its room.
        catchment = zone.polygon.buffer(120.0)
        fixtures = [
            fixture
            for fixture in preview.render.light_fixtures
            if catchment.contains(Point(fixture.position.x_mm, fixture.position.y_mm))
        ]
        target = thresholds.light_targets.get(zone.type, thresholds.light_targets.get("other", 50))
        light_grid, light_summary = lighting_grid(zone.bounds, fixtures, step_mm=step, target_lx=target)
        ctx.lighting[zone.id] = (light_grid, light_summary)
        if with_grids:
            ctx.grids[f"lighting:{zone.id}"] = light_grid
        units = jet_units_for(zone, assets, plan)
        if units:
            air_grid, air_summary = airflow_grid(zone, units, step_mm=step)
            ctx.airflow[zone.id] = (air_grid, air_summary, units)
            if with_grids:
                ctx.grids[f"airflow:{zone.id}"] = air_grid
    ctx.robot = robot_reachability(plan)
    if with_grids:
        ctx.grids["robot"] = ctx.robot.grid
    utilities = estimate_utilities(preview, tariff or UtilityTariff(), plan) if with_utilities else {}
    findings: list[ReviewFinding] = []
    for detector in DETECTORS.values():
        findings.extend(detector(ctx))
    findings.sort(key=lambda item: (severity_rank(item.severity), item.room_name, item.pitfall_id))
    robot_by_room = {room.room_id: room for room in ctx.robot.rooms}
    rooms: list[RoomMetric] = []
    for zone in plan.rooms:
        metric = ctx.metrics.get(zone.id, {})
        robot = robot_by_room.get(zone.id)
        rooms.append(
            RoomMetric(
                room_id=zone.id,
                room_name=zone.name,
                room_type=zone.type,
                area_m2=round(zone.area_m2, 2),
                walkway_mm=metric.get("walkway_mm"),
                daylight_ratio=metric.get("daylight_ratio"),
                lighting=ctx.lighting[zone.id][1] if zone.id in ctx.lighting else None,
                airflow={k: v for k, v in ctx.airflow[zone.id][1].items() if k != "plane_mm"} if zone.id in ctx.airflow else None,
                robot={"reached_pct": robot.reached_pct, "passage_mm": robot.passage_mm, "free_m2": robot.free_m2} if robot else None,
            )
        )
    counts = {"fail": 0, "warning": 0, "suggestion": 0}
    for item in findings:
        counts[item.severity] = counts.get(item.severity, 0) + 1
    return ReviewReport(
        findings=findings,
        rooms=rooms,
        counts=counts,
        grids=ctx.grids if with_grids else {},
        utilities=utilities,
        thresholds=thresholds,
        elapsed_ms=int((time.perf_counter() - started) * 1000),
    )


def diff_reviews(before: ReviewReport, after: ReviewReport) -> ReviewDiff:
    """Classify findings of ``after`` relative to ``before``.

    Identity is (pitfall, room, primary object).  A finding whose severity
    changed within the same pitfall counts as persistent; a finding that
    moved to a different severity class (different pitfall id) counts as
    resolved + introduced, which is what the user sees in the reply.
    """
    before_keys = {item.key(): item for item in before.findings}
    after_keys = {item.key(): item for item in after.findings}
    resolved = [item for key, item in before_keys.items() if key not in after_keys]
    introduced = [item for key, item in after_keys.items() if key not in before_keys]
    persistent = [item for key, item in after_keys.items() if key in before_keys]
    order = {"fail": 0, "warning": 1, "suggestion": 2}
    for group in (resolved, introduced, persistent):
        group.sort(key=lambda item: (order.get(item.severity, 3), item.room_name, item.pitfall_id))
    return ReviewDiff(resolved=resolved, introduced=introduced, persistent=persistent)


def known_issues_for_envelope(report: ReviewReport, *, limit: int = 8) -> list[dict[str, Any]]:
    """Compact fail/warning list the kernel sees before planning."""
    return [item.compact() for item in report.blocking()][:limit]


__all__ = [
    "ReviewDiff",
    "ReviewFinding",
    "ReviewReport",
    "ReviewThresholds",
    "diff_reviews",
    "known_issues_for_envelope",
    "review_design",
]
