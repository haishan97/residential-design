"""Run the design review over thousands of deterministic layout perturbations.

Every case is a seeded variation of one generated plan: assets are nudged on
a grid, sometimes rotated, sometimes pushed into walls or into door approach
squares, sometimes joined by a small piece — the kinds of edits a viewport
drag or an agent turn produces.  The review must catch the injected hazards
and never crash.  The report aggregates findings per pitfall id, timing and
the hit rate of the targeted checks.

Deterministic: same seed list → same cases → same findings.  No network.

    python scripts/simulate_renovation_cases.py --cases 10000 --workers 8
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import random
import statistics
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from residential_design.agents import MockSemanticAgent  # noqa: E402
from residential_design.models import Point2D  # noqa: E402
from residential_design.preview import build_preview  # noqa: E402
from residential_design.review import review_design  # noqa: E402
from residential_design.service import create_draft  # noqa: E402

BRIEF = (
    "三室两厅两卫，南向客厅带阳台，主卧带卫生间，厨房封闭，有一个小孩，喜欢暖色现代风格，"
    "客厅要放 65 寸电视、三人沙发和 1.8 米餐桌，主卧放 1.8 米双人床和衣柜。"
)

_BASE_CACHE: dict[int, tuple] = {}


def _base_preview() -> tuple:
    """Build the draft + preview once per worker process."""
    pid = __import__("os").getpid()
    if pid not in _BASE_CACHE:
        draft = asyncio.run(create_draft(BRIEF, MockSemanticAgent(), agent_source="mock", agent_model="mock"))
        _BASE_CACHE[pid] = (draft.spec, build_preview(draft.spec))
    return _BASE_CACHE[pid]


def _perturb(seed: int):
    """One seeded case: (preview, injected hazards)."""
    _spec, base = _base_preview()
    preview = base.model_copy(deep=True)
    rng = random.Random(seed)
    hazards: list[str] = []
    assets = preview.render.assets
    floor_assets = [item for item in assets if item.movable and item.category not in {"door", "table_lamp", "tv"}]
    if not floor_assets or not preview.construction.rooms:
        return preview, hazards
    # Nudge k pieces on a coarse grid (what a sloppy drag produces).
    for asset in rng.sample(floor_assets, min(rng.randint(1, 3), len(floor_assets))):
        asset.position = Point2D(
            x_mm=asset.position.x_mm + rng.choice((-2400, -1200, 600, 1200, 2400)),
            y_mm=asset.position.y_mm + rng.choice((-2400, -1200, 600, 1200, 2400)),
        )
        if rng.random() < 0.4:
            asset.rotation_deg = rng.choice((90, 180, 270))
    # Push one piece into the nearest wall band (a drag past the room edge).
    if rng.random() < 0.5:
        asset = rng.choice(floor_assets)
        room = min(preview.construction.rooms, key=lambda item: abs(item.boundary[0].x_mm - asset.position.x_mm))
        xs = [point.x_mm for point in room.boundary]
        angle = math.radians(asset.rotation_deg % 360)
        half_x = (asset.width_mm * abs(math.cos(angle)) + asset.depth_mm * abs(math.sin(angle))) / 2
        asset.position = Point2D(x_mm=int(min(xs) + half_x - 60), y_mm=asset.position.y_mm)
        hazards.append("wall")
    # Drop one piece onto a door's approach square.
    if rng.random() < 0.5:
        doors = [opening for opening in preview.construction.openings if opening.kind == "door"]
        if doors:
            door = rng.choice(doors)
            asset = rng.choice(floor_assets)
            asset.rotation_deg = 0
            asset.position = Point2D(x_mm=door.position.x_mm + rng.choice((-450, 0, 450)), y_mm=door.position.y_mm)
            hazards.append("door")
    # A small piece somewhere in the living room.
    if rng.random() < 0.3:
        room = preview.construction.rooms[0]
        from residential_design.catalog import asset_by_id
        from residential_design.models import RenderAsset

        lamp = asset_by_id("table_lamp_warm")
        assets.append(
            RenderAsset(
                id=f"sim_lamp_{seed}",
                catalog_id="table_lamp_warm",
                label="仿真台灯",
                category="table_lamp",
                position=Point2D(x_mm=rng.randrange(600, 5400, 100), y_mm=rng.randrange(600, 4400, 100)),
                width_mm=int(lamp["width_mm"]),
                depth_mm=int(lamp["depth_mm"]),
                height_mm=int(lamp["height_mm"]),
                material_id="mat_brass",
                movable=True,
            )
        )
    return preview, hazards


def run_case(seed: int) -> dict:
    preview, hazards = _perturb(seed)
    started = time.perf_counter()
    try:
        report = review_design(preview, with_grids=False, with_utilities=False)
    except Exception as exc:  # the whole point is to count crashes
        return {"seed": seed, "crash": repr(exc), "elapsed_ms": 0, "hazards": hazards, "pitfalls": []}
    return {
        "seed": seed,
        "crash": None,
        "elapsed_ms": int((time.perf_counter() - started) * 1000),
        "hazards": hazards,
        "pitfalls": [item.pitfall_id for item in report.findings],
        "counts": report.counts,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=int, default=10_000)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "qa" / "design-review-simulation")
    args = parser.parse_args()

    started = time.perf_counter()
    with Pool(args.workers) as pool:
        results = pool.map(run_case, range(args.cases), chunksize=25)
    wall_ms = int((time.perf_counter() - started) * 1000)

    crashes = [item for item in results if item["crash"]]
    elapsed = [item["elapsed_ms"] for item in results]
    pitfall_counts = Counter(pitfall for item in results for pitfall in item["pitfalls"])
    wall_cases = [item for item in results if "wall" in item["hazards"]]
    door_cases = [item for item in results if "door" in item["hazards"]]
    wall_hits = sum("LAYOUT.WALL.OVERLAP" in item["pitfalls"] for item in wall_cases)
    door_hits = sum("LAYOUT.DOOR.SWING" in item["pitfalls"] for item in door_cases)
    summary = {
        "cases": len(results),
        "crashes": len(crashes),
        "wall_seconds": round(wall_ms / 1000, 1),
        "elapsed_ms_mean": round(statistics.mean(elapsed), 1) if elapsed else 0,
        "elapsed_ms_p95": round(statistics.quantiles(elapsed, n=20)[-1], 1) if len(elapsed) >= 20 else 0,
        "findings_per_case_mean": round(statistics.mean(len(item["pitfalls"]) for item in results), 2),
        "cases_without_findings": sum(not item["pitfalls"] for item in results),
        "top_pitfalls": dict(pitfall_counts.most_common(20)),
        "wall_push_cases": len(wall_cases),
        "wall_overlap_hits": wall_hits,
        "wall_overlap_hit_rate": round(wall_hits / len(wall_cases), 3) if wall_cases else None,
        "door_arc_cases": len(door_cases),
        "door_swing_hits": door_hits,
        "door_swing_hit_rate": round(door_hits / len(door_cases), 3) if door_cases else None,
        "crash_samples": [item["crash"] for item in crashes[:5]],
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "renovation-cases.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 1 if crashes else 0


if __name__ == "__main__":
    raise SystemExit(main())
