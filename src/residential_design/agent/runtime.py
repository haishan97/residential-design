"""The agent runtime: plan → run → observe → repair → commit → compact → reply.

The kernel (the external LLM) only *proposes* typed operations.  This runtime
owns the loop:

1. build a bounded context envelope (tiered memory + compact scene snapshot);
2. ask the kernel for a plan; parse it tolerantly and cap it to the budget;
3. run the plan through the tool registry against a working copy, recording a
   structured result for every op;
4. if anything was rejected and the repair budget allows, hand the failures
   back to the kernel and run the corrected ops;
5. commit: overlay patches through the same path the viewport drag uses, and
   one new spec version for a turn that changed something;
6. compose the reply from the *actual* results (deterministic text, polished
   by the kernel when available);
7. compact conversation memory and persist the turn record.

Every step emits a real ``ProcessEvent``: the trace is the agent's behaviour,
not a fixed label list for a linear pipeline.
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from ..agents import AgentError, SemanticAgent, current_agent_usage
from ..catalog import load_asset_catalog
from ..clarification import select_questions
from ..models import (
    DraftResponse,
    MessageRole,
    Origin,
    Point2D,
    PreviewOpening,
    PreviewRoom,
    ProcessEvent,
    ProcessStage,
    ProjectMessage,
    ProjectPreview,
    Provenance,
    RenderAsset,
)
from ..review.knowledge import Pitfall, advisory_for, pitfall, pitfall_summary
from ..review.models import ReviewDiff, ReviewFinding, ReviewReport
from ..review.service import diff_reviews, known_issues_for_envelope, review_design
from ..rules import validate_spec
from ..service import MAX_SOURCE_TEXT_CHARS
from ..store import SpecStore
from .memory import (
    AgentMemory,
    MemoryDigest,
    TurnRecord,
    build_memory_view,
    compact,
    view_size_chars,
)
from .ops import OpResult, op_label, op_to_dict, parse_plan
from .policy import AgentPolicy
from .tools import ToolContext, ToolRegistry


logger = logging.getLogger(__name__)

REPLY_CONSTRAINTS: tuple[str, ...] = (
    "you proposed operations; the deterministic engine ran them; the operation results are the ground truth",
    "never claim a rejected or missing operation was applied, and quote its reason when you mention it",
    "geometry, collision, catalog and norms come from the engine; do not invent coordinates or product ids",
    "catalog placeholders are not confirmed product selections",
    "CAD door and window coordinates are immutable source facts",
    "answer in the user's language, briefly, like a professional interior designer reporting changes",
    "the review block (已解决 / 新增 / 仍存在) is measured by the engine; mention it as is, never soften a fail",
)

REVIEW_RULES: tuple[str, ...] = (
    "known_issues are problems the deterministic review measured before this turn; do not make any of them worse",
    "when the user asks to fix an issue, prefer the fix text of the matching known_issue",
    "advisory items cannot be seen in geometry; mention the relevant ones briefly when they concern what the user is doing",
)

# Detectors whose findings the agent's tools (move / rotate / add / remove) can
# actually change.  Context-only regressions (sockets, daylight, lux levels)
# are reported in the reply but never spend a kernel repair round.
_TOOL_ACTIONABLE = frozenset(
    {
        "walkway_width",
        "door_swing",
        "wall_overlap",
        "bed_clearance",
        "cabinet_clearance",
        "dining_pullout",
        "sofa_coffee_gap",
        "tv_distance",
        "bed_toilet_wall",
        "door_facing",
        "fridge_clearance",
        "curtain_cabinet",
        "socket_covered",
        "ac_direct_blow",
        "ac_blocked",
        "airflow_coverage",
        "robot_under_furniture",
        "robot_passage",
        "robot_reach",
        "robot_dock",
    }
)


@dataclass
class TurnOutcome:
    """Everything the API layer needs after one agent turn."""

    changed: bool
    saved: DraftResponse
    preview: ProjectPreview
    ops: list[Any]
    results: list[OpResult]
    user_message: ProjectMessage
    assistant_message: ProjectMessage
    kernel_calls: int
    context_chars: int
    memory_tiers: dict[str, int]
    agent_source: str | None
    agent_model: str | None
    # Coupling result of the turn: resolved / introduced / persistent pitfall
    # ids plus the advisory items surfaced to the user.
    review: dict[str, Any] = field(default_factory=dict)


class Trace:
    """Writes the process trace of one message task to the store.

    ``store=None`` yields an in-memory trace for callers that run a turn
    without a message task (the synchronous messages endpoint).
    """

    def __init__(self, store: SpecStore | None, *, project_id: str, task_id: str = "") -> None:
        self.store = store
        self.project_id = project_id
        self.task_id = task_id

    def start(
        self, stage: ProcessStage, title: str, detail: str, metadata: dict[str, Any] | None = None
    ) -> ProcessEvent:
        event = ProcessEvent(
            project_id=self.project_id,
            task_id=self.task_id,
            stage=stage,
            status="running",
            title=title,
            detail=detail,
            metadata=metadata or {},
        )
        return self.store.add_process_event(event) if self.store else event

    def finish(
        self,
        event: ProcessEvent,
        status: str,
        detail: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ProcessEvent:
        merged = {**event.metadata, **(metadata or {})}
        if self.store is None:
            event.status = status  # type: ignore[assignment]
            event.detail = detail or event.detail
            event.metadata = merged
            return event
        return self.store.update_process_event(event, status=status, detail=detail or event.detail, metadata=merged)

    def point(
        self,
        stage: ProcessStage,
        status: str,
        title: str,
        detail: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        event = self.start(stage, title, detail, metadata)
        self.finish(event, status)


class AgentRuntime:
    def __init__(
        self,
        agent: SemanticAgent,
        policy: AgentPolicy,
        registry: ToolRegistry | None = None,
    ) -> None:
        self.agent = agent
        self.policy = policy
        self.registry = registry or ToolRegistry()

    async def run_turn(
        self,
        *,
        task_id: str,
        text: str,
        base_spec_version: int,
        current: DraftResponse,
        preview: ProjectPreview,
        store: SpecStore,
        build_preview: Callable[[DraftResponse], ProjectPreview],
        trace: Trace,
        agent_source: str,
        agent_model: str,
    ) -> TurnOutcome:
        policy = self.policy
        project_id = current.spec.project_id
        # Persisted transforms (drag or earlier agent moves) are merged here, not
        # trusted to the caller's preview builder: the runtime must reason about
        # the scene as it currently stands.
        preview = with_overlays(preview, store.list_furniture_overlays(project_id))

        # 0. Pre-turn health check: what is already wrong with the scene, so the
        # kernel plans against reality instead of a clean-sheet assumption.
        review_before = await self._review(preview, trace, project_id, phase="操作前体检") if policy.review_enabled else None

        # 1. Bounded context envelope: tiered memory + compact scene snapshot.
        memory = load_memory(store, project_id, policy)
        view = build_memory_view(
            memory, policy, facts=fact_lines(current.spec), preferences=list(current.spec.explicit_preferences)
        )
        snapshot = scene_snapshot(
            preview.render.assets, preview.render.rooms, preview.construction.openings,
            preview.width_mm, preview.height_mm, policy,
        )
        context_chars = view_size_chars(view) + len(json.dumps(snapshot, ensure_ascii=False))
        tiers = {
            "hot_turns": len(memory.hot(policy)),
            "warm_turns": len(memory.warm(policy)),
            "digest_turns": len(memory.digest.entries),
            "archived_turns": memory.digest.archive.turns,
        }
        envelope: dict[str, Any] = {
            "role": "You are the planning kernel of a residential design workbench. "
            "Translate the user's request into typed operations on the scene. "
            "Address existing pieces by asset_id from the scene snapshot whenever possible.",
            "memory": view,
            "scene": snapshot,
            "user_text": text,
            "tools": [kind for kind in self.registry.kinds() if policy.tool_enabled(kind)],
            # What can actually be added: the kernel picks ids from this list.
            "catalog": catalog_summary(),
            "max_ops": policy.max_ops_per_turn,
            "norms": {
                "coordinates_in_mm": True,
                "relative_move_limit_mm": 10_000,
                "floor_height_mm": [2_200, 4_500],
                "quantity": [1, 12],
                "catalog_miss": "when the user asks for a piece the catalog cannot serve "
                "(e.g. 洗衣机/冰箱/洗碗机 — anything the catalog list lacks), propose model_asset "
                "with a matching category instead of failing; do not use it for pieces the catalog has. "
                "When that piece needs water/drain/power the room lacks, also propose add_mep_point "
                "(system=cold_water/drainage/power, near_asset_id=the piece) so it can be placed honestly",
            },
        }
        if review_before is not None:
            envelope["known_issues"] = known_issues_for_envelope(review_before)
            envelope["review_rules"] = list(REVIEW_RULES)
        pre_advisory = advisory_for(text, limit=3)
        if pre_advisory:
            envelope["advisory"] = [pitfall_summary(item) for item in pre_advisory]
        context_chars = view_size_chars(view) + len(json.dumps({**snapshot, "known_issues": envelope.get("known_issues", [])}, ensure_ascii=False))

        # 2. Plan.
        event = trace.start(
            ProcessStage.PLANNING,
            "规划操作",
            f"向推理内核发送压缩上下文（{context_chars} 字符：hot {tiers['hot_turns']} / "
            f"warm {tiers['warm_turns']} / 摘要 {tiers['digest_turns']} / 归档 {tiers['archived_turns']} 轮）。",
            {"model": agent_model, "provider_source": agent_source, **tiers},
        )
        try:
            raw_plan = await self.agent.plan_operations(envelope)
        except AgentError:
            trace.finish(event, "failed", "推理内核规划请求失败。")
            raise
        actual_source, actual_model = current_agent_usage(agent_source, agent_model)
        ops, errors = parse_plan(raw_plan) if isinstance(raw_plan, dict) else ([], ["内核返回的不是对象"])
        dropped = ops[policy.max_ops_per_turn :]
        ops = ops[: policy.max_ops_per_turn]
        note = str(raw_plan.get("note") or "")[:300] if isinstance(raw_plan, dict) else ""
        detail = f"内核提出 {len(ops)} 项操作"
        if dropped:
            detail += f"，超出单轮预算 {policy.max_ops_per_turn}，截断 {len(dropped)} 项"
        if errors:
            detail += f"，{len(errors)} 项无法解析"
        trace.finish(
            event, "complete", detail,
            {"model": actual_model, "provider_source": actual_source, "note": note,
             "proposed": len(ops) + len(dropped) + len(errors), "parse_errors": errors},
        )
        kernel_calls = 1

        # 3 + 4. Run, observe, repair (bounded).
        ctx = ToolContext(
            project_id=project_id,
            spec=current.spec,
            assets=preview.render.assets,
            rooms=preview.render.rooms,
            openings=preview.construction.openings,
            width_mm=preview.width_mm,
            height_mm=preview.height_mm,
            policy=policy,
            walls=preview.construction.walls,
            mep_points=preview.mep.points,
        )
        all_ops: list[Any] = []
        all_results: list[OpResult] = []
        round_index = 0
        while True:
            modeling_ops = [op for op in ops if getattr(op, "kind", "") == "model_asset"]
            modeling_event = None
            if modeling_ops:
                modeling_event = trace.start(
                    ProcessStage.MODELING,
                    f"自主建模（{len(modeling_ops)} 件）",
                    "参数化几何 → 贴图 → 水管感知布置。",
                    {"steps": ["参数化几何", "贴图", "水管感知布置"], "progress": 0},
                )
            results = self.registry.run(ops, ctx, text=text)
            if modeling_event is not None:
                modeled = [
                    result.after.get("modeling_steps") or []
                    for result in results
                    if result.kind == "model_asset" and result.after
                ]
                progress = 100 if all(len(steps) >= 3 for steps in modeled) and modeled else (50 if modeled else 0)
                applied_count = sum(1 for result in results if result.kind == "model_asset" and result.status == "applied")
                trace.finish(
                    modeling_event,
                    "complete" if applied_count == len(modeling_ops) else "failed",
                    f"{applied_count}/{len(modeling_ops)} 件建模完成" if applied_count else "建模未完成",
                    {"progress": progress, "steps": ["参数化几何", "贴图", "水管感知布置"], "applied": applied_count},
                )
            # Op indices are per round; make them global so trace, provenance
            # and the repair envelope can address any op of the turn.
            offset = len(all_ops)
            for result in results:
                result.op_index += offset
            self._trace_ops(trace, round_index, ops, results, errors)
            all_ops.extend(ops)
            all_results.extend(results)
            errors = []
            rejected = [result for result in results if result.status == "rejected"]
            if not rejected or round_index >= policy.max_repair_rounds:
                break
            round_index += 1
            event = trace.start(
                ProcessStage.REPAIRING,
                f"修复被拒操作（第 {round_index} 轮）",
                f"{len(rejected)} 项被拒，携带原因与最新场景请求内核修正。",
                {"rejected": [result.op_index for result in rejected]},
            )
            try:
                raw_repair = await self.agent.repair_operations(
                    {
                        "user_text": text,
                        "scene": scene_snapshot(
                            ctx.assets, ctx.rooms, ctx.openings, ctx.width_mm, ctx.height_mm, policy
                        ),
                        "failed_ops": [
                            {
                                "op": op_to_dict(all_ops[result.op_index - 1]),
                                "reason": result.reason,
                                "conflicts_with": result.conflicts_with,
                            }
                            for result in rejected
                        ],
                        "applied_ops": [
                            {"op": op_to_dict(all_ops[result.op_index - 1]), "summary": result.summary}
                            for result in results
                            if result.status == "applied"
                        ],
                        "max_ops": policy.max_ops_per_turn,
                    }
                )
            except AgentError:
                trace.finish(event, "failed", "推理内核修复请求失败，保留已生效操作。")
                break
            kernel_calls += 1
            ops, errors = parse_plan(raw_repair) if isinstance(raw_repair, dict) else ([], ["内核返回的不是对象"])
            ops = ops[: policy.max_ops_per_turn]
            trace.finish(event, "complete", f"内核修正为 {len(ops)} 项操作" if ops else "内核未提出修正")

        # 4b. Coupling check: review the scene the operations produced and
        # compare with the pre-turn review.  Anything the turn itself broke
        # goes back to the kernel once (bounded) before anything is committed.
        delta: ReviewDiff | None = None
        if review_before is not None:
            coupling_round = 0
            while True:
                review_after = await self._review(
                    await asyncio.to_thread(self._candidate_preview, build_preview, current, ctx, store),
                    trace,
                    project_id,
                    phase="操作后耦合检查",
                )
                if review_after is None:
                    break
                delta = diff_reviews(review_before, review_after)
                blocking = delta.introduced_blocking()
                actionable = [item for item in blocking if item.detector in _TOOL_ACTIONABLE]
                event = trace.start(ProcessStage.COUPLING_CHECK, "耦合检查", "对比操作前后的体检结果。")
                trace.finish(
                    event,
                    "complete",
                    delta.summary + (f"，其中 {len(blocking)} 项为 fail/warning" if blocking else ""),
                    {
                        "resolved": [item.compact() for item in delta.resolved],
                        "introduced": [item.compact() for item in delta.introduced],
                        "persistent_blocking": len([item for item in delta.persistent if item.severity != "suggestion"]),
                        "regressions": len(blocking),
                    },
                )
                if not actionable or coupling_round >= policy.coupling_repair_rounds or not applied_so_far(all_results):
                    break
                coupling_round += 1
                event = trace.start(
                    ProcessStage.REPAIRING,
                    f"修复本次操作新增的问题（第 {coupling_round} 轮）",
                    f"{len(actionable)} 项可由家具摆位解决的新增问题，携带位置与整改建议请求内核修正。",
                    {"introduced": [item.pitfall_id for item in actionable]},
                )
                try:
                    raw_fix = await self.agent.repair_operations(
                        {
                            "user_text": text,
                            "task": "The last operations introduced the problems in introduced_issues. "
                            "Propose operations that remove them while keeping the user's request satisfied. "
                            "Prefer moving the piece you just placed; never move a piece the user did not mention.",
                            "scene": scene_snapshot(
                                ctx.assets, ctx.rooms, ctx.openings, ctx.width_mm, ctx.height_mm, policy
                            ),
                            "introduced_issues": [
                                {**item.compact(), "object_ids": item.object_ids, "fix": item.fix}
                                for item in actionable
                            ],
                            "applied_ops": [
                                {"op": op_to_dict(all_ops[result.op_index - 1]), "summary": result.summary}
                                for result in all_results
                                if result.status == "applied"
                            ],
                            "max_ops": policy.max_ops_per_turn,
                        }
                    )
                except AgentError:
                    trace.finish(event, "failed", "推理内核修复请求失败，新增问题将在回复中如实报告。")
                    break
                kernel_calls += 1
                ops, errors = parse_plan(raw_fix) if isinstance(raw_fix, dict) else ([], ["内核返回的不是对象"])
                ops = ops[: policy.max_ops_per_turn]
                if not ops:
                    trace.finish(event, "complete", "内核未提出修复操作")
                    break
                trace.finish(event, "complete", f"内核提出 {len(ops)} 项修复操作")
                results = self.registry.run(ops, ctx, text=text)
                offset = len(all_ops)
                for result in results:
                    result.op_index += offset
                self._trace_ops(trace, round_index + coupling_round, ops, results, errors)
                all_ops.extend(ops)
                all_results.extend(results)

        # 5. Commit.
        applied = [result for result in all_results if result.status == "applied"]
        event = trace.start(
            ProcessStage.COMMITTING,
            "提交方案",
            f"{len(applied)}/{len(all_results)} 项操作生效，{len(ctx.overlays)} 个覆盖层补丁。",
        )
        if applied:
            for patch in ctx.overlays.values():
                await asyncio.to_thread(
                    store.upsert_furniture_overlay,
                    project_id,
                    patch.asset_id,
                    position_x_mm=patch.position_x_mm,
                    position_y_mm=patch.position_y_mm,
                    rotation_deg=patch.rotation_deg,
                    finish_material_id=patch.finish_material_id,
                )
            spec = ctx.spec
            spec.parent_version = current.spec.spec_version
            spec.spec_version = current.spec.spec_version + 1
            spec.change_reason = "agent_ops"
            spec.created_at = datetime.now(UTC)
            merged_source = f"{spec.source_text}\n{text}" if spec.source_text else text
            spec.source_text = merged_source[-MAX_SOURCE_TEXT_CHARS:]
            spec.provenance.extend(
                Provenance(
                    field_path=f"/operations/{result.op_index}",
                    origin=Origin.USER_EXPLICIT,
                    evidence=f"{op_label(all_ops[result.op_index - 1])}：{result.summary}",
                )
                for result in applied
            )
            updated = DraftResponse(
                spec=spec,
                questions=select_questions(spec, limit=3),
                validation=validate_spec(spec),
                provider_source=actual_source or agent_source,
                model=actual_model or agent_model,
            )
            saved = await asyncio.to_thread(
                store.append, updated, expected_latest_version=base_spec_version
            )
        else:
            saved = current
        preview_after = with_overlays(build_preview(saved), store.list_furniture_overlays(project_id))
        trace.finish(
            event,
            "complete",
            f"已提交 v{saved.spec.spec_version}" if applied else f"无生效操作，方案保持 v{saved.spec.spec_version}",
            {
                "spec_version": saved.spec.spec_version,
                "applied": len(applied),
                "overlay_patches": len(ctx.overlays),
                "validation_outcome": saved.validation.outcome.value,
                "checked_rule_count": saved.validation.checked_rule_count,
                "scene_assets": len(preview_after.render.assets),
            },
        )

        # 6. Reply from actual results.
        event = trace.start(ProcessStage.REPLYING, "生成回复", "按实际操作结果撰写说明。")
        result_block = compose_reply_text(all_results, saved)
        categories, labels = _touched(ctx, all_ops)
        advisory_items = advisory_for(text, categories=categories, labels=labels, limit=3)
        review_block = compose_review_block(delta, advisory_items)
        review_record = {
            "resolved": [item.pitfall_id for item in delta.resolved] if delta else [],
            "introduced": [item.pitfall_id for item in delta.introduced] if delta else [],
            "persistent_blocking": [item.pitfall_id for item in delta.persistent if item.severity != "suggestion"] if delta else [],
            "advisory": [item.id for item in advisory_items],
        }
        try:
            context = reply_context(saved, preview_after, all_ops, all_results)
            if delta is not None:
                context["review"] = {
                    "summary": delta.summary,
                    "resolved": [_finding_label(item) for item in delta.resolved],
                    "introduced": [_finding_label(item) for item in delta.introduced],
                    "persistent_blocking": [_finding_label(item) for item in delta.persistent if item.severity != "suggestion"],
                }
            prose = await self.agent.compose_reply(text, context)
        except AgentError as exc:
            logger.warning("内核回复生成失败，使用确定性结果说明 (project=%s): %s", project_id, exc)
            prose = ""
        assistant_text = "\n\n".join(part for part in (result_block, prose.strip(), review_block) if part)
        trace.finish(event, "complete", "回复已生成。", {"chars": len(assistant_text), "review": review_record})

        user_message = store.add_message(
            ProjectMessage(
                project_id=project_id, sequence=1, role=MessageRole.USER, content=text,
                spec_version=saved.spec.spec_version,
            )
        )
        assistant_message = store.add_message(
            ProjectMessage(
                project_id=project_id, sequence=1, role=MessageRole.ASSISTANT, content=assistant_text,
                spec_version=saved.spec.spec_version,
            )
        )

        # 7. Compact memory and persist the turn record.
        event = trace.start(ProcessStage.COMPACTING_MEMORY, "压缩对话记忆", "归并分层记忆并落盘。")
        next_turn = (memory.turns[-1].turn if memory.turns else memory.digest.absorbed_through_turn) + 1
        record = TurnRecord(
            turn=next_turn,
            task_id=task_id,
            spec_version=saved.spec.spec_version,
            user_text=text,
            ops=[{**op_to_dict(op), "_label": op_label(op)} for op in all_ops],
            results=all_results,
            reply=assistant_text,
            review=review_record,
        )
        compacted = compact(
            AgentMemory(project_id=project_id, digest=memory.digest, turns=[*memory.turns, record]), policy
        )
        await asyncio.to_thread(store.append_agent_turn, project_id, record.turn, task_id, record.model_dump_json())
        await asyncio.to_thread(store.save_agent_digest, project_id, compacted.digest.model_dump_json())
        tiers = {
            "hot_turns": len(compacted.hot(policy)),
            "warm_turns": len(compacted.warm(policy)),
            "digest_turns": len(compacted.digest.entries),
            "archived_turns": compacted.digest.archive.turns,
        }
        trace.finish(
            event, "complete",
            f"第 {record.turn} 轮已归档：hot {tiers['hot_turns']} / warm {tiers['warm_turns']} / "
            f"摘要 {tiers['digest_turns']} / 归档 {tiers['archived_turns']} 轮。",
            {"turn": record.turn, **tiers},
        )
        return TurnOutcome(
            changed=bool(applied),
            saved=saved,
            preview=preview_after,
            ops=all_ops,
            results=all_results,
            user_message=user_message,
            assistant_message=assistant_message,
            kernel_calls=kernel_calls,
            context_chars=context_chars,
            memory_tiers=tiers,
            agent_source=actual_source or agent_source,
            agent_model=actual_model or agent_model,
            review=review_record,
        )

    async def _review(
        self, preview: ProjectPreview, trace: Trace, project_id: str, *, phase: str
    ) -> ReviewReport | None:
        """Run the deterministic review off the loop; a failure never fails the turn."""
        event = trace.start(ProcessStage.REVIEWING, phase, "运行光照 / 气流 / 扫地机可达性模拟与几何检测器。")
        try:
            report = await asyncio.to_thread(review_design, preview, with_grids=False, with_utilities=False)
        except Exception as exc:  # the review is advisory; the turn must go on
            logger.warning("design review failed (project=%s): %s", project_id, exc)
            trace.finish(event, "failed", f"体检未能完成：{exc}")
            return None
        counts = report.counts
        trace.finish(
            event,
            "complete",
            f"{counts['fail']} 项必须处理 / {counts['warning']} 项建议处理 / {counts['suggestion']} 项可优化（{report.elapsed_ms} ms）",
            {
                "counts": counts,
                "elapsed_ms": report.elapsed_ms,
                "rooms": [
                    {
                        "name": room.room_name,
                        "walkway_mm": room.walkway_mm,
                        "mean_lx": (room.lighting or {}).get("interior_mean_lx"),
                        "reached_pct": (room.robot or {}).get("reached_pct"),
                    }
                    for room in report.rooms
                ],
            },
        )
        return report

    @staticmethod
    def _candidate_preview(
        build_preview: Callable[[DraftResponse], ProjectPreview],
        current: DraftResponse,
        ctx: ToolContext,
        store: SpecStore,
    ) -> ProjectPreview:
        """The scene as the working copy stands right now (spec edits + overlays).

        The persisted overlays carry every previous transform (drag or agent
        move): without them the candidate reverts moved furniture to its spec
        position and the coupling check accuses the turn of problems it never
        touched.  This turn's own patches are applied last so they win.
        """
        candidate = DraftResponse(
            spec=ctx.spec,
            questions=current.questions,
            validation=current.validation,
            provider_source=current.provider_source,
            model=current.model,
        )
        overlays = [
            *store.list_furniture_overlays(ctx.project_id),
            *[patch.model_dump() for patch in ctx.overlays.values()],
        ]
        return with_overlays(build_preview(candidate), overlays)

    def _trace_ops(
        self, trace: Trace, round_index: int, ops: list[Any], results: list[OpResult], errors: list[str]
    ) -> None:
        if not ops and not errors:
            return
        applied = sum(1 for result in results if result.status == "applied")
        rejected = sum(1 for result in results if result.status == "rejected")
        event = trace.start(
            ProcessStage.RUNNING_OPS,
            f"执行操作（第 {round_index + 1} 轮）",
            f"在方案工作副本上运行 {len(ops)} 项操作。",
        )
        for op, result in zip(ops, results, strict=True):
            status = "failed" if result.status == "rejected" else "complete"
            # A rejection's summary already carries its reason ("label：reason").
            trace.point(
                ProcessStage.RUNNING_OPS,
                status,
                op_label(op),
                result.summary,
                {"op": op_to_dict(op), "result": result.model_dump(mode="json")},
            )
        for error in errors:
            trace.point(ProcessStage.RUNNING_OPS, "failed", "无法解析的操作", error, {"parse_error": error})
        trace.finish(
            event, "complete",
            f"{applied} 项生效，{rejected} 项被拒" + (f"，{len(errors)} 项无法解析" if errors else "") + "。",
            {"applied": applied, "rejected": rejected, "parse_errors": len(errors)},
        )


# --------------------------------------------------------------------------- envelope pieces


def with_overlays(preview: ProjectPreview, overlays: list[dict[str, object]]) -> ProjectPreview:
    """Merge persisted overlay patches (drag / agent transforms) onto a copy of
    the preview.  Same semantics as the API's overlay merge, kept here so the
    runtime is self-sufficient whichever builder the caller supplies."""
    if not overlays:
        return preview
    merged = preview.model_copy(deep=True)
    by_id = {asset.id: asset for asset in merged.render.assets}
    for overlay in overlays:
        asset = by_id.get(str(overlay.get("asset_id")))
        if asset is None:
            continue
        x, y = overlay.get("position_x_mm"), overlay.get("position_y_mm")
        if x is not None or y is not None:
            asset.position = Point2D(
                x_mm=int(x if x is not None else asset.position.x_mm),
                y_mm=int(y if y is not None else asset.position.y_mm),
            )
        if overlay.get("rotation_deg") is not None:
            asset.rotation_deg = int(overlay["rotation_deg"])
        if overlay.get("finish_material_id"):
            asset.material_id = str(overlay["finish_material_id"])
    return merged


def catalog_summary() -> list[dict[str, Any]]:
    """The addable catalog, compact: id, name, category and nominal size."""
    return [
        {
            "id": item["id"],
            "name": item["name"],
            "category": item["category"],
            "w": item["width_mm"],
            "d": item["depth_mm"],
            "h": item["height_mm"],
        }
        for item in load_asset_catalog()["assets"]
    ]


def scene_snapshot(
    assets: list[RenderAsset],
    rooms: list[PreviewRoom],
    openings: list[PreviewOpening],
    width_mm: int,
    height_mm: int,
    policy: AgentPolicy,
) -> dict[str, Any]:
    """Compact scene state: ids, labels, rooms and footprints of movable
    pieces.  Nothing else about the design is shipped to the kernel."""
    movable = [asset for asset in assets if asset.movable][: policy.snapshot_max_assets]
    return {
        "width_mm": width_mm,
        "height_mm": height_mm,
        "rooms": [{"id": room.id, "name": room.name, "type": room.type} for room in rooms],
        "windows": [
            {"id": opening.id, "x": opening.position.x_mm, "y": opening.position.y_mm}
            for opening in openings
            if opening.kind == "window"
        ][:12],
        "assets": [
            {
                "id": asset.id,
                "label": asset.label,
                "category": asset.category,
                "room": asset.room_name,
                "x": asset.position.x_mm,
                "y": asset.position.y_mm,
                "rot": asset.rotation_deg,
                "w": asset.width_mm,
                "d": asset.depth_mm,
            }
            for asset in movable
        ],
    }


def fact_lines(spec: Any) -> list[str]:
    """Current project facts, re-derived from the spec every turn."""
    context = spec.project_context
    lines: list[str] = []
    if context.area_min_m2 is not None or context.area_max_m2 is not None:
        low = context.area_min_m2 if context.area_min_m2 is not None else context.area_max_m2
        high = context.area_max_m2 if context.area_max_m2 is not None else context.area_min_m2
        area = f"{low:g}" if low == high else f"{low:g}–{high:g}"
        lines.append(f"面积 {area} ㎡")
    if context.floor_height_mm is not None:
        lines.append(f"层高 {context.floor_height_mm} mm")
    if context.kitchen_type:
        lines.append(f"厨房 {context.kitchen_type}")
    if context.bathroom_count is not None:
        lines.append(f"卫生间 {context.bathroom_count} 间")
    if context.building_condition:
        lines.append(f"房屋状态 {context.building_condition}")
    if context.structure_type:
        lines.append(f"结构 {context.structure_type}")
    return lines


def load_memory(store: SpecStore, project_id: str, policy: AgentPolicy) -> AgentMemory:
    raw_digest = store.get_agent_digest(project_id)
    digest = MemoryDigest.model_validate_json(raw_digest) if raw_digest else MemoryDigest()
    turns = [
        TurnRecord.model_validate_json(raw)
        for raw in store.list_agent_turns(project_id, limit=policy.hot_turns + policy.warm_turns)
    ]
    return AgentMemory(project_id=project_id, digest=digest, turns=turns)


def reply_context(
    saved: DraftResponse, preview: ProjectPreview, ops: list[Any], results: list[OpResult]
) -> dict[str, Any]:
    """Compact reply context: what actually happened, no asset dump."""
    return {
        "spec_version": saved.spec.spec_version,
        "operations": [
            {
                "op": op_label(ops[result.op_index - 1]) if result.op_index <= len(ops) else result.kind,
                "status": result.status,
                "summary": result.summary,
                "reason": result.reason,
            }
            for result in results
        ],
        "validation": {
            "outcome": saved.validation.outcome.value,
            "checked_rules": saved.validation.checked_rule_count,
            "findings": len(saved.validation.findings),
        },
        "open_questions": [question.prompt for question in saved.questions],
        "scene_counts": {
            "assets": len(preview.render.assets),
            "rooms": len(preview.render.rooms),
            "mep_points": len(preview.mep.points),
        },
        "constraints": list(REPLY_CONSTRAINTS),
    }


def compose_reply_text(results: list[OpResult], saved: DraftResponse) -> str:
    """Deterministic, professional result statement; this is the audit truth
    the kernel's prose may explain but never contradict."""
    if not results:
        lines = ["本轮没有需要落地的修改，方案保持不变。"]
    else:
        applied = [result for result in results if result.status == "applied"]
        noop = [result for result in results if result.status == "noop"]
        rejected = [result for result in results if result.status == "rejected"]
        lines = []
        if applied:
            lines.append("已完成：" + "；".join(result.summary for result in applied))
        if noop:
            lines.append("无需变更：" + "；".join(result.summary for result in noop))
        if rejected:
            lines.append(f"{len(rejected)} 项未执行，方案保持原状：")
            lines.extend(f"- {result.summary}" for result in rejected)
    validation = saved.validation
    failed = [finding for finding in validation.findings if finding.outcome.value == "fail"]
    if failed:
        lines.append(f"规则校验：{validation.checked_rule_count} 条规则中 {len(failed)} 条未通过，详见规则审查面板。")
    if saved.questions:
        lines.append(f"另有 {len(saved.questions)} 项关键信息待确认。")
    return "\n".join(lines)


def applied_so_far(results: list[OpResult]) -> bool:
    return any(result.status == "applied" for result in results)


def _touched(ctx: ToolContext, ops: list[Any]) -> tuple[list[str], list[str]]:
    """Categories and labels of the pieces this turn touched (for advisory hints)."""
    ids = {getattr(op, "asset_id", None) for op in ops} - {None, ""}
    categories = {getattr(op, "category", None) for op in ops} - {None, ""}
    labels = {getattr(op, "catalog_id", None) for op in ops} - {None, ""}
    for asset in ctx.assets:
        if asset.id in ids:
            categories.add(asset.category)
            labels.add(asset.label)
    return sorted(categories), sorted(labels)


def _finding_label(item: ReviewFinding) -> str:
    entry: Pitfall | None = pitfall(item.pitfall_id)
    title = entry.title if entry else item.pitfall_id
    return f"{title}（{item.room_name}）" if item.room_name else title


def compose_review_block(delta: ReviewDiff | None, advisory_items: list[Pitfall]) -> str:
    """Measured coupling result + advisory hints, appended after the kernel's prose."""
    if delta is None and not advisory_items:
        return ""
    lines: list[str] = []
    if delta is not None:
        lines.append(f"🔎 体检：{delta.summary}")
        if delta.resolved:
            lines.append("✓ 已解决：" + "；".join(_finding_label(item) for item in delta.resolved[:5]))
        if delta.introduced:
            lines.append("⚠ 本次新增：" + "；".join(_finding_label(item) for item in delta.introduced[:5]))
        remaining = [item for item in delta.persistent if item.severity != "suggestion"]
        if remaining:
            more = f" 等 {len(remaining)} 项" if len(remaining) > 5 else ""
            lines.append("▸ 仍待处理：" + "；".join(_finding_label(item) for item in remaining[:5]) + more)
    if advisory_items:
        lines.append("📌 装修提醒：" + "；".join(f"{item.title}——{item.fix.split('；')[0]}" for item in advisory_items))
    return "\n".join(lines)
