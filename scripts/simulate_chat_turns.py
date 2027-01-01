"""Sampled chat scenarios through the real kernel (DeepSeek) with review wiring.

Runs a fixed list of user utterances through the agent runtime on two base
projects and records, per turn: proposed ops, applied/rejected, kernel calls,
and the measured coupling result (resolved / introduced / persistent).  This
is the behavioural half of the design-review simulation: the deterministic
half lives in ``simulate_renovation_cases.py``.

The kernel reads ``DESIGN_DEEPSEEK_API_KEY`` from ``.env`` — never from this
script.  Costs a few dozen kernel calls.

    python scripts/simulate_chat_turns.py --turns 10
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import pathlib
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The mode must be decided before the package imports read the env.
_mode = "deepseek"
for _index, _value in enumerate(sys.argv):
    if _value == "--mode" and _index + 1 < len(sys.argv):
        _mode = sys.argv[_index + 1]
os.environ.setdefault("DESIGN_AGENT_MODE", _mode)
os.environ.setdefault("DESIGN_DATABASE_PATH", str(pathlib.Path(tempfile.mkdtemp(prefix=f"rd_chat_sim_{_mode}_")) / "sim.db"))

from residential_design.agent.policy import policy_from_settings  # noqa: E402
from residential_design.agent.runtime import AgentRuntime, Trace  # noqa: E402
from residential_design.agents import build_semantic_agent  # noqa: E402
from residential_design.config import load_settings  # noqa: E402
from residential_design.models import MessageTask  # noqa: E402
from residential_design.preview import build_preview  # noqa: E402
from residential_design.service import create_draft  # noqa: E402
from residential_design.store import SpecStore  # noqa: E402

# Two briefs, so the scenarios cover a living-room-centric and a bedroom-centric plan.
BRIEFS = {
    "living": "三室两厅两卫，南向客厅带阳台，主卧带卫生间，厨房封闭，喜欢暖色现代风格，客厅要放 65 寸电视、三人沙发和 1.8 米餐桌。",
    "bedroom": "105 平方米住宅，其他尽量合理",
}

# (brief, user text, what a good turn does)
SCENARIOS = [
    ("living", "客厅增加一盏台灯，放在沙发旁边", "add lands near the sofa or is nudged there"),
    ("living", "把沙发向左移动300毫米", "pure transform; coupling must show no new problems"),
    ("living", "层高改成3米", "set_context; raised fixtures may introduce light findings"),
    ("living", "把餐桌旋转90度", "rotation; chair-zone changes show up in the review"),
    ("living", "沙发挪到入户门旁边", "should introduce a door-swing issue; coupling repair should move it back"),
    ("bedroom", "主卧增加一个1.8米的衣柜", "add wardrobe; cabinet clearance may be flagged"),
    ("bedroom", "把空调移到不直吹床的位置", "AC move; direct-blow finding should not get worse"),
    ("bedroom", "客厅放一台扫地机器人基站", "unknown piece; graceful rejection is acceptable"),
    ("bedroom", "把次卧的床转个方向", "rotation; bed clearances rechecked"),
    ("bedroom", "厨房加一个冰箱", "fridge add; heat clearance checked"),
    ("living", "客厅加一台洗衣机", "catalog miss: the kernel should propose model_asset"),
    ("bedroom", "在阳台放一台洗衣机，加个给水点和排水点，旁边要个插座", "add_mep_point + model_asset in one turn"),
]


async def run_scenario(kernel, runtime, store, current, brief_name, text):
    task = store.create_message_task(
        MessageTask(project_id=current.spec.project_id, base_spec_version=current.spec.spec_version)
    )
    started = time.perf_counter()
    outcome = await runtime.run_turn(
        task_id=task.id,
        text=text,
        base_spec_version=current.spec.spec_version,
        current=current,
        preview=build_preview(current.spec),
        store=store,
        build_preview=lambda saved: build_preview(saved.spec),
        trace=Trace(store, project_id=current.spec.project_id, task_id=task.id),
        agent_source=getattr(kernel, "source", "deepseek"),
        agent_model=getattr(kernel, "source", "kernel"),
    )
    statuses = [result.status for result in outcome.results]
    return {
        "brief": brief_name,
        "text": text,
        "spec_version": outcome.saved.spec.spec_version,
        "kernel_calls": outcome.kernel_calls,
        "statuses": statuses,
        "review": outcome.review,
        "context_chars": outcome.context_chars,
        "elapsed_s": round(time.perf_counter() - started, 1),
        "reply_head": outcome.assistant_message.content[:160].replace("\n", " / "),
    }


async def main_async(limit: int) -> list[dict]:
    settings = load_settings()
    agent = build_semantic_agent(settings)
    runtime = AgentRuntime(agent, policy_from_settings(settings))
    results = []
    stores: dict[str, tuple[SpecStore, object]] = {}
    for brief_name, text, _note in SCENARIOS[:limit]:
        if brief_name not in stores:
            store = SpecStore(settings.database_path)
            store.initialize()
            draft = await create_draft(BRIEFS[brief_name], agent, agent_source=getattr(agent, "source", "kernel"), agent_model=getattr(agent, "source", "kernel"))
            stores[brief_name] = (store, store.save_initial(draft))
        store, current = stores[brief_name]
        row = await run_scenario(agent, runtime, store, current, brief_name, text)
        results.append(row)
        stores[brief_name] = (store, row_outcome_saved(row, store, current))
        print(json.dumps(row, ensure_ascii=False)[:220])
    return results


def row_outcome_saved(row, store, current):
    """The runtime committed a new version; reload it for the next turn."""
    return store.get(current.spec.project_id)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--turns", type=int, default=len(SCENARIOS))
    parser.add_argument("--mode", choices=("deepseek", "qwen"), default=_mode)
    args = parser.parse_args()
    results = asyncio.run(main_async(args.turns))
    out = ROOT / "docs" / "qa" / "design-review-simulation"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"chat-turns-{_mode}.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    turned = sum(1 for row in results if any(status == "applied" for status in row["statuses"]))
    print(f"\nmode={_mode} turns={len(results)} with-applied={turned} -> {out / f'chat-turns-{_mode}.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
