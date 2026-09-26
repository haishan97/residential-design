import pytest

from residential_design.clarification import (
    apply_clarification_answers,
    select_questions,
)
from residential_design.models import ClarificationAnswer, DraftResponse, IntentResult
from residential_design.rules import validate_spec
from residential_design.service import build_spec
from residential_design.store import SpecStore, VersionConflictError


def make_initial() -> DraftResponse:
    spec = build_spec("尽量合理", IntentResult())
    return DraftResponse(
        spec=spec,
        questions=select_questions(spec),
        validation=validate_spec(spec),
        provider_source="mock",
        model="mock",
    )


def make_version_two(initial: DraftResponse) -> DraftResponse:
    return apply_clarification_answers(
        initial,
        [
            ClarificationAnswer(
                question_id="required.area_range",
                value={"min_m2": 70, "max_m2": 80},
            )
        ],
    )


def test_store_persists_immutable_versions(tmp_path):
    path = tmp_path / "specs.db"
    store = SpecStore(path)
    store.initialize()
    initial = store.save_initial(make_initial())
    second = store.append(make_version_two(initial), expected_latest_version=1)

    reopened = SpecStore(path)
    reopened.initialize()

    assert reopened.get(initial.spec.project_id).spec.spec_version == 2
    assert reopened.get(initial.spec.project_id, 1).spec.parent_version is None
    assert reopened.get(initial.spec.project_id, 2).spec.parent_version == 1
    summaries = reopened.list_versions(initial.spec.project_id)
    assert [summary.spec_version for summary in summaries] == [1, 2]
    assert second.spec.project_context.area_max_m2 == 80


def test_stale_append_is_rejected(tmp_path):
    store = SpecStore(tmp_path / "specs.db")
    store.initialize()
    initial = store.save_initial(make_initial())
    second = make_version_two(initial)
    store.append(second, expected_latest_version=1)

    with pytest.raises(VersionConflictError) as exc_info:
        store.append(second, expected_latest_version=1)

    assert exc_info.value.expected == 1
    assert exc_info.value.actual == 2

