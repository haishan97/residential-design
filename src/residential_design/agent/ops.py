"""Typed operation protocol shared by the chat agent and the workbench.

Every change an agent makes to a project is expressed as an ``Op``: a typed,
id-addressed command with a short reason.  The viewport emits the same kind of
command when a user drags a piece, so "what the user types" and "what the
workbench does" share one vocabulary and go through one validation path.

Norms are encoded in the field constraints (floor height 2200-4500 mm,
relative moves <= 10 m, quantity 1-12, ...), so a schema-valid plan is already
inside the executable envelope; tools add the semantic checks (target exists,
no collision, catalog id known).
"""
from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, TypeAdapter, ValidationError

from ..models import IntentResult, ObjectIntent, StrictModel


OP_CONTRACT_VERSION = "1.0"

Placement = Literal["center", "against_wall", "left", "right", "window"]

Coordinate = Annotated[int, Field(ge=0, le=50_000)]
Delta = Annotated[int, Field(ge=-10_000, le=10_000)]
Rotation = Annotated[int, Field(ge=0, le=359)]
Quantity = Annotated[int, Field(ge=1, le=12)]
Dimension = Annotated[int, Field(ge=40, le=10_000)]


class _OpBase(StrictModel):
    """Common fields.  ``reason`` is shown in the process trace."""

    reason: str = Field(default="", max_length=300)


class AddAssetOp(_OpBase):
    kind: Literal["add_asset"]
    category: str = Field(min_length=1, max_length=40)
    room_name: str | None = Field(default=None, max_length=40)
    catalog_id: str | None = Field(default=None, max_length=80)
    quantity: Quantity = 1
    width_mm: Dimension | None = None
    depth_mm: Dimension | None = None
    height_mm: Dimension | None = None
    placement: Placement | None = None
    x_mm: Coordinate | None = None
    y_mm: Coordinate | None = None
    rotation_deg: Rotation | None = None
    spacing_mm: int | None = Field(default=None, ge=100, le=5_000)


class ModelAssetOp(_OpBase):
    """Agent-authored parametric piece.

    Only legitimate when the catalog cannot serve the request: the tool
    refuses when the requested category has catalog pieces.  The result is a
    parametric appliance (washing machine, refrigerator) placed with plumbing
    awareness, so "我要洗衣机" works even with an empty appliance catalog.
    """

    kind: Literal["model_asset"]
    category: str = Field(min_length=1, max_length=40)
    label: str = Field(min_length=1, max_length=60)
    room_name: str | None = Field(default=None, max_length=40)
    style_hint: str | None = Field(default=None, max_length=200)
    width_mm: Dimension | None = None
    depth_mm: Dimension | None = None
    height_mm: Dimension | None = None
    x_mm: Coordinate | None = None
    y_mm: Coordinate | None = None
    rotation_deg: Rotation | None = None


class AddMepPointOp(_OpBase):
    """Add a plumbing / gas terminal so appliances can be placed sensibly.

    "洗衣机放阳台" needs a water point and a drain first: without them the
    appliance has nowhere honest to go.  The point rides on the spec, so it
    survives rebuilds and the review reads it like any other terminal.
    """

    kind: Literal["add_mep_point"]
    system: Literal["cold_water", "hot_water", "drainage", "gas", "power"]
    label: str | None = Field(default=None, max_length=40)
    room_name: str | None = Field(default=None, max_length=40)
    x_mm: Coordinate | None = None
    y_mm: Coordinate | None = None
    near_asset_id: str | None = Field(default=None, max_length=120)


class _TargetedOp(_OpBase):
    """Address one existing piece.

    Prefer ``asset_id`` (stable id from the scene snapshot).  The
    ``(category, room_name)`` pair is the fallback when the user describes the
    piece in words; it must resolve to exactly one asset or the op is rejected.
    """

    asset_id: str | None = Field(default=None, max_length=120)
    category: str | None = Field(default=None, max_length=40)
    room_name: str | None = Field(default=None, max_length=40)


class MoveAssetOp(_TargetedOp):
    kind: Literal["move_asset"]
    dx_mm: Delta | None = None
    dy_mm: Delta | None = None
    to_x_mm: Coordinate | None = None
    to_y_mm: Coordinate | None = None
    placement: Placement | None = None


class RotateAssetOp(_TargetedOp):
    kind: Literal["rotate_asset"]
    rotation_deg: Rotation


class RemoveAssetOp(_TargetedOp):
    kind: Literal["remove_asset"]


class SetFinishOp(_TargetedOp):
    kind: Literal["set_finish"]
    material_id: str = Field(min_length=1, max_length=40)


class SetContextOp(_OpBase):
    kind: Literal["set_context"]
    area_min_m2: float | None = Field(default=None, gt=0, le=10_000)
    area_max_m2: float | None = Field(default=None, gt=0, le=10_000)
    floor_height_mm: int | None = Field(default=None, ge=2_200, le=4_500)
    kitchen_type: Literal["open", "closed", "semi_open"] | None = None
    bathroom_count: int | None = Field(default=None, ge=0, le=10)
    building_condition: Literal["new", "existing", "renovation"] | None = None
    structure_type: Literal["frame", "shear_wall", "masonry", "mixed", "unknown"] | None = None


Op = Annotated[
    AddAssetOp | ModelAssetOp | AddMepPointOp | MoveAssetOp | RotateAssetOp | RemoveAssetOp | SetFinishOp | SetContextOp,
    Field(discriminator="kind"),
]
OP_ADAPTER: TypeAdapter[Op] = TypeAdapter(Op)
OP_BY_KIND: dict[str, type[StrictModel]] = {
    "add_asset": AddAssetOp,
    "model_asset": ModelAssetOp,
    "add_mep_point": AddMepPointOp,
    "move_asset": MoveAssetOp,
    "rotate_asset": RotateAssetOp,
    "remove_asset": RemoveAssetOp,
    "set_finish": SetFinishOp,
    "set_context": SetContextOp,
}
OP_KINDS: tuple[str, ...] = tuple(OP_BY_KIND)


class OpPlan(StrictModel):
    """One kernel response: an ordered batch of operations plus a short note."""

    ops: list[Op] = Field(default_factory=list)
    note: str = Field(default="", max_length=500)


class OpResult(StrictModel):
    """Structured outcome of one operation; this is what the kernel observes."""

    op_index: int = Field(ge=1)
    kind: str
    status: Literal["applied", "rejected", "noop"]
    summary: str = Field(min_length=1, max_length=400)
    reason: str | None = Field(default=None, max_length=400)
    target_asset_id: str | None = None
    conflicts_with: str | None = None
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None


class OverlayPatch(StrictModel):
    """An id-addressed transform to persist through the same overlay path the
    viewport drag uses (position / rotation / finish)."""

    asset_id: str
    position_x_mm: int | None = None
    position_y_mm: int | None = None
    rotation_deg: int | None = None
    finish_material_id: str | None = None


def parse_plan(raw: dict[str, Any]) -> tuple[list[Any], list[str]]:
    """Tolerant plan parsing.

    Valid ops are kept in order; each malformed entry becomes a human-readable
    error string so the runtime can surface it instead of discarding the whole
    plan because one op was off.
    """
    if not isinstance(raw, dict):
        return [], ["智能体返回的不是 JSON 对象"]
    items = raw.get("ops")
    if items is None:
        return [], []
    if not isinstance(items, list):
        return [], ["ops 必须是数组"]
    ops: list[Any] = []
    errors: list[str] = []
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            errors.append(f"第 {index} 项不是对象")
            continue
        kind = str(item.get("kind", ""))
        model = OP_BY_KIND.get(kind)
        if model is None:
            errors.append(f"第 {index} 项 kind={kind or '(缺失)'} 不受支持")
            continue
        try:
            ops.append(model.model_validate(item))
        except ValidationError as exc:
            first = exc.errors()[0] if exc.errors() else None
            field = ".".join(str(part) for part in first["loc"]) if first else "?"
            errors.append(f"第 {index} 项 {kind}.{field} 超出可执行范围")
    return ops, errors


def op_to_dict(op: Any) -> dict[str, Any]:
    return op.model_dump(mode="json", exclude_none=True)


def op_label(op: Any) -> str:
    """Short professional verb phrase used in traces and memory lines."""
    kind = op.kind
    if kind == "add_asset":
        where = f"@{op.room_name}" if op.room_name else ""
        count = f" ×{op.quantity}" if op.quantity > 1 else ""
        return f"新增 {op.category}{where}{count}"
    if kind == "model_asset":
        where = f"@{op.room_name}" if op.room_name else ""
        return f"自主建模「{op.label}」{where}"
    if kind == "add_mep_point":
        where = f"@{op.room_name}" if op.room_name else ""
        return f"新增{op.system}{where}"
    target = getattr(op, "asset_id", None) or " ".join(
        part for part in (getattr(op, "category", None), getattr(op, "room_name", None)) if part
    ) or ""
    if kind == "move_asset":
        parts = []
        if op.dx_mm:
            parts.append(f"Δx{op.dx_mm:+d}")
        if op.dy_mm:
            parts.append(f"Δy{op.dy_mm:+d}")
        if op.to_x_mm is not None or op.to_y_mm is not None:
            parts.append(f"→({op.to_x_mm},{op.to_y_mm})")
        if op.placement:
            parts.append(op.placement)
        return f"移动 {target} {' '.join(parts)}".strip()
    if kind == "rotate_asset":
        return f"旋转 {target} → {op.rotation_deg}°"
    if kind == "remove_asset":
        return f"删除 {target}"
    if kind == "set_finish":
        return f"换材质 {target} → {op.material_id}"
    if kind == "set_context":
        changed = [name for name, value in op.model_dump(exclude={"kind", "reason"}).items() if value is not None]
        return f"设置项目条件：{', '.join(changed)}" if changed else "设置项目条件（无字段）"
    return kind


# --------------------------------------------------------------------------- intent bridge


_CONTEXT_LABELS = {
    "area_min_m2": "最小面积",
    "area_max_m2": "最大面积",
    "floor_height_mm": "层高",
    "structure_type": "结构形式",
    "building_condition": "房屋状态",
    "kitchen_type": "厨房形式",
    "bathroom_count": "卫生间数量",
}


_PLACEMENT_ALIASES = {
    "居中": "center",
    "center": "center",
    "靠墙": "against_wall",
    "贴墙": "against_wall",
    "against_wall": "against_wall",
    "左侧": "left",
    "left": "left",
    "右侧": "right",
    "right": "right",
    "靠窗": "window",
    "window": "window",
}


def intents_to_ops(intent: IntentResult) -> list[Any]:
    """Bridge the legacy ``IntentResult`` contract onto the op protocol.

    Used by the offline mock kernel and by callers that still hold an
    ``IntentResult``; it is lossless for every field the engine consumes.
    """
    ops: list[Any] = []
    context = {
        key: value
        for key, value in intent.project_context.model_dump().items()
        if value is not None and value != []
    }
    context.pop("bathroom_locations", None)
    if context:
        ops.append(SetContextOp(kind="set_context", reason="项目条件", **context))
    for item in intent.object_intents:
        op = _intent_to_op(item)
        if op is not None:
            ops.append(op)
    return ops


def _intent_to_op(item: ObjectIntent) -> Any | None:
    parameters = item.parameters
    action = str(parameters.get("action", "add"))
    placement = _PLACEMENT_ALIASES.get(str(parameters.get("placement", "")))
    common: dict[str, Any] = {"reason": item.source_text or ""}
    if action == "add":
        return AddAssetOp(
            kind="add_asset",
            category=item.category,
            room_name=item.room_name,
            catalog_id=str(parameters["catalog_id"]) if parameters.get("catalog_id") else None,
            quantity=item.quantity,
            width_mm=_int(parameters.get("width_mm")),
            depth_mm=_int(parameters.get("depth_mm")),
            height_mm=_int(parameters.get("height_mm")),
            placement=placement,
            x_mm=_int(parameters.get("x_mm")),
            y_mm=_int(parameters.get("y_mm")),
            rotation_deg=_int(parameters.get("rotation_deg")),
            **common,
        )
    if action == "move":
        if parameters.get("rotation_deg") is not None and not any(
            key in parameters for key in ("dx_mm", "dy_mm", "x_mm", "y_mm", "placement")
        ):
            return RotateAssetOp(
                kind="rotate_asset",
                category=item.category,
                room_name=item.room_name,
                rotation_deg=int(parameters["rotation_deg"]) % 360,
                **common,
            )
        return MoveAssetOp(
            kind="move_asset",
            category=item.category,
            room_name=item.room_name,
            dx_mm=_int(parameters.get("dx_mm")),
            dy_mm=_int(parameters.get("dy_mm")),
            to_x_mm=_int(parameters.get("x_mm")),
            to_y_mm=_int(parameters.get("y_mm")),
            placement=placement,
            **common,
        )
    if action == "remove":
        return RemoveAssetOp(kind="remove_asset", category=item.category, room_name=item.room_name, **common)
    return None


def _int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def context_op_summary(op: SetContextOp) -> str:
    values = op.model_dump(exclude={"kind", "reason"}, exclude_none=True)
    return "、".join(f"{_CONTEXT_LABELS.get(key, key)}={value}" for key, value in values.items())
