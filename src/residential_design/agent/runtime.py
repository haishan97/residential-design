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
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from ..agents import AgentError, SemanticAgent, current_agent_usage
from ..clarification import select_questions
from ..models import (
    DraftResponse,
    MessageRole,
    Origin,
    PreviewOpening,
    PreviewRoom,
    ProcessEvent,
    ProcessStage,
    ProjectMessage,
    ProjectPreview,
    Provenance,
    RenderAsset,
)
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
        envelope = {
            "role": "You are the planning kernel of a residential design workbench. "
            "Translate the user's request into typed operations on the scene. "
            "Address existing pieces by asset_id from the scene snapshot whenever possible.",
            "memory": view,
            "scene": snapshot,
            "user_text": text,
            "tools": [kind for kind in self.registry.kinds() if policy.tool_enabled(kind)],
            "max_ops": policy.max_ops_per_turn,
            "norms": {
                "coordinates_in_mm": True,
                "relative_move_limit_mm": 10_000,
                "floor_height_mm": [2_200, 4_500],
                "quantity": [1, 12],
            },
        }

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
        )
        all_ops: list[Any] = []
        all_results: list[OpResult] = []
        round_index = 0
        while True:
            results = self.registry.run(ops, ctx, text=text)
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
        preview_after = build_preview(saved)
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
        try:
            prose = await self.agent.compose_reply(text, reply_context(saved, preview_after, all_ops, all_results))
            assistant_text = result_block + "\n\n" + prose.strip() if prose.strip() else result_block
        except AgentError as exc:
            logger.warning("内核回复生成失败，使用确定性结果说明 (project=%s): %s", project_id, exc)
            assistant_text = result_block
        trace.finish(event, "complete", "回复已生成。", {"chars": len(assistant_text)})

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
        )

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
