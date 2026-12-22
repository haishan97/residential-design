from residential_design.clarification import select_questions
from residential_design.models import IntentResult
from residential_design.service import build_spec


def test_questions_are_limited_and_prioritized():
    spec = build_spec("尽量合理", IntentResult())

    questions = select_questions(spec)

    assert len(questions) == 3
    assert [question.id for question in questions] == [
        "required.area_range",
        "required.floor_height",
        "required.structure_type",
    ]
    assert all(question.blocking for question in questions)


def test_defaults_are_visible_assumptions():
    spec = build_spec("尽量合理", IntentResult())

    paths = {assumption.field_path for assumption in spec.assumptions}

    assert "/defaults/door_height_mm" in paths
    assert "/defaults/socket_height_mm" in paths
    assert all(assumption.status == "active" for assumption in spec.assumptions)

