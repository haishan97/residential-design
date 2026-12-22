import pytest

from residential_design.clarification import (
    ClarificationValueError,
    apply_clarification_answers,
    select_questions,
)
from residential_design.models import (
    ClarificationAnswer,
    DraftResponse,
    IntentResult,
)
from residential_design.rules import validate_spec
from residential_design.service import build_spec


def incomplete_response() -> DraftResponse:
    spec = build_spec("尽量合理", IntentResult())
    return DraftResponse(
        spec=spec,
        questions=select_questions(spec),
        validation=validate_spec(spec),
        provider_source="mock",
        model="mock",
    )


def test_answers_create_next_version_and_next_question_batch():
    current = incomplete_response()

    updated = apply_clarification_answers(
        current,
        [
            ClarificationAnswer(
                question_id="required.area_range",
                value={"min_m2": 80, "max_m2": 95},
            ),
            ClarificationAnswer(
                question_id="required.floor_height",
                value={"value": 2.8, "unit": "m"},
            ),
            ClarificationAnswer(
                question_id="required.structure_type", value="shear_wall"
            ),
        ],
    )

    assert updated.spec.spec_version == 2
    assert updated.spec.parent_version == 1
    assert updated.spec.project_context.area_min_m2 == 80
    assert updated.spec.project_context.floor_height_mm == 2800
    assert updated.provider_source == "deterministic:clarification"
    assert updated.model == "none"
    assert [question.id for question in updated.questions] == [
        "required.bathrooms",
        "required.kitchen_type",
        "required.building_condition",
    ]
    assert len(updated.spec.provenance) == 3


def test_invalid_floor_height_unit_is_rejected_without_mutating_current():
    current = incomplete_response()

    with pytest.raises(ClarificationValueError, match="unit must be m or mm"):
        apply_clarification_answers(
            current,
            [
                ClarificationAnswer(
                    question_id="required.floor_height",
                    value={"value": 2.8, "unit": "cm"},
                )
            ],
        )

    assert current.spec.spec_version == 1
    assert current.spec.project_context.floor_height_mm is None


def test_only_currently_open_questions_can_be_answered():
    current = incomplete_response()

    with pytest.raises(ClarificationValueError, match="not open"):
        apply_clarification_answers(
            current,
            [
                ClarificationAnswer(
                    question_id="required.kitchen_type", value="closed"
                )
            ],
        )

