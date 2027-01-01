from __future__ import annotations

import pytest
from pydantic import ValidationError

from residential_design.agent.ops import (
    AddAssetOp,
    ModelAssetOp,
    MoveAssetOp,
    OP_KINDS,
    RemoveAssetOp,
    RotateAssetOp,
    SetContextOp,
    intents_to_ops,
    op_label,
    parse_plan,
)
from residential_design.models import IntentResult, ObjectIntent, ProjectContext


def test_parse_plan_keeps_valid_ops_and_reports_each_bad_one():
    raw = {
        "ops": [
            {"kind": "move_asset", "asset_id": "sofa_1", "dx_mm": -200, "reason": "靠窗"},
            {"kind": "rotate_asset", "category": "沙发", "rotation_deg": 400},
            {"kind": "set_context", "floor_height_mm": 2000},
            {"kind": "teleport"},
            "junk",
        ]
    }
    ops, errors = parse_plan(raw)

    assert [op.kind for op in ops] == ["move_asset"]
    assert ops[0].dx_mm == -200 and ops[0].reason == "靠窗"
    assert len(errors) == 4
    assert any("rotate_asset.rotation_deg" in error for error in errors)
    assert any("set_context.floor_height_mm" in error for error in errors)
    assert any("kind=teleport" in error for error in errors)
    assert any("不是对象" in error for error in errors)


def test_parse_plan_tolerates_missing_ops_and_rejects_non_object():
    assert parse_plan({"note": "no change"}) == ([], [])
    assert parse_plan({"ops": "nope"})[1] == ["ops 必须是数组"]
    assert parse_plan("[]")[1] == ["智能体返回的不是 JSON 对象"]


@pytest.mark.parametrize(
    "model, payload",
    [
        (SetContextOp, {"kind": "set_context", "floor_height_mm": 4_501}),
        (SetContextOp, {"kind": "set_context", "bathroom_count": 11}),
        (MoveAssetOp, {"kind": "move_asset", "asset_id": "a", "dx_mm": 20_000}),
        (RotateAssetOp, {"kind": "rotate_asset", "asset_id": "a", "rotation_deg": -5}),
        (AddAssetOp, {"kind": "add_asset", "category": "sofa", "quantity": 13}),
        (AddAssetOp, {"kind": "add_asset", "category": "sofa", "x_mm": -1}),
    ],
)
def test_norms_are_encoded_in_the_op_schema(model, payload):
    """A schema-valid plan is already inside the executable envelope."""
    with pytest.raises(ValidationError):
        model.model_validate(payload)


def test_every_op_kind_is_registered_in_the_protocol():
    assert set(OP_KINDS) == {
        "add_asset", "model_asset", "add_mep_point", "move_asset", "rotate_asset", "remove_asset", "set_finish", "set_context"
    }


def test_op_labels_read_like_professional_verbs():
    assert op_label(ModelAssetOp(kind="model_asset", category="appliance", label="滚筒洗衣机", room_name="厨房")) == (
        "自主建模「滚筒洗衣机」@厨房"
    )
    assert op_label(AddAssetOp(kind="add_asset", category="table_lamp", room_name="客厅", quantity=2)) == (
        "新增 table_lamp@客厅 ×2"
    )
    assert op_label(MoveAssetOp(kind="move_asset", asset_id="sofa_1", dx_mm=-200)) == "移动 sofa_1 Δx-200"
    assert op_label(MoveAssetOp(kind="move_asset", category="沙发", room_name="客厅", placement="window")) == (
        "移动 沙发 客厅 window"
    )
    assert op_label(RotateAssetOp(kind="rotate_asset", asset_id="sofa_1", rotation_deg=90)) == "旋转 sofa_1 → 90°"
    assert op_label(RemoveAssetOp(kind="remove_asset", category="台灯")) == "删除 台灯"
    assert op_label(SetContextOp(kind="set_context", floor_height_mm=3000)) == "设置项目条件：floor_height_mm"


def test_intents_to_ops_bridges_context_and_every_action():
    intent = IntentResult(
        project_context=ProjectContext(area_min_m2=90, area_max_m2=100, floor_height_mm=2800),
        object_intents=[
            ObjectIntent(category="sofa", room_name="客厅", parameters={"action": "add", "catalog_id": "sofa_3seat_modern", "width_mm": 2400}),
            ObjectIntent(category="沙发", parameters={"action": "move", "dx_mm": -200, "placement": "靠窗"}),
            ObjectIntent(category="沙发", parameters={"action": "move", "rotation_deg": 90}),
            ObjectIntent(category="台灯", parameters={"action": "remove"}),
        ],
    )
    ops = intents_to_ops(intent)

    assert [op.kind for op in ops] == ["set_context", "add_asset", "move_asset", "rotate_asset", "remove_asset"]
    context = ops[0]
    assert context.area_min_m2 == 90 and context.floor_height_mm == 2800
    add = ops[1]
    assert add.catalog_id == "sofa_3seat_modern" and add.width_mm == 2400 and add.room_name == "客厅"
    move = ops[2]
    assert move.dx_mm == -200 and move.placement == "window" and move.category == "沙发"
    assert ops[3].rotation_deg == 90
    assert ops[4].category == "台灯"
