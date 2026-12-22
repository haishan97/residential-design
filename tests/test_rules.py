from residential_design.models import (
    DoorDraft,
    Outcome,
    Point2D,
    ProjectContext,
    ProjectSpec,
    RoomDraft,
    ObjectIntent,
)
from residential_design.rules import validate_spec


def complete_context() -> ProjectContext:
    return ProjectContext(
        area_min_m2=80,
        area_max_m2=100,
        floor_height_mm=2800,
        structure_type="shear_wall",
        building_condition="renovation",
        kitchen_type="closed",
        bathroom_count=1,
        bathroom_locations=["东南角现状卫生间"],
    )


def test_complete_basic_spec_passes():
    spec = ProjectSpec(source_text="测试", project_context=complete_context())

    result = validate_spec(spec)

    assert result.outcome == Outcome.PASS


def test_door_wider_than_host_fails():
    spec = ProjectSpec(
        source_text="测试",
        project_context=complete_context(),
        doors=[DoorDraft(host_wall_length_mm=800, width_mm=900)],
    )

    result = validate_spec(spec)

    assert result.outcome == Outcome.FAIL
    assert any(item.rule_id == "GEO.DOOR.WITHIN_HOST" for item in result.findings)


def test_self_intersecting_room_fails():
    room = RoomDraft(
        name="错误房间",
        boundary=[
            Point2D(x_mm=0, y_mm=0),
            Point2D(x_mm=1000, y_mm=1000),
            Point2D(x_mm=0, y_mm=1000),
            Point2D(x_mm=1000, y_mm=0),
        ],
    )
    spec = ProjectSpec(
        source_text="测试", project_context=complete_context(), rooms=[room]
    )

    result = validate_spec(spec)

    assert result.outcome == Outcome.FAIL
    assert any(item.rule_id == "GEO.ROOM.VALID_POLYGON" for item in result.findings)


def test_entry_door_candidate_dimension_is_checked():
    spec = ProjectSpec(
        source_text="增加入户门",
        project_context=complete_context(),
        object_intents=[
            ObjectIntent(category="entry_door", parameters={"width_mm": 800, "height_mm": 1900})
        ],
    )

    result = validate_spec(spec)

    assert result.checked_rule_count == 13
    assert any(item.rule_id == "CANDIDATE.CN.RES.ENTRY_DOOR.MIN" for item in result.findings)


def test_partial_bathroom_locations_ask_instead_of_failing():
    context = complete_context().model_copy(
        update={"bathroom_count": 2, "bathroom_locations": ["主卧内"]}
    )
    spec = ProjectSpec(source_text="两卫，主卧带主卫", project_context=context)

    result = validate_spec(spec)

    assert result.outcome == Outcome.ASK
    finding = next(item for item in result.findings if item.rule_id == "INPUT.BATHROOM.COUNT_MATCH")
    assert finding.outcome == Outcome.ASK
    assert finding.severity.value == "must"
    assert "还需确认其余 1 个的位置" in finding.message
    assert finding.actual == {"count": 2, "locations": ["主卧内"]}
