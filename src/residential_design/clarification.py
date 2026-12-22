from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, UTC
import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .models import (
    ClarificationOption,
    ClarificationQuestion,
    ClarificationAnswer,
    DraftResponse,
    Origin,
    ProjectSpec,
    Provenance,
)
from .rules import validate_spec


@dataclass(frozen=True)
class QuestionRule:
    id: str
    field_path: str
    priority: int
    missing: Callable[[ProjectSpec], bool]
    prompt: str
    why: str
    options: tuple[tuple[str, str, Any], ...] = ()


QUESTION_RULES = (
    QuestionRule(
        id="required.area_range",
        field_path="/project_context/area_range",
        priority=100,
        missing=lambda spec: spec.project_context.area_min_m2 is None
        or spec.project_context.area_max_m2 is None,
        prompt="请确认住宅设计面积范围（平方米）。",
        why="面积范围决定房间数量、尺度和物件目录的可行组合。",
    ),
    QuestionRule(
        id="required.floor_height",
        field_path="/project_context/floor_height_mm",
        priority=95,
        missing=lambda spec: spec.project_context.floor_height_mm is None,
        prompt="请确认原始层高（毫米或米）。",
        why="层高用于计算完成面净高、吊顶和管线空间。",
    ),
    QuestionRule(
        id="required.structure_type",
        field_path="/project_context/structure_type",
        priority=90,
        missing=lambda spec: spec.project_context.structure_type is None,
        prompt="请确认结构形式，或提供可信的原始结构图。",
        why="结构形式决定墙体能否调整以及穿墙、开孔限制。",
        options=(
            ("frame", "框架结构", "frame"),
            ("shear_wall", "剪力墙结构", "shear_wall"),
            ("unknown", "暂不确定", "unknown"),
        ),
    ),
    QuestionRule(
        id="required.bathrooms",
        field_path="/project_context/bathrooms",
        priority=85,
        missing=lambda spec: spec.project_context.bathroom_count is None
        or (
            spec.project_context.bathroom_count > 0
            and not spec.project_context.bathroom_locations
        ),
        prompt="请确认卫生间数量及其现状位置（主卫 / 公卫 / 客卫）。",
        why="主卫与公卫分开布置会影响排水立管、湿区划分和卧室私密性。",
    ),
    QuestionRule(
        id="required.kitchen_type",
        field_path="/project_context/kitchen_type",
        priority=80,
        missing=lambda spec: spec.project_context.kitchen_type is None,
        prompt="厨房采用开放式、封闭式还是半开放式？",
        why="厨房形式影响防火、燃气、通风和门洞设计。",
        options=(
            ("closed", "封闭式", "closed"),
            ("open", "开放式", "open"),
            ("semi_open", "半开放式", "semi_open"),
        ),
    ),
    QuestionRule(
        id="required.building_condition",
        field_path="/project_context/building_condition",
        priority=75,
        missing=lambda spec: spec.project_context.building_condition is None,
        prompt="这是新房、现有住房还是旧房改造？",
        why="现状条件影响拆改范围、测绘精度和隐蔽工程风险。",
        options=(
            ("new", "新房", "new"),
            ("existing", "现有住房", "existing"),
            ("renovation", "旧房改造", "renovation"),
        ),
    ),
)


def select_questions(spec: ProjectSpec, *, limit: int = 3) -> list[ClarificationQuestion]:
    candidates = sorted(
        (rule for rule in QUESTION_RULES if rule.missing(spec)),
        key=lambda rule: (-rule.priority, rule.id),
    )
    return [
        ClarificationQuestion(
            id=rule.id,
            field_path=rule.field_path,
            category="required",
            prompt=rule.prompt,
            why=rule.why,
            blocking=True,
            options=[
                ClarificationOption(id=item[0], label=item[1], value=item[2])
                for item in rule.options
            ],
        )
        for rule in candidates[:limit]
    ]


class ClarificationValueError(ValueError):
    pass


class _ValueModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AreaRangeValue(_ValueModel):
    min_m2: float = Field(gt=0, le=10_000)
    max_m2: float = Field(gt=0, le=10_000)


class FloorHeightValue(_ValueModel):
    value: float = Field(gt=0)
    unit: str


class BathroomsValue(_ValueModel):
    count: int = Field(ge=0, le=20)
    locations: list[str] = Field(default_factory=list, max_length=20)


def apply_clarification_answers(
    current: DraftResponse,
    answers: list[ClarificationAnswer],
) -> DraftResponse:
    open_questions = {question.id: question for question in current.questions}
    requested = {answer.question_id for answer in answers}
    unavailable = sorted(requested - open_questions.keys())
    if unavailable:
        raise ClarificationValueError(
            "Questions are not open on the current version: " + ", ".join(unavailable)
        )

    spec = current.spec.model_copy(deep=True)
    provenance: list[Provenance] = []
    try:
        for answer in answers:
            field_path = _apply_answer(spec, answer)
            provenance.append(
                Provenance(
                    field_path=field_path,
                    origin=Origin.USER_SELECTED,
                    evidence=json.dumps(answer.value, ensure_ascii=False),
                    confidence=1.0,
                    locked=True,
                )
            )
        # Revalidate the full nested model after deterministic mutations.
        spec = ProjectSpec.model_validate(spec.model_dump())
    except (ValidationError, ValueError, TypeError) as exc:
        if isinstance(exc, ClarificationValueError):
            raise
        raise ClarificationValueError(str(exc)) from exc

    spec.spec_version = current.spec.spec_version + 1
    spec.parent_version = current.spec.spec_version
    spec.created_at = datetime.now(UTC)
    spec.change_reason = "clarification_answers:" + ",".join(
        answer.question_id for answer in answers
    )
    spec.provenance.extend(provenance)
    questions = select_questions(spec, limit=3)
    return DraftResponse(
        spec=spec,
        questions=questions,
        validation=validate_spec(spec),
        provider_source="deterministic:clarification",
        model="none",
    )


def _apply_answer(spec: ProjectSpec, answer: ClarificationAnswer) -> str:
    context = spec.project_context
    if answer.question_id == "required.area_range":
        value = AreaRangeValue.model_validate(answer.value)
        if value.min_m2 > value.max_m2:
            raise ClarificationValueError("Area min_m2 must be <= max_m2")
        context.area_min_m2 = value.min_m2
        context.area_max_m2 = value.max_m2
        return "/project_context/area_range"

    if answer.question_id == "required.floor_height":
        value = FloorHeightValue.model_validate(answer.value)
        unit = value.unit.strip().lower()
        if unit in {"m", "meter", "metre", "米"}:
            millimetres = round(value.value * 1000)
        elif unit in {"mm", "millimeter", "millimetre", "毫米"}:
            millimetres = round(value.value)
        else:
            raise ClarificationValueError("Floor height unit must be m or mm")
        if not 1800 <= millimetres <= 10_000:
            raise ClarificationValueError(
                "Floor height must be between 1800 mm and 10000 mm"
            )
        context.floor_height_mm = millimetres
        return "/project_context/floor_height_mm"

    if answer.question_id == "required.structure_type":
        if answer.value not in {"frame", "shear_wall", "masonry", "mixed", "unknown"}:
            raise ClarificationValueError("Unsupported structure_type")
        context.structure_type = answer.value
        return "/project_context/structure_type"

    if answer.question_id == "required.bathrooms":
        value = BathroomsValue.model_validate(answer.value)
        cleaned_locations = [location.strip() for location in value.locations if location.strip()]
        if len(cleaned_locations) != value.count:
            raise ClarificationValueError(
                "Bathroom location count must equal bathroom count"
            )
        context.bathroom_count = value.count
        context.bathroom_locations = cleaned_locations
        return "/project_context/bathrooms"

    if answer.question_id == "required.kitchen_type":
        if answer.value not in {"open", "closed", "semi_open"}:
            raise ClarificationValueError("Unsupported kitchen_type")
        context.kitchen_type = answer.value
        return "/project_context/kitchen_type"

    if answer.question_id == "required.building_condition":
        if answer.value not in {"new", "existing", "renovation"}:
            raise ClarificationValueError("Unsupported building_condition")
        context.building_condition = answer.value
        return "/project_context/building_condition"

    raise ClarificationValueError(f"Unsupported question: {answer.question_id}")
