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

Wall solids are checked at every placement.  The engine's own layout never
puts a footprint inside a wall, so a tool may not either: that is geometry,
not taste.  Softer rules (door swing, clearances) are left to the design review.
"""
from __future__ import annotations

import math
from abc import ABC, abstractmethod
from typing import Any, Literal

from ..catalog import asset_by_id, load_asset_catalog
from ..guard import CATEGORY_ALIASES, GuardResult, guard_intent
from ..models import (
    IntentResult,
    MepPoint,
    ObjectIntent,
    Outcome,
    Point2D,
    PreviewLine,
    PreviewOpening,
    PreviewRoom,
    ProjectContext,
    ProjectSpec,
    RenderAsset,
)
from ..preview import (
    _asset_axis_box,
    _catalog_asset,
    _point,
    _rect_overlap_area,
    _room_bounds,
    _room_name_matches,
    _wall_solid_bounds,
    find_asset_conflict,
    first_free_placement,
)
from .ops import (
    AddMepPointOp,
    ModelAssetOp,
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

# A piece no longer than this (lamp, nightstand, chair) is at home anywhere in
# the room, so when its requested spot is taken it lands on the nearest free
# one instead of failing.  Big furniture keeps the operator's nudge limit.
SMALL_PIECE_MM = 700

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
    """Alias first, then a tolerant match against the catalog's own categories
    (``lamp`` -> ``table_lamp``, ``dining`` -> ``dining_table``), so a kernel
    that paraphrases a category still lands on a real one."""
    if name in CATEGORY_ALIASES:
        return CATEGORY_ALIASES[name]
    folded = name.casefold().replace(" ", "_")
    known = sorted(DEFAULT_CATALOG_ID)
    if folded in DEFAULT_CATALOG_ID:
        return folded
    # "lamp" -> "table_lamp" (the name is part of a real category) before the
    # looser reverse match ("dining_set" -> "dining_table").
    for category in known:
        if folded and folded in category:
            return category
    for category in sorted(known, key=len, reverse=True):
        if folded and category in folded:
            return category
    return name


def catalog_choices(category: str) -> list[dict[str, Any]]:
    """Catalog pieces of a category, for helpful rejections."""
    return [
        {"id": item["id"], "name": item["name"], "width_mm": item["width_mm"], "depth_mm": item["depth_mm"], "height_mm": item["height_mm"]}
        for item in load_asset_catalog()["assets"]
        if item["category"] == category
    ]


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
    persist on commit.  ``walls`` are the wall solids of the plan; a caller
    that leaves them out gets the old behaviour with no wall checks.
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
        walls: list[PreviewLine] | None = None,
        mep_points: list[MepPoint] | None = None,
    ) -> None:
        self.project_id = project_id
        self.spec = spec.model_copy(deep=True)
        self.assets = [asset.model_copy(deep=True) for asset in assets]
        self.rooms = rooms
        self.openings = openings
        self.width_mm = width_mm
        self.height_mm = height_mm
        self.policy = policy
        self.walls = list(walls or [])
        self._wall_boxes = _wall_solid_bounds(self.walls)
        self.mep_points = list(mep_points or [])
        self.overlays: dict[str, OverlayPatch] = {}

    def asset(self, asset_id: str) -> RenderAsset | None:
        return next((item for item in self.assets if item.id == asset_id), None)

    def wall_half_mm(self) -> int:
        """Half the thickest wall.

        Room boundaries run on wall centrelines, so a footprint has to clear
        the wall *solid*, not only the room polygon.
        """
        return max((wall.width_mm for wall in self.walls if wall.renderable), default=0) // 2

    def wall_conflict(self, candidate: RenderAsset) -> str | None:
        """Id of the wall solid that overlaps ``candidate``, or None.

        Same criterion as the engine's own layout: the axis-aligned footprint
        and the wall solid must not share more than a hair of area.
        """
        box = _asset_axis_box(candidate)
        for wall_id, wall_box in self._wall_boxes:
            if _rect_overlap_area(box, wall_box) > 1.0:
                return wall_id
        return None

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


def _axis_half_extents(width_mm: int, depth_mm: int, rotation_deg: int) -> tuple[float, float]:
    """Half extents of the axis-aligned box of a rotated rectangle."""
    angle = math.radians(rotation_deg % 360)
    cos_a, sin_a = abs(math.cos(angle)), abs(math.sin(angle))
    return (width_mm * cos_a + depth_mm * sin_a) / 2, (width_mm * sin_a + depth_mm * cos_a) / 2


def _engine_bounds(bounds: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """The room box in the order the engine's free-spot search expects.

    ``ToolContext.bounds_for`` returns ``(min_x, max_x, min_y, max_y)`` for the
    placement and clamp helpers, while ``first_free_placement`` unpacks
    ``(min_x, min_y, max_x, max_y)``.  Handing one where the other is expected
    does not raise: the search range simply comes out empty and every "is
    there a free spot nearby" answer is a silent no.
    """
    return (bounds[0], bounds[2], bounds[1], bounds[3])


def _placement_margins(ctx: ToolContext, half_x: float, half_y: float) -> tuple[int, int]:
    """How far the centre stays from the room box on each axis.

    Half the footprint, 100 mm of breathing room and the wall half-thickness:
    the room box is drawn on wall centrelines, so without the last term a
    piece placed "against the wall" would sit 20 mm inside a 240 mm wall.
    """
    wall_half = ctx.wall_half_mm()
    return (
        max(250, math.ceil(half_x) + 100 + wall_half),
        max(250, math.ceil(half_y) + 100 + wall_half),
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
        half_x, half_y = _axis_half_extents(asset.width_mm, asset.depth_mm, asset.rotation_deg)
        margin_x, margin_y = _placement_margins(ctx, half_x, half_y)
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
        moved = _copy(asset, position=final)
        wall_id = ctx.wall_conflict(moved)
        if wall_id is not None:
            return _result(
                index,
                self.kind,
                "rejected",
                f"「{asset.label}」移动到 ({final.x_mm}, {final.y_mm}) 会压进墙体",
                reason="目标位置与墙体重叠：家具轮廓不得与墙体相交，请离墙再远一些",
                target=asset,
                before=before,
            )
        conflict = find_asset_conflict(ctx.assets, moved, clearance_mm=ctx.policy.collision_clearance_mm)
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
        rotated = _copy(asset, rotation_deg=op.rotation_deg)
        wall_id = ctx.wall_conflict(rotated)
        if wall_id is not None:
            return _result(
                index,
                self.kind,
                "rejected",
                f"「{asset.label}」旋转到 {op.rotation_deg}° 会压进墙体",
                reason="旋转后的轮廓与墙体重叠：请先把家具挪离墙面，或换一个角度",
                target=asset,
                before=before,
            )
        conflict = find_asset_conflict(ctx.assets, rotated, clearance_mm=ctx.policy.collision_clearance_mm)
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
            # A paraphrased id ("floor_lamp") still lands on the real piece when
            # it is unambiguous; otherwise the rejection lists what exists.
            folded = catalog_id.casefold()
            near = [
                item["id"]
                for item in load_asset_catalog()["assets"]
                if folded and (folded in item["id"] or item["id"] in folded)
            ]
            if len(near) == 1:
                op.catalog_id = near[0]
                return None
            choices = catalog_choices(category) or catalog_choices(canonical_category(op.category))
            listing = "、".join(f"{item['id']}（{item['name']}）" for item in choices[:6]) or "（该品类无素材）"
            return f"素材库中没有「{catalog_id}」；该品类可用：{listing}"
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
        rotation = (
            op.rotation_deg
            if op.rotation_deg is not None
            else (180 if op.placement == "against_wall" else 0)
        )
        half_x, half_y = _axis_half_extents(width, depth, rotation)
        margin_x, margin_y = _placement_margins(ctx, half_x, half_y)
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
        spacing = op.spacing_mm or 650
        intent_index = len(ctx.spec.object_intents) + 1
        explicit_position = op.x_mm is not None or op.y_mm is not None or op.placement is not None
        where = room.name if room else "当前层"
        placed: list[RenderAsset] = []
        first_nudge = 0.0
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
            requested = instance.position
            free: Point2D | None = None
            nudge = 0.0
            if conflict is not None:
                # Let the deterministic spiral look for a free spot: always when
                # the caller gave no position, and as a small nudge when it did,
                # so a slightly-off estimate lands next to the target instead of
                # failing the operation.
                free = first_free_placement(
                    ctx.assets,
                    width_mm=instance.width_mm,
                    depth_mm=instance.depth_mm,
                    room_bounds=_engine_bounds(bounds),
                    rotation_deg=rotation,
                    margin_mm=250,
                )
                if free is not None:
                    nudge = math.hypot(free.x_mm - requested.x_mm, free.y_mm - requested.y_mm)
                    small = max(instance.width_mm, instance.depth_mm) <= SMALL_PIECE_MM
                    if not explicit_position or small or nudge <= ctx.policy.add_nudge_limit_mm:
                        instance.position = free
                        conflict = find_asset_conflict(
                            ctx.assets, instance, clearance_mm=ctx.policy.collision_clearance_mm
                        )
            if conflict is not None:
                hint = "指定位置被占用" if explicit_position else f"{where}内没有足够空位"
                if free is not None:
                    hint += f"；最近空位在 ({free.x_mm}, {free.y_mm})，可改用该坐标"
                return _result(
                    index,
                    self.kind,
                    "rejected",
                    f"「{item['name']}」放入{where} ({requested.x_mm}, "
                    f"{requested.y_mm}) 与「{conflict.label}」重叠",
                    reason=f"{hint}：与「{conflict.label}」脚印重叠",
                    conflicts_with=conflict,
                )
            wall_id = ctx.wall_conflict(instance)
            if wall_id is not None:
                hint = "指定位置压在墙上" if explicit_position else f"{where}内这个落位压在墙上"
                return _result(
                    index,
                    self.kind,
                    "rejected",
                    f"「{item['name']}」放入{where} ({instance.position.x_mm}, "
                    f"{instance.position.y_mm}) 会压进墙体",
                    reason=f"{hint}：家具轮廓不得与墙体相交",
                )
            if quantity_index == 0:
                first_nudge = nudge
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
        adjusted = f"，已就近调整 {first_nudge:.0f} mm 避让" if first_nudge > 1 else ""
        return _result(
            index,
            self.kind,
            "applied",
            f"「{item['name']}」{count}放入{where} ({placed[0].position.x_mm}, {placed[0].position.y_mm}){adjusted}",
            target=placed[0],
            after={"position": _position_of(placed[0]), "catalog_id": catalog_id},
        )


# --------------------------------------------------------------------------- registry

# Parametric appliances the agent may model itself when the catalog lacks them.
# Dimensions are the common Chinese-market footprints; the op can override.
MODELED_KINDS: dict[str, dict[str, int]] = {
    "washing_machine": {"width_mm": 600, "depth_mm": 600, "height_mm": 850, "label": "滚筒洗衣机"},
    "refrigerator": {"width_mm": 600, "depth_mm": 650, "height_mm": 1800, "label": "冰箱"},
    "generic_appliance": {"width_mm": 600, "depth_mm": 600, "height_mm": 900, "label": "家电"},
}
_WATER_POINT_KINDS = {"water_terminal", "drain_terminal", "floor_drain", "gas_terminal"}
# User-added plumbing terminals: kind mapping, default labels, elevations and
# the Chinese system names used in replies.
MEP_POINT_KINDS = {"cold_water": "water_terminal", "hot_water": "water_terminal", "drainage": "drain_terminal", "gas": "gas_terminal", "power": "socket"}
MEP_DEFAULT_LABELS = {"cold_water": "给水点", "hot_water": "热水点", "drainage": "排水点", "gas": "燃气点", "power": "插座"}
MEP_ELEVATIONS = {"cold_water": 450, "hot_water": 450, "drainage": 0, "gas": 900, "power": 300}
MEP_SYSTEM_LABELS = {"cold_water": "给水", "hot_water": "热水", "drainage": "排水", "gas": "燃气", "power": "插座"}


def _model_kind_for(text: str) -> str:
    folded = (text or "").casefold()
    if "洗衣" in folded or "washer" in folded or "washing" in folded:
        return "washing_machine"
    if "冰箱" in folded or "fridge" in folded or "refrigerator" in folded:
        return "refrigerator"
    return "generic_appliance"


class ModelAssetTool(Tool):
    """自主建模: the agent authors a parametric piece when the catalog lacks it.

    Generalized beyond appliances: ANY category the catalog cannot serve is
    modelable (洗碗机、烘干机、宠物窝……), defaulting to a readable box form
    with per-kind styling when known.  Guard-rails: the category must have NO
    catalog pieces (the official catalog always wins), and the placement is
    plumbing-aware for water-consuming kinds.  The piece is replayed from the
    intent on every rebuild.
    """

    kind = "model_asset"

    def precheck(self, op: ModelAssetOp, ctx: ToolContext) -> str | None:
        category = canonical_category(op.category)
        if catalog_choices(category):
            return f"素材库「{category}」有现成条目，请直接用 add_asset 而不是自主建模"
        if category in DEFAULT_CATALOG_ID:
            return f"「{category}」由素材库覆盖，请用 add_asset；自主建模只用于素材库没有的品类"
        return None

    def apply(self, op: ModelAssetOp, ctx: ToolContext, index: int = 1) -> OpResult:
        category = canonical_category(op.category)
        kind = _model_kind_for(f"{op.category} {op.label} {op.style_hint or ''}")
        preset = MODELED_KINDS.get(kind) or {"width_mm": 600, "depth_mm": 600, "height_mm": 900, "label": category}
        width = op.width_mm or preset["width_mm"]
        depth = op.depth_mm or preset["depth_mm"]
        height = op.height_mm or preset["height_mm"]
        label = op.label or preset["label"]
        room = ctx.room_for(None, op.room_name)
        bounds = ctx.bounds_for(room)
        margin_x = max(250, width // 2 + 100 + ctx.wall_half_mm())
        margin_y = max(250, depth // 2 + 100 + ctx.wall_half_mm())
        anchor = _point((bounds[0] + bounds[1]) // 2, (bounds[2] + bounds[3]) // 2)
        steps = ["参数化几何", "贴图", "水管感知布置"]
        # Plumbing anchor: the nearest water/drain point inside the room bounds.
        near_water = None
        if room is not None:
            min_x, max_x, min_y, max_y = bounds
            for point in ctx.mep_points:
                if (point.point_kind or "") not in _WATER_POINT_KINDS:
                    continue
                x, y = point.position.x_mm, point.position.y_mm
                if min_x - 200 <= x <= max_x + 200 and min_y - 200 <= y <= max_y + 200:
                    near_water = point
                    break
        if op.x_mm is not None or op.y_mm is not None:
            anchor = _point(
                op.x_mm if op.x_mm is not None else anchor.x_mm,
                op.y_mm if op.y_mm is not None else anchor.y_mm,
            )
        elif near_water is not None:
            # Sit the appliance against the water point, pulled towards the
            # room centre so the machine fronts the room, not the wall.
            dx = anchor.x_mm - near_water.position.x_mm
            dy = anchor.y_mm - near_water.position.y_mm
            norm = math.hypot(dx, dy) or 1.0
            anchor = _point(
                int(near_water.position.x_mm + dx / norm * (depth / 2 + 120)),
                int(near_water.position.y_mm + dy / norm * (depth / 2 + 120)),
            )
        else:
            free = first_free_placement(
                ctx.assets, width_mm=width, depth_mm=depth, room_bounds=_engine_bounds(bounds),
                rotation_deg=op.rotation_deg or 0, margin_mm=250,
            )
            if free is not None:
                anchor = free
        final = _clamp(anchor, bounds, margin_x, margin_y)
        rotation = (op.rotation_deg or 0) % 360
        instance = RenderAsset(
            id=f"asset_modeled_{len(ctx.spec.object_intents) + 1:03d}",
            catalog_id=f"agent:{kind}",
            label=label,
            category=category,
            position=final,
            width_mm=width,
            depth_mm=depth,
            height_mm=height,
            rotation_deg=rotation,
            material_id="mat_cabinet_white",
            room_name=op.room_name,
            movable=True,
            provenance="custom_match",
            confidence=0.9,
            custom_params={"agent_model": kind, "model_category": category, "under_clearance_mm": 0, "style_hint": op.style_hint or ""},
        )
        wall_id = ctx.wall_conflict(instance)
        if wall_id is not None:
            return _result(index, self.kind, "rejected", f"「{label}」建模落位 ({final.x_mm}, {final.y_mm}) 会压进墙体", reason="建模落位与墙体重叠：请给出离墙更远的位置", )
        conflict = find_asset_conflict(ctx.assets, instance, clearance_mm=ctx.policy.collision_clearance_mm)
        if conflict is not None:
            free = first_free_placement(
                ctx.assets, width_mm=width, depth_mm=depth, room_bounds=_engine_bounds(bounds),
                rotation_deg=rotation, margin_mm=250,
            )
            if free is not None:
                instance.position = free
                conflict = find_asset_conflict(ctx.assets, instance, clearance_mm=ctx.policy.collision_clearance_mm)
        if conflict is not None:
            return _result(index, self.kind, "rejected", f"「{label}」建模落位与「{conflict.label}」重叠", reason="落位被占用且房间内没有空位")
        where = f"{room.name} " if room else ""
        water_note = f"给排水点（{near_water.label}）旁" if near_water is not None else "最近空位"
        ctx.assets.append(instance)
        ctx.spec.object_intents.append(
            ObjectIntent(
                category=category,
                room_name=op.room_name,
                quantity=1,
                parameters={
                    "action": "add",
                    "source": "agent_modeled",
                    "model_kind": kind,
                    "category": category,
                    "label": label,
                    "width_mm": width,
                    "depth_mm": depth,
                    "height_mm": height,
                    "x_mm": instance.position.x_mm,
                    "y_mm": instance.position.y_mm,
                    "rotation_deg": rotation,
                },
                source_text=op.style_hint or None,
            )
        )
        return _result(
            index,
            self.kind,
            "applied",
            f"已自主建模「{label}」并布置在{where}{water_note}（{'/'.join(steps)} 完成）",
            target=instance,
            after={"x_mm": instance.position.x_mm, "y_mm": instance.position.y_mm,
                   "rotation_deg": rotation, "modeling_steps": steps},
        )


class AddMepPointTool(Tool):
    """新增水电点位: "洗衣机放阳台" needs a water point and a drain first.

    The terminal rides on the spec (``user_mep_points``), so rebuilds
    reproduce it, the review reads it like any other terminal (socket-near-
    water checks light up), and a ``model_asset`` in the same turn places the
    appliance right next to it.
    """

    kind = "add_mep_point"

    def precheck(self, op: AddMepPointOp, ctx: ToolContext) -> str | None:
        return None

    def apply(self, op: AddMepPointOp, ctx: ToolContext, index: int = 1) -> OpResult:
        room = ctx.room_for(None, op.room_name)
        bounds = ctx.bounds_for(room)
        anchor = _point((bounds[0] + bounds[1]) // 2, (bounds[2] + bounds[3]) // 2)
        near = next((item for item in ctx.assets if item.id == (op.near_asset_id or "")), None)
        if op.x_mm is not None and op.y_mm is not None:
            anchor = _point(op.x_mm, op.y_mm)
        elif near is not None:
            # Beside the appliance, pulled towards the room centre so the
            # point fronts the room instead of hiding behind the machine.
            dx = anchor.x_mm - near.position.x_mm
            dy = anchor.y_mm - near.position.y_mm
            norm = math.hypot(dx, dy) or 1.0
            anchor = _point(
                int(near.position.x_mm + dx / norm * (max(near.width_mm, near.depth_mm) / 2 + 140)),
                int(near.position.y_mm + dy / norm * (max(near.width_mm, near.depth_mm) / 2 + 140)),
            )
        anchor = _clamp(anchor, bounds, 120, 120)
        label = op.label or MEP_DEFAULT_LABELS[op.system]
        point = MepPoint(
            id=f"mep_user_{op.system}_{len(ctx.spec.user_mep_points) + 1:03d}",
            system=op.system,
            label=label,
            position=anchor,
            elevation_mm=MEP_ELEVATIONS[op.system],
            provenance="user_added",
            confidence=0.85,
            point_kind=MEP_POINT_KINDS[op.system],
        )
        ctx.spec.user_mep_points.append(point)
        # Same-turn visibility: a model_asset later in this batch places the
        # appliance against this point immediately.
        ctx.mep_points.append(point)
        where = room.name if room else "平面"
        beside = f"「{near.label}」旁" if near is not None else ""
        return _result(
            index,
            self.kind,
            "applied",
            f"已在{where}{beside}新增{MEP_SYSTEM_LABELS[op.system]}点位「{label}」（管线路由随水电图深化）",
            after={"x_mm": anchor.x_mm, "y_mm": anchor.y_mm, "system": op.system},
        )


DEFAULT_TOOLS: list[Tool] = [
    AddAssetTool(),
    ModelAssetTool(),
    AddMepPointTool(),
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
