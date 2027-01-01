"""Tool registry: the deterministic executor behind every operation kind.

Each tool owns three things for one op kind: the op model the kernel sees in
the schema, semantic pre-checks against the live scene (target exists and is
unique, catalog id known, tool budget), and the apply step, which mutates a
working copy of the spec plus a list of overlay patches.  Geometry, collision
and catalog lookups come from the deterministic engine (``preview.py`` /
``catalog.py``); tools never invent geometry.

Transforms (move / rotate / finish) are persisted through the same overlay
path the viewport drag uses, so a chat move and a mouse drag are literally the
same write.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Literal

from ..catalog import asset_by_id, load_asset_catalog
from ..guard import CATEGORY_ALIASES, GuardResult, guard_intent
from ..models import (
    IntentResult,
    ObjectIntent,
    Outcome,
    Point2D,
    PreviewOpening,
    PreviewRoom,
    ProjectContext,
    ProjectSpec,
    RenderAsset,
)
from ..preview import (
    _catalog_asset,
    _point,
    _room_bounds,
    _room_name_matches,
    find_asset_conflict,
    first_free_placement,
)
from .ops import (
    MoveAssetOp,
    OpResult,
    OverlayPatch,
    RemoveAssetOp,
    RotateAssetOp,
    SetContextOp,
    SetFinishOp,
    context_op_summary,
    op_label,
)
from .policy import AgentPolicy


OpStatus = Literal["applied", "rejected", "noop"]

# Default catalog piece per category, mirroring the engine's own fallback so an
# agent add without ``catalog_id`` lands on the same asset a drag from the
# library would.
DEFAULT_CATALOG_ID = {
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


def canonical_category(name: str) -> str:
    return CATEGORY_ALIASES.get(name, name)


def default_catalog_id_for(category: str, width_mm: int | None) -> str | None:
    """Mirror the engine's width-based choice for the case families."""
    width = width_mm or 0
    if category == "sofa":
        return "sofa_case_modular_2800" if width >= 2_500 else "sofa_case_compact_1960"
    if category == "dining_table" and width >= 2_300:
        return "dining_table_case_8"
    if category == "bed":
        return (
            "bed_case_master_2300" if width >= 2_200
            else "bed_case_guest_2120" if width >= 2_060
            else "bed_case_guest_2000" if width >= 1_900
            else "bed_case_guest_1800"
        )
    return DEFAULT_CATALOG_ID.get(category)


def op_label_safe(op: Any) -> str:
    """Label is cosmetic; never fail a turn over it."""
    try:
        return op_label(op)
    except Exception:
        return str(op.kind)


def _copy(asset: RenderAsset, **fields: Any) -> RenderAsset:
    """Copy an asset and set the given fields."""
    clone = asset.model_copy(deep=True)
    for key, value in fields.items():
        setattr(clone, key, value)
    return clone


class ToolContext:
    """Working state for one turn.

    ``spec`` is a deep copy of the committed spec; ``assets`` is the scene the
    ops see, kept in sync after every applied op so op N+1 reasons about the
    result of op N.  ``overlays`` collects the id-addressed transforms to
    persist on commit.
    """

    def __init__(
        self,
        *,
        project_id: str,
        spec: ProjectSpec,
        assets: list[RenderAsset],
        rooms: list[PreviewRoom],
        openings: list[PreviewOpening],
        width_mm: int,
        height_mm: int,
        policy: AgentPolicy,
    ) -> None:
        self.project_id = project_id
        self.spec = spec.model_copy(deep=True)
        self.assets = [asset.model_copy(deep=True) for asset in assets]
        self.rooms = rooms
        self.openings = openings
        self.width_mm = width_mm
        self.height_mm = height_mm
        self.policy = policy
        self.overlays: dict[str, OverlayPatch] = {}

    def asset(self, asset_id: str) -> RenderAsset | None:
        return next((item for item in self.assets if item.id == asset_id), None)

    def patch_overlay(self, asset_id: str, **fields: int | str | None) -> None:
        patch = self.overlays.get(asset_id) or OverlayPatch(asset_id=asset_id)
        for key, value in fields.items():
            if value is not None:
                setattr(patch, key, value)
        self.overlays[asset_id] = patch

    def room_for(self, asset: RenderAsset | None, requested: str | None) -> PreviewRoom | None:
        if requested:
            match = next((room for room in self.rooms if _room_name_matches(requested, room.name)), None)
            if match is not None:
                return match
        if asset is not None and asset.room_name:
            return next((room for room in self.rooms if room.name == asset.room_name), None)
        return None

    def bounds_for(self, room: PreviewRoom | None) -> tuple[int, int, int, int]:
        return _room_bounds(room) if room else (0, self.width_mm, 0, self.height_mm)


class Tool(ABC):
    kind: str

    @abstractmethod
    def precheck(self, op: Any, ctx: ToolContext) -> str | None:
        """Return a rejection reason, or None when the op may run."""

    @abstractmethod
    def apply(self, op: Any, ctx: ToolContext, index: int = 1) -> OpResult:
        """Run against the working copy and report what happened."""


def _result(
    op_index: int,
    kind: str,
    status: OpStatus,
    summary: str,
    *,
    reason: str | None = None,
    target: RenderAsset | None = None,
    conflicts_with: RenderAsset | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> OpResult:
    return OpResult(
        op_index=op_index,
        kind=kind,
        status=status,
        summary=summary,
        reason=reason,
        target_asset_id=target.id if target else None,
        conflicts_with=f"{conflicts_with.label}#{conflicts_with.id}" if conflicts_with else None,
        before=before,
        after=after,
    )


def resolve_target(op: Any, ctx: ToolContext) -> RenderAsset | str:
    """Resolve an op's target to exactly one asset, or explain why not."""
    if op.asset_id:
        asset = ctx.asset(op.asset_id)
        return asset or f"场景中没有 id 为「{op.asset_id}」的家具"
    if not op.category:
        return "未指定目标：需要 asset_id 或 category"
    wanted = canonical_category(op.category)
    candidates = [
        asset
        for asset in ctx.assets
        if wanted in (asset.category, asset.id, asset.catalog_id, asset.label)
    ]
    if op.room_name:
        in_room = [
            asset
            for asset in candidates
            if asset.room_name and _room_name_matches(op.room_name, asset.room_name)
        ]
        candidates = in_room or candidates
    if not candidates:
        where = f"（{op.room_name}）" if op.room_name else ""
        return f"场景中没有{op.category}{where}"
    if len(candidates) > 1:
        listing = "、".join(f"{asset.label}#{asset.id}" for asset in candidates[:6])
        return f"有 {len(candidates)} 个{op.category}，请用 asset_id 指定：{listing}"
    return candidates[0]


def _placement_position(
    placement: str | None,
    *,
    room: PreviewRoom | None,
    bounds: tuple[int, int, int, int],
    anchor: Point2D,
    margin_x: int,
    margin_y: int,
    openings: list[PreviewOpening],
) -> Point2D:
    """Mirror the engine's placement rules so an op's placement means the
    same thing here as in the legacy intent path."""
    min_x, max_x, min_y, max_y = bounds
    center = _point((min_x + max_x) // 2, (min_y + max_y) // 2)
    if placement == "center":
        return center
    if placement == "against_wall":
        return _point(center.x_mm, min_y + margin_y)
    if placement == "left":
        return _point(min_x + margin_x, center.y_mm)
    if placement == "right":
        return _point(max_x - margin_x, center.y_mm)
    if placement == "window":
        window = min(
            (opening for opening in openings if opening.kind == "window"),
            key=lambda opening: (opening.position.x_mm - anchor.x_mm) ** 2
            + (opening.position.y_mm - anchor.y_mm) ** 2,
            default=None,
        )
        if window is not None:
            side = margin_y if window.position.y_mm <= center.y_mm else -margin_y
            return _point(window.position.x_mm, window.position.y_mm + side)
    return anchor


def _clamp(position: Point2D, bounds: tuple[int, int, int, int], margin_x: int, margin_y: int) -> Point2D:
    min_x, max_x, min_y, max_y = bounds
    return _point(
        max(min_x + margin_x, min(max_x - margin_x, position.x_mm)),
        max(min_y + margin_y, min(max_y - margin_y, position.y_mm)),
    )


def _position_of(asset: RenderAsset) -> dict[str, Any]:
    return {"x_mm": asset.position.x_mm, "y_mm": asset.position.y_mm, "rotation_deg": asset.rotation_deg}


def _movable(asset: RenderAsset) -> str | None:
    if not asset.movable:
        return f"「{asset.label}」是固定构件，不可移动"
    return None


def _target_asset(op: Any, ctx: ToolContext) -> RenderAsset:
    """Precheck has already validated the target; this only fetches it."""
    resolved = resolve_target(op, ctx)
    assert isinstance(resolved, RenderAsset)
    return resolved


def _known_material(identifier: str) -> bool:
    if identifier.startswith("#") and len(identifier) == 7:
        return True
    return any(item["id"] == identifier for item in load_asset_catalog()["materials"])


def _material_name(identifier: str) -> str:
    return str(next(item["name"] for item in load_asset_catalog()["materials"] if item["id"] == identifier))


def _first_error(exc: Exception) -> str:
    errors = getattr(exc, "errors", None)
    if callable(errors) and errors():
        first = errors()[0]
        return f"{'.'.join(str(part) for part in first['loc'])}: {first['msg']}"
    return str(exc)


def _grounding_reason(op: SetContextOp, text: str) -> str | None:
    """Structure type and building condition must be grounded in the user's
    words, never inferred from a furniture request (same rule as the guard)."""
    changes = op.model_dump(exclude={"kind", "reason"}, exclude_none=True)
    if not {"structure_type", "building_condition"} & set(changes):
        return None
    guard: GuardResult = guard_intent(
        IntentResult(project_context=ProjectContext.model_validate(changes)), text=text
    )
    failures = [finding for finding in guard.findings if finding.outcome == Outcome.FAIL]
    return failures[0].message if failures else None


# --------------------------------------------------------------------------- tools


class MoveAssetTool(Tool):
    kind = "move_asset"

    def precheck(self, op: MoveAssetOp, ctx: ToolContext) -> str | None:
        target = resolve_target(op, ctx)
        return target if isinstance(target, str) else _movable(target)

    def apply(self, op: MoveAssetOp, ctx: ToolContext, index: int = 1) -> OpResult:
        asset = _target_asset(op, ctx)
        room = ctx.room_for(asset, op.room_name)
        bounds = ctx.bounds_for(room)
        margin_x = max(250, asset.width_mm // 2 + 100)
        margin_y = max(250, asset.depth_mm // 2 + 100)
        start = _placement_position(
            op.placement,
            room=room,
            bounds=bounds,
            anchor=asset.position,
            margin_x=margin_x,
            margin_y=margin_y,
            openings=ctx.openings,
        )
        x = op.to_x_mm if op.to_x_mm is not None else start.x_mm
        y = op.to_y_mm if op.to_y_mm is not None else start.y_mm
        x += op.dx_mm or 0
        y += op.dy_mm or 0
        final = _clamp(_point(x, y), bounds, margin_x, margin_y)
        before = _position_of(asset)
        if (final.x_mm, final.y_mm) == (asset.position.x_mm, asset.position.y_mm):
            return _result(index, self.kind, "noop", f"「{asset.label}」位置未变化", target=asset, before=before)
        conflict = find_asset_conflict(
            ctx.assets, _copy(asset, position=final), clearance_mm=ctx.policy.collision_clearance_mm
        )
        if conflict is not None:
            return _result(
                index,
                self.kind,
                "rejected",
                f"「{asset.label}」移动到 ({final.x_mm}, {final.y_mm}) 与「{conflict.label}」重叠",
                reason=f"目标位置与「{conflict.label}」脚印重叠（净距 {ctx.policy.collision_clearance_mm} mm）",
                target=asset,
                conflicts_with=conflict,
                before=before,
            )
        asset.position = final
        ctx.patch_overlay(asset.id, position_x_mm=final.x_mm, position_y_mm=final.y_mm)
        delta = f"Δ({final.x_mm - before['x_mm']:+d}, {final.y_mm - before['y_mm']:+d}) mm"
        return _result(
            index,
            self.kind,
            "applied",
            f"「{asset.label}」移动到 ({final.x_mm}, {final.y_mm})，{delta}",
            target=asset,
            before=before,
            after=_position_of(asset),
        )


class RotateAssetTool(Tool):
    kind = "rotate_asset"

    def precheck(self, op: RotateAssetOp, ctx: ToolContext) -> str | None:
        target = resolve_target(op, ctx)
        return target if isinstance(target, str) else _movable(target)

    def apply(self, op: RotateAssetOp, ctx: ToolContext, index: int = 1) -> OpResult:
        asset = _target_asset(op, ctx)
        before = _position_of(asset)
        if asset.rotation_deg == op.rotation_deg:
            return _result(
                index, self.kind, "noop", f"「{asset.label}」朝向已是 {op.rotation_deg}°", target=asset, before=before
            )
        conflict = find_asset_conflict(
            ctx.assets, _copy(asset, rotation_deg=op.rotation_deg), clearance_mm=ctx.policy.collision_clearance_mm
        )
        if conflict is not None:
            return _result(
                index,
                self.kind,
                "rejected",
                f"「{asset.label}」旋转到 {op.rotation_deg}° 与「{conflict.label}」重叠",
                reason=f"旋转后脚印与「{conflict.label}」重叠，请先腾出空间或减小角度",
                target=asset,
                conflicts_with=conflict,
                before=before,
            )
        asset.rotation_deg = op.rotation_deg
        ctx.patch_overlay(asset.id, rotation_deg=op.rotation_deg)
        return _result(
            index,
            self.kind,
            "applied",
            f"「{asset.label}」朝向 {before['rotation_deg']}° → {op.rotation_deg}°",
            target=asset,
            before=before,
            after=_position_of(asset),
        )


class RemoveAssetTool(Tool):
    kind = "remove_asset"

    def precheck(self, op: RemoveAssetOp, ctx: ToolContext) -> str | None:
        target = resolve_target(op, ctx)
        if isinstance(target, str):
            return target
        if target.id.startswith("custom_"):
            return f"「{target.label}」是定制家具，请在资源库中删除"
        return _movable(target)

    def apply(self, op: RemoveAssetOp, ctx: ToolContext, index: int = 1) -> OpResult:
        asset = _target_asset(op, ctx)
        ctx.spec.object_intents.append(
            ObjectIntent(
                category=asset.category,
                room_name=asset.room_name,
                parameters={"action": "remove", "asset_id": asset.id},
                source_text=op.reason or None,
            )
        )
        ctx.assets.remove(asset)
        ctx.overlays.pop(asset.id, None)
        room = asset.room_name or "当前层"
        return _result(
            index, self.kind, "applied", f"已删除{room}的「{asset.label}」", target=asset, before=_position_of(asset)
        )


class SetFinishTool(Tool):
    kind = "set_finish"

    def precheck(self, op: SetFinishOp, ctx: ToolContext) -> str | None:
        target = resolve_target(op, ctx)
        if isinstance(target, str):
            return target
        if not _known_material(op.material_id):
            return f"未知材质「{op.material_id}」，请从素材库材质中选择"
        return None

    def apply(self, op: SetFinishOp, ctx: ToolContext, index: int = 1) -> OpResult:
        asset = _target_asset(op, ctx)
        before = {"material_id": asset.material_id}
        material = op.material_id if op.material_id.startswith("#") else _material_name(op.material_id)
        asset.material_id = op.material_id
        ctx.patch_overlay(asset.id, finish_material_id=op.material_id)
        return _result(
            index,
            self.kind,
            "applied",
            f"「{asset.label}」材质 → {material}",
            target=asset,
            before=before,
            after={"material_id": op.material_id},
        )


class SetContextTool(Tool):
    kind = "set_context"

    def precheck(self, op: SetContextOp, ctx: ToolContext) -> str | None:
        changes = op.model_dump(exclude={"kind", "reason"}, exclude_none=True)
        if not changes:
            return "set_context 没有给出任何字段"
        merged = {**ctx.spec.project_context.model_dump(), **changes}
        try:
            ProjectContext.model_validate(merged)
        except ValueError as exc:
            return f"项目条件冲突：{_first_error(exc)}"
        return None

    def apply(self, op: SetContextOp, ctx: ToolContext, index: int = 1) -> OpResult:
        changes = op.model_dump(exclude={"kind", "reason"}, exclude_none=True)
        before = ctx.spec.project_context.model_dump()
        merged = {**before, **changes}
        ctx.spec.project_context = ProjectContext.model_validate(merged)
        return _result(
            index,
            self.kind,
            "applied",
            f"项目条件已更新：{context_op_summary(op)}",
            before=before,
            after=merged,
        )


class AddAssetTool(Tool):
    kind = "add_asset"

    def precheck(self, op: Any, ctx: ToolContext) -> str | None:
        category = canonical_category(op.category)
        catalog_id = op.catalog_id or default_catalog_id_for(category, op.width_mm)
        if catalog_id is None:
            return f"品类「{op.category}」没有默认素材，请给出 catalog_id"
        try:
            asset_by_id(catalog_id)
        except KeyError:
            return f"素材库中没有「{catalog_id}」"
        if op.room_name and ctx.room_for(None, op.room_name) is None:
            names = "、".join(room.name for room in ctx.rooms)
            return f"没有名为「{op.room_name}」的房间；现有房间：{names or '（无）'}"
        return None

    def apply(self, op: Any, ctx: ToolContext, index: int = 1) -> OpResult:
        category = canonical_category(op.category)
        catalog_id = op.catalog_id or default_catalog_id_for(category, op.width_mm) or ""
        item = asset_by_id(catalog_id)
        width = op.width_mm or int(item["width_mm"])
        depth = op.depth_mm or int(item["depth_mm"])
        room = ctx.room_for(None, op.room_name)
        bounds = ctx.bounds_for(room)
        margin_x = max(250, width // 2 + 100)
        margin_y = max(250, depth // 2 + 100)
        base = _placement_position(
            op.placement,
            room=room,
            bounds=bounds,
            anchor=_point((bounds[0] + bounds[1]) // 2, (bounds[2] + bounds[3]) // 2),
            margin_x=margin_x,
            margin_y=margin_y,
            openings=ctx.openings,
        )
        if op.x_mm is not None:
            base = _point(op.x_mm, base.y_mm)
        if op.y_mm is not None:
            base = _point(base.x_mm, op.y_mm)
        rotation = (
            op.rotation_deg
            if op.rotation_deg is not None
            else (180 if op.placement == "against_wall" else 0)
        )
        spacing = op.spacing_mm or 650
        intent_index = len(ctx.spec.object_intents) + 1
        explicit_position = op.x_mm is not None or op.y_mm is not None or op.placement is not None
        where = room.name if room else "当前层"
        placed: list[RenderAsset] = []
        for quantity_index in range(op.quantity):
            instance = _catalog_asset(
                catalog_id,
                instance_id=f"asset_chat_{category}_{intent_index}_{quantity_index + 1}",
                position=_clamp(
                    _point(base.x_mm + spacing * quantity_index, base.y_mm), bounds, margin_x, margin_y
                ),
                rotation_deg=rotation,
                width_mm=op.width_mm,
                depth_mm=op.depth_mm,
                room_name=op.room_name,
            )
            conflict = find_asset_conflict(
                ctx.assets, instance, clearance_mm=ctx.policy.collision_clearance_mm
            )
            if conflict is not None and not explicit_position:
                # No explicit position: let the deterministic spiral find a
                # free spot in the room before giving up.
                free = first_free_placement(
                    ctx.assets,
                    width_mm=instance.width_mm,
                    depth_mm=instance.depth_mm,
                    room_bounds=bounds,
                    rotation_deg=rotation,
                    margin_mm=250,
                )
                if free is not None:
                    instance.position = free
                    conflict = find_asset_conflict(
                        ctx.assets, instance, clearance_mm=ctx.policy.collision_clearance_mm
                    )
            if conflict is not None:
                hint = "指定位置被占用" if explicit_position else f"{where}内没有足够空位"
                return _result(
                    0,
                    self.kind,
                    "rejected",
                    f"「{item['name']}」放入{where} ({instance.position.x_mm}, "
                    f"{instance.position.y_mm}) 与「{conflict.label}」重叠",
                    reason=f"{hint}：与「{conflict.label}」脚印重叠",
                    conflicts_with=conflict,
                )
            placed.append(instance)
        # One intent, replayed by the engine, reproduces exactly what was placed.
        parameters: dict[str, int | float | str | bool] = {
            "action": "add",
            "catalog_id": catalog_id,
            "rotation_deg": rotation,
            "spacing_mm": spacing,
            "x_mm": placed[0].position.x_mm,
            "y_mm": placed[0].position.y_mm,
        }
        if op.width_mm is not None:
            parameters["width_mm"] = op.width_mm
        if op.depth_mm is not None:
            parameters["depth_mm"] = op.depth_mm
        if op.height_mm is not None:
            parameters["height_mm"] = op.height_mm
        ctx.spec.object_intents.append(
            ObjectIntent(
                category=category,
                room_name=op.room_name,
                quantity=op.quantity,
                parameters=parameters,
                source_text=op.reason or None,
            )
        )
        ctx.assets.extend(placed)
        count = f" ×{op.quantity}" if op.quantity > 1 else ""
        return _result(
            index,
            self.kind,
            "applied",
            f"「{item['name']}」{count}放入{where} ({placed[0].position.x_mm}, {placed[0].position.y_mm})",
            target=placed[0],
            after={"position": _position_of(placed[0]), "catalog_id": catalog_id},
        )


# --------------------------------------------------------------------------- registry


DEFAULT_TOOLS: list[Tool] = [
    AddAssetTool(),
    MoveAssetTool(),
    RotateAssetTool(),
    RemoveAssetTool(),
    SetFinishTool(),
    SetContextTool(),
]


class ToolRegistry:
    def __init__(self, tools: list[Tool] | None = None) -> None:
        self._tools: dict[str, Tool] = {tool.kind: tool for tool in (tools or DEFAULT_TOOLS)}

    def kinds(self) -> list[str]:
        return list(self._tools)

    def run(self, ops: list[Any], ctx: ToolContext, *, text: str = "") -> list[OpResult]:
        return [self.run_one(index, op, ctx, text=text) for index, op in enumerate(ops, start=1)]

    def run_one(self, index: int, op: Any, ctx: ToolContext, *, text: str = "") -> OpResult:
        kind: str = op.kind
        tool = self._tools.get(kind)
        if tool is None:
            return _result(
                index, kind, "rejected", f"{op_label_safe(op)}：没有对应执行器", reason=f"未注册的工具 {kind}"
            )
        if not ctx.policy.tool_enabled(kind):
            return _result(
                index, kind, "rejected", f"{op_label_safe(op)}：工具已禁用", reason="该操作类型已被策略禁用"
            )
        reason = tool.precheck(op, ctx)
        if reason is None and kind == "set_context":
            reason = _grounding_reason(op, text)
        if reason is not None:
            return _result(index, kind, "rejected", f"{op_label_safe(op)}：{reason}", reason=reason)
        return tool.apply(op, ctx, index)
