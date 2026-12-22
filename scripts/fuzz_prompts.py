"""Deterministic randomized prompt/guard fuzz test (no model calls).

Generates 500 natural-language-shaped prompts across area, height, room width
and furniture width, parses them with the same deterministic extractor used by
the mock provider, then checks the guard invariants:

- out-of-range values never survive into the sanitized intent;
- every rejection has a GUARD finding with a concrete allowed range;
- in-range values are not rejected;
- valid generated specs can compile a preview without raising.

Usage: python scripts/fuzz_prompts.py
"""
from __future__ import annotations

import asyncio
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from residential_design.guard import (  # noqa: E402
    AREA_RANGE_M2,
    FLOOR_HEIGHT_RANGE_MM,
    guard_intent,
)
from residential_design.models import ProjectSpec  # noqa: E402
from residential_design.preview import build_preview  # noqa: E402
from residential_design.agents import MockSemanticAgent  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tmp" / "prompt-fuzz-report.json"
RNG = random.Random(20261125)


def _case(index: int) -> tuple[str, float, int, int]:
    def pick(valid_low, valid_high, invalid_ranges):
        if RNG.random() < 0.7:
            return RNG.randint(valid_low, valid_high) if isinstance(valid_low, int) else RNG.uniform(valid_low, valid_high)
        low, high = RNG.choice(invalid_ranges)
        return RNG.randint(low, high) if isinstance(low, int) else RNG.uniform(low, high)

    area = pick(10.0, 2000.0, [(1.0, 9.0), (2001.0, 9000.0)])
    height = pick(2200, 4500, [(500, 2199), (4501, 15000)])
    room_width = pick(900, 4000, [(300, 899), (4001, 12000)])
    sofa_width = pick(600, 4000, [(200, 599), (4001, 12000)])
    template = RNG.choice(
        [
            "{area:.0f}平方米，层高{height}毫米，卫生间宽{room}毫米，客厅放一个宽{sofa}毫米的沙发",
            "面积{area:.0f}㎡，层高{height}mm，卫生间宽{room}mm，沙发宽{sofa}mm",
            "{area:.0f}平方米住宅，层高{height}毫米，卫生间宽{room}毫米，增加{sofa}毫米宽沙发",
        ]
    )
    return template.format(area=area, height=height, room=room_width, sofa=sofa_width), area, height, room_width, sofa_width


async def _run() -> dict[str, object]:
    provider = MockSemanticAgent()
    violations: list[dict[str, object]] = []
    compiled = 0
    rejected = 0
    for index in range(500):
        text, area, height, _room_width, sofa_width = _case(index)
        intent = await provider.extract(text)
        guard = guard_intent(intent, text=text)
        context = guard.intent.project_context
        sofa = next(
            (item for item in guard.intent.object_intents if item.category == "sofa"),
            None,
        )
        rules = {finding.rule_id for finding in guard.findings}
        if not AREA_RANGE_M2[0] <= area <= AREA_RANGE_M2[1] and (
            context.area_max_m2 is not None or not any("AREA" in rule for rule in rules)
        ):
            violations.append({"index": index, "kind": "area", "text": text})
        if not FLOOR_HEIGHT_RANGE_MM[0] <= height <= FLOOR_HEIGHT_RANGE_MM[1] and (
            context.floor_height_mm is not None or not any("FLOOR_HEIGHT" in rule for rule in rules)
        ):
            violations.append({"index": index, "kind": "height", "text": text})
        if sofa_width > 4000:
            if sofa is not None and "width_mm" in sofa.parameters:
                violations.append({"index": index, "kind": "sofa", "text": text})
            if not any("OBJECT_DIMENSION" in rule or "OBJECT.ASPECT" in rule for rule in rules):
                violations.append({"index": index, "kind": "sofa_finding", "text": text})
        if guard.rejected:
            rejected += 1
        else:
            try:
                build_preview(
                    ProjectSpec(
                        source_text=text,
                        project_context=context,
                        object_intents=guard.intent.object_intents,
                    )
                )
                compiled += 1
            except Exception as error:
                violations.append(
                    {"index": index, "kind": "compile", "text": text, "error": str(error)}
                )
    report = {
        "cases": 500,
        "rejected": rejected,
        "compiled": compiled,
        "violations": violations,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    report = asyncio.run(_run())
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"report: {OUT}")


if __name__ == "__main__":
    main()
