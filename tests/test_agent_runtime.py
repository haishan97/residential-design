from __future__ import annotations

import re

import pytest

from residential_design.agent.memory import TurnRecord
from residential_design.agent.ops import OpResult
from residential_design.agent.policy import AgentPolicy
from residential_design.agent.runtime import AgentRuntime, Trace, compose_reply_text
from residential_design.agent.tools import RemoveAssetOp, ToolContext, ToolRegistry
from residential_design.agents import AgentError, MockSemanticAgent, SemanticAgent
from residential_design.models import (
    DraftResponse,
    IntentResult,
    MessageTask,
    Point2D,
    PreviewRoom,
    ProcessStage,
    ProjectContext,
    ProjectPreview,
    ProjectSpec,
    RenderAsset,
)
from residential_design.preview import build_preview
from residential_design.rules import validate_spec
from residential_design.service import create_draft
from residential_design.store import SpecStore


class ScriptedKernel(SemanticAgent):
    """Deterministic stand-in for the LLM: scripted plans, recorded envelopes."""

    def __init__(self, plans: list[object], repairs: list[object] | None = None) -> None:
        self.plans = list(plans)
        self.repairs = list(repairs or [])
        self.plan_envelopes: list[dict] = []
        self.repair_envelopes: list[dict] = []
        self.reply_contexts: list[dict] = []

    async def extract(self, text: str) -> IntentResult:
        return IntentResult()

    async def probe(self) -> str:
        return "ok"

    async def plan_operations(self, envelope: dict) -> dict:
        self.plan_envelopes.append(envelope)
        item = self.plans.pop(0)
        if isinstance(item, Exception):
            raise item
        return item  # type: ignore[return-value]

    async def repair_operations(self, envelope: dict) -> dict:
        self.repair_envelopes.append(envelope)
        item = self.repairs.pop(0) if self.repairs else {"ops": []}
        if isinstance(item, Exception):
            raise item
        return item  # type: ignore[return-value]

    async def compose_reply(self, user_text: str, context: dict) -> str:
        self.reply_contexts.append(context)
        return "内核说明。"


async def make_project(tmp_path) -> tuple[SpecStore, DraftResponse]:
    store = SpecStore(tmp_path / "agent.db")
    store.initialize()
    draft = await create_draft(
        "105 平方米住宅，其他尽量合理",
        MockSemanticAgent(),
        agent_source="mock",
        agent_model="mock-semantic-agent-v1",
    )
    return store, store.save_initial(draft)


def preview_of(store: SpecStore, saved: DraftResponse) -> ProjectPreview:
    """Same merge order as the API: engine replay, then overlay patches."""
    preview = build_preview(saved.spec)
    for overlay in store.list_furniture_overlays(saved.spec.project_id):
        asset = next((item for item in preview.render.assets if item.id == overlay["asset_id"]), None)
        if asset is None:
            continue
        if overlay["position_x_mm"] is not None:
            asset.position = Point2D(x_mm=int(overlay["position_x_mm"]), y_mm=int(overlay["position_y_mm"]))
        if overlay["rotation_deg"] is not None:
            asset.rotation_deg = int(overlay["rotation_deg"])
    return preview


async def run(
    kernel: SemanticAgent,
    store: SpecStore,
    current: DraftResponse,
    *,
    text: str = "调整一下",
    policy: AgentPolicy | None = None,
):
    policy = policy or AgentPolicy()
    task = store.create_message_task(
        MessageTask(project_id=current.spec.project_id, base_spec_version=current.spec.spec_version)
    )
    return await AgentRuntime(kernel, policy).run_turn(
        task_id=task.id,
        text=text,
        base_spec_version=current.spec.spec_version,
        current=current,
        preview=preview_of(store, current),
        store=store,
        build_preview=lambda saved: preview_of(store, saved),
        trace=Trace(store, project_id=current.spec.project_id, task_id=task.id),
        agent_source="mock",
        agent_model="mock-semantic-agent-v1",
    )


def asset(preview: ProjectPreview, category: str) -> RenderAsset:
    return next(item for item in preview.render.assets if item.category == category and item.movable)


def events_of(store: SpecStore, project_id: str) -> list:
    task = store.get_latest_message_task(project_id)
    assert task is not None
    return store.list_process_events(project_id, task.id)


# --------------------------------------------------------------------------- the loop


async def test_full_loop_runs_repairs_commits_and_remembers(tmp_path):
    store, current = await make_project(tmp_path)
    preview = preview_of(store, current)
    sofa, table = asset(preview, "sofa"), asset(preview, "table")
    kernel = ScriptedKernel(
        plans=[
            {
                "ops": [
                    {"kind": "move_asset", "asset_id": sofa.id, "dx_mm": -100},
                    {"kind": "move_asset", "asset_id": sofa.id, "to_x_mm": table.position.x_mm, "to_y_mm": table.position.y_mm},
                    {"kind": "set_context", "floor_height_mm": 3000},
                ],
                "note": "沙发避开茶几",
            }
        ],
        repairs=[{"ops": [{"kind": "move_asset", "asset_id": sofa.id, "dy_mm": -300}]}],
    )

    # Coupling repair is exercised in test_review.py; here the op-repair loop
    # is the subject, so the turn reports regressions without a third call.
    outcome = await run(
        kernel, store, current, text="沙发挪一下，层高改3米", policy=AgentPolicy(coupling_repair_rounds=0)
    )

    assert [result.status for result in outcome.results] == ["applied", "rejected", "applied", "applied"]
    assert table.label in (outcome.results[1].conflicts_with or "")
    assert outcome.kernel_calls == 2 and outcome.changed
    assert outcome.saved.spec.spec_version == 2 and outcome.saved.spec.change_reason == "agent_ops"
    assert outcome.saved.spec.project_context.floor_height_mm == 3000
    assert [p.field_path for p in outcome.saved.spec.provenance if p.field_path.startswith("/operations/")] == [
        "/operations/1", "/operations/3", "/operations/4"
    ]
    # Raising the ceiling moved the fixtures up: the post-turn review must
    # notice the new problems and the reply must state them.
    assert outcome.review["introduced"] and "🔎 体检" in outcome.assistant_message.content

    # Transforms persist through the overlay path, i.e. exactly like a drag.
    overlays = {o["asset_id"]: o for o in store.list_furniture_overlays(current.spec.project_id)}
    assert overlays[sofa.id]["position_x_mm"] == sofa.position.x_mm - 100
    assert overlays[sofa.id]["position_y_mm"] == outcome.results[3].after["y_mm"]
    assert next(a for a in outcome.preview.render.assets if a.id == sofa.id).position.x_mm == (
        sofa.position.x_mm - 100
    )

    # The kernel observed the failure and the corrected scene before repairing.
    failed = kernel.repair_envelopes[0]["failed_ops"]
    assert failed[0]["reason"] == outcome.results[1].reason and failed[0]["conflicts_with"]
    assert kernel.repair_envelopes[0]["scene"]["assets"]
    assert "operations" in kernel.reply_contexts[0] and len(kernel.reply_contexts[0]["operations"]) == 4

    # A real trace: pre-turn review, round header + one event per op for both
    # rounds, coupling check, commit, reply, memory.
    events = events_of(store, current.spec.project_id)
    assert [event.stage.value for event in events] == [
        "reviewing",
        "planning",
        "running_ops", "running_ops", "running_ops", "running_ops",
        "repairing",
        "running_ops", "running_ops",
        "reviewing",
        "coupling_check",
        "committing",
        "replying",
        "compacting_memory",
    ]
    op_events = [event for event in events if event.stage == ProcessStage.RUNNING_OPS and "op" in event.metadata]
    assert [event.status for event in op_events] == ["complete", "failed", "complete", "complete"]
    assert all(event.status == "complete" for event in events if event not in op_events)
    assert events[0].metadata["counts"]["fail"] >= 0 and "walkway_mm" in events[0].metadata["rooms"][0]
    planning = next(event for event in events if event.stage == ProcessStage.PLANNING)
    assert planning.metadata["proposed"] == 3 and planning.metadata["note"] == "沙发避开茶几"
    coupling = next(event for event in events if event.stage == ProcessStage.COUPLING_CHECK)
    assert re.fullmatch(r"解决 \d+ / 新增 \d+ / 仍存在 \d+.*", coupling.detail)

    # Memory: the turn record and digest are persisted; the envelope was bounded.
    turns = store.list_agent_turns(current.spec.project_id, limit=10)
    record = TurnRecord.model_validate_json(turns[0])
    assert record.turn == 1 and len(record.ops) == 4 and "内核说明。" in record.reply
    assert record.review["introduced"] == outcome.review["introduced"]
    assert store.get_agent_digest(current.spec.project_id) is not None
    envelope = kernel.plan_envelopes[0]
    assert envelope["max_ops"] == 8 and envelope["memory"]["recent_turns"] == []
    assert any(item["id"] == sofa.id for item in envelope["scene"]["assets"])
    assert "known_issues" in envelope and envelope["review_rules"]
    assert outcome.context_chars < 6_000


async def test_all_rejected_turn_keeps_the_spec_version_and_is_still_remembered(tmp_path):
    store, current = await make_project(tmp_path)
    kernel = ScriptedKernel(plans=[{"ops": [{"kind": "move_asset", "asset_id": "ghost", "dx_mm": 100}]}])

    outcome = await run(kernel, store, current, text="移动那张不存在的桌子")

    assert outcome.results[0].status == "rejected" and "ghost" in outcome.results[0].reason
    assert not outcome.changed and outcome.saved.spec.spec_version == 1
    assert len(store.list_versions(current.spec.project_id)) == 1
    assert "1 项未执行" in outcome.assistant_message.content
    assert len(store.list_agent_turns(current.spec.project_id, limit=5)) == 1
    assert len(store.list_messages(current.spec.project_id)) == 2


async def test_plan_is_capped_to_the_budget_and_parse_errors_are_reported(tmp_path):
    store, current = await make_project(tmp_path)
    kernel = ScriptedKernel(
        plans=[
            {
                "ops": [
                    {"kind": "add_asset", "category": "table_lamp", "room_name": "客厅"},
                    {"kind": "warp_space"},
                    {"kind": "set_context", "floor_height_mm": 3000},
                    {"kind": "set_context", "bathroom_count": 2},
                ]
            }
        ]
    )

    outcome = await run(kernel, store, current, policy=AgentPolicy(max_ops_per_turn=2, max_repair_rounds=0))

    assert len(outcome.ops) == 2 and [r.status for r in outcome.results] == ["applied", "applied"]
    events = events_of(store, current.spec.project_id)
    planning = next(event for event in events if event.stage.value == "planning")
    assert planning.metadata["proposed"] == 4 and "截断 1 项" in planning.detail
    assert any(e.title == "无法解析的操作" and e.status == "failed" for e in events)


async def test_policy_can_switch_off_destructive_tools(tmp_path):
    store, current = await make_project(tmp_path)
    sofa = asset(preview_of(store, current), "sofa")
    kernel = ScriptedKernel(plans=[{"ops": [{"kind": "remove_asset", "asset_id": sofa.id}]}])

    outcome = await run(kernel, store, current, policy=AgentPolicy(allow_remove=False))

    assert outcome.results[0].status == "rejected"
    assert outcome.results[0].reason == "该操作类型已被策略禁用"
    assert any(a.id == sofa.id for a in outcome.preview.render.assets)


async def test_kernel_failure_leaves_a_failed_planning_event_and_no_write(tmp_path):
    store, current = await make_project(tmp_path)
    kernel = ScriptedKernel(plans=[AgentError("kernel down")])

    with pytest.raises(AgentError):
        await run(kernel, store, current)

    events = events_of(store, current.spec.project_id)
    # The pre-turn review ran before the kernel was called; planning failed.
    assert [event.stage.value for event in events] == ["reviewing", "planning"]
    assert events[1].status == "failed"
    assert len(store.list_versions(current.spec.project_id)) == 1
    assert not store.list_furniture_overlays(current.spec.project_id)


# --------------------------------------------------------------------------- id addressing across turns


async def test_add_then_remove_by_id_replays_precisely_and_feeds_the_hot_tier(tmp_path):
    store, current = await make_project(tmp_path)
    first = await run(ScriptedKernel(plans=[{"ops": [{"kind": "add_asset", "category": "table_lamp", "room_name": "客厅"}]}]), store, current)
    lamp_id = first.results[0].target_asset_id
    assert first.results[0].status == "applied" and lamp_id
    assert any(a.id == lamp_id for a in first.preview.render.assets)

    second_kernel = ScriptedKernel(plans=[{"ops": [{"kind": "remove_asset", "asset_id": lamp_id}]}])
    second = await run(second_kernel, store, first.saved)

    assert second.results[0].status == "applied"
    assert not any(a.id == lamp_id for a in second.preview.render.assets)
    assert any(a.category == "sofa" for a in second.preview.render.assets)
    # Turn 2's envelope carried turn 1 verbatim in the hot tier.
    assert second_kernel.plan_envelopes[0]["memory"]["recent_turns"] == [
        {
            "turn": 1,
            "user": "调整一下",
            "ops": ["新增 table_lamp@客厅"],
            "outcome": [f"✓ {first.results[0].summary}"],
        }
    ]


# --------------------------------------------------------------------------- unit level


def _sofa(identifier: str, room: str) -> RenderAsset:
    return RenderAsset(
        id=identifier, catalog_id="sofa_3seat_modern", label="三人沙发", category="sofa",
        position=Point2D(x_mm=1000, y_mm=1000), width_mm=2400, depth_mm=950, height_mm=800,
        material_id="mat_linen_warm", room_name=room,
    )


def _context(assets: list[RenderAsset]) -> ToolContext:
    return ToolContext(
        project_id="p",
        spec=ProjectSpec(source_text="x", project_context=ProjectContext()),
        assets=assets,
        rooms=[
            PreviewRoom(
                id="room_living", name="客厅", type="living_room",
                boundary=[Point2D(x_mm=0, y_mm=0), Point2D(x_mm=5000, y_mm=0), Point2D(x_mm=5000, y_mm=5000), Point2D(x_mm=0, y_mm=5000)],
            ),
            PreviewRoom(
                id="room_master", name="主卧", type="bedroom",
                boundary=[Point2D(x_mm=5000, y_mm=0), Point2D(x_mm=10000, y_mm=0), Point2D(x_mm=10000, y_mm=5000), Point2D(x_mm=5000, y_mm=5000)],
            ),
        ],
        openings=[],
        width_mm=10000,
        height_mm=8000,
        policy=AgentPolicy(),
    )


def test_ambiguous_target_is_rejected_with_candidate_ids_and_a_room_narrows_it():
    ctx = _context([_sofa("sofa_a", "客厅"), _sofa("sofa_b", "主卧")])
    registry = ToolRegistry()

    ambiguous = registry.run_one(1, RemoveAssetOp(kind="remove_asset", category="沙发"), ctx)
    assert ambiguous.status == "rejected"
    assert "sofa_a" in ambiguous.reason and "sofa_b" in ambiguous.reason
    assert len(ctx.assets) == 2

    narrowed = registry.run_one(2, RemoveAssetOp(kind="remove_asset", category="沙发", room_name="主卧"), ctx)
    assert narrowed.status == "applied" and narrowed.target_asset_id == "sofa_b"
    assert [item.id for item in ctx.assets] == ["sofa_a"]
    assert ctx.spec.object_intents[-1].parameters == {"action": "remove", "asset_id": "sofa_b"}


def test_compose_reply_text_groups_by_status_and_never_hides_a_rejection():
    spec = ProjectSpec(source_text="x", project_context=ProjectContext())
    saved = DraftResponse(spec=spec, questions=[], validation=validate_spec(spec), provider_source="m", model="m")
    results = [
        OpResult(op_index=1, kind="move_asset", status="applied", summary="A 移动完成"),
        OpResult(op_index=2, kind="add_asset", status="rejected", summary="新增 table：与「茶几」重叠", reason="与「茶几」重叠"),
        OpResult(op_index=3, kind="rotate_asset", status="noop", summary="C 已是 90°"),
    ]

    lines = compose_reply_text(results, saved).split("\n")

    assert lines[:4] == [
        "已完成：A 移动完成",
        "无需变更：C 已是 90°",
        "1 项未执行，方案保持原状：",
        "- 新增 table：与「茶几」重叠",
    ]
    assert compose_reply_text([], saved).startswith("本轮没有需要落地的修改")
