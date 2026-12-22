from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from shapely.geometry import Polygon
from shapely.validation import explain_validity

from .models import Finding, Outcome, ProjectSpec, Severity, ValidationResult
from .knowledge import knowledge_value
from .user_config import evaluate_custom_rules


RuleEvaluator = Callable[[ProjectSpec], list[Finding]]


@dataclass(frozen=True)
class Rule:
    id: str
    evaluator: RuleEvaluator


def _required_inputs(spec: ProjectSpec) -> list[Finding]:
    context = spec.project_context
    missing: list[str] = []
    if context.area_min_m2 is None or context.area_max_m2 is None:
        missing.append("面积范围")
    if context.floor_height_mm is None:
        missing.append("层高")
    if context.structure_type is None:
        missing.append("结构形式")
    if context.bathroom_count is None or (
        context.bathroom_count > 0 and not context.bathroom_locations
    ):
        missing.append("卫生间数量与位置")
    if context.kitchen_type is None:
        missing.append("厨房形式")
    if context.building_condition is None:
        missing.append("新旧房条件")
    if not missing:
        return []
    return [
        Finding(
            rule_id="INPUT.REQUIRED",
            outcome=Outcome.ASK,
            severity=Severity.MUST,
            message="缺少必问项：" + "、".join(missing),
            expected={"required_fields": missing},
        )
    ]


def _bathroom_locations(spec: ProjectSpec) -> list[Finding]:
    context = spec.project_context
    if context.bathroom_count is None:
        return []
    if context.bathroom_locations and len(context.bathroom_locations) != context.bathroom_count:
        # Partial location information is a clarification gap, not a design
        # conflict: the user may have named only the master bathroom while the
        # remaining one is still to be confirmed.  Keep the project in "ask"
        # rather than flagging it as failed/conflicting.
        missing = context.bathroom_count - len(context.bathroom_locations)
        return [
            Finding(
                rule_id="INPUT.BATHROOM.COUNT_MATCH",
                outcome=Outcome.ASK,
                severity=Severity.MUST,
                message=(
                    f"已识别 {context.bathroom_count} 个卫生间，目前仅记录了 "
                    f"{len(context.bathroom_locations)} 个位置，还需确认其余 {missing} 个的位置"
                    "（例如公卫、主卫或客卫）。"
                ),
                actual={
                    "count": context.bathroom_count,
                    "locations": list(context.bathroom_locations),
                },
                expected={"locations_count": context.bathroom_count},
            )
        ]
    return []


def _room_geometry(spec: ProjectSpec) -> list[Finding]:
    findings: list[Finding] = []
    for room in spec.rooms:
        if not room.boundary:
            continue
        if len(room.boundary) < 3:
            findings.append(
                Finding(
                    rule_id="GEO.ROOM.MIN_VERTICES",
                    outcome=Outcome.FAIL,
                    severity=Severity.MUST,
                    message=f"{room.name} 的边界少于 3 个点。",
                    object_ids=[room.id],
                )
            )
            continue
        polygon = Polygon([(point.x_mm, point.y_mm) for point in room.boundary])
        if not polygon.is_valid or polygon.area <= 0:
            findings.append(
                Finding(
                    rule_id="GEO.ROOM.VALID_POLYGON",
                    outcome=Outcome.FAIL,
                    severity=Severity.MUST,
                    message=f"{room.name} 的房间边界无效：{explain_validity(polygon)}",
                    object_ids=[room.id],
                )
            )
    return findings


def _room_proportions(spec: ProjectSpec) -> list[Finding]:
    minimum_width = {
        "living_room": 2_400,
        "bedroom": 1_800,
        "kitchen": 1_200,
        "bathroom": 900,
        "dining_room": 1_800,
        "balcony": 900,
        "courtyard": 600,
        "corridor": 700,
    }
    findings: list[Finding] = []
    for room in spec.rooms:
        if len(room.boundary) < 3:
            continue
        xs = [point.x_mm for point in room.boundary]
        ys = [point.y_mm for point in room.boundary]
        width = max(xs) - min(xs)
        depth = max(ys) - min(ys)
        if width <= 0 or depth <= 0:
            continue
        minimum = minimum_width.get(room.type)
        if minimum is not None and min(width, depth) < minimum:
            findings.append(
                Finding(
                    rule_id="GEO.ROOM.MIN_DIMENSION",
                    outcome=Outcome.FAIL,
                    severity=Severity.MUST,
                    message=(
                        f"{room.name} 的最短边 {min(width, depth)}mm 小于该房间类型的"
                        f"可执行下限 {minimum}mm。请扩大房间、合并相邻空间，或改成储藏/设备间。"
                    ),
                    object_ids=[room.id],
                    actual={"width_mm": width, "depth_mm": depth},
                    expected={"minimum_mm": minimum},
                )
            )
        ratio = max(width, depth) / min(width, depth)
        if ratio > 6:
            findings.append(
                Finding(
                    rule_id="GEO.ROOM.ASPECT_RATIO",
                    outcome=Outcome.FAIL,
                    severity=Severity.MUST,
                    message=(
                        f"{room.name} 的宽深比 {ratio:.1f}:1 过于狭长，不能直接作为"
                        "可执行房间。请调整比例，或拆分为走道/储藏等功能空间。"
                    ),
                    object_ids=[room.id],
                    actual={"width_mm": width, "depth_mm": depth, "ratio": round(ratio, 1)},
                    expected={"max_ratio": 6},
                )
            )
    return findings


def _door_host(spec: ProjectSpec) -> list[Finding]:
    return [
        Finding(
            rule_id="GEO.DOOR.WITHIN_HOST",
            outcome=Outcome.FAIL,
            severity=Severity.MUST,
            message=f"门 {door.id} 宽度超过宿主墙段长度。",
            object_ids=[door.id],
            actual={"width_mm": door.width_mm},
            expected={"max_mm": door.host_wall_length_mm},
        )
        for door in spec.doors
        if door.width_mm > door.host_wall_length_mm
    ]


def _clear_height_candidate(spec: ProjectSpec) -> list[Finding]:
    if spec.project_context.floor_height_mm is None:
        return []
    findings: list[Finding] = []
    for room in spec.rooms:
        required = (
            int(knowledge_value("CN.RES.CLEAR_HEIGHT.LIVING", "minimum_mm", 2400))
            if room.type in {"bedroom", "living_room"}
            else int(knowledge_value("CN.RES.CLEAR_HEIGHT.WET", "minimum_mm", 2200))
            if room.type in {"kitchen", "bathroom"}
            else None
        )
        if required is None:
            continue
        clear = (
            spec.project_context.floor_height_mm
            - room.ceiling_drop_mm
            - room.floor_finish_mm
        )
        if clear < required:
            findings.append(
                Finding(
                    rule_id="CANDIDATE.CN.RES.CLEAR_HEIGHT",
                    outcome=Outcome.PASS,
                    severity=Severity.WARNING,
                    message=(
                        f"{room.name} 估算净高 {clear} mm，低于尚待项目规范核验的"
                        f"候选阈值 {required} mm。"
                    ),
                    object_ids=[room.id],
                    actual={"clear_height_mm": clear},
                    expected={"candidate_min_mm": required},
                )
            )
    return findings


def _door_dimension_candidates(spec: ProjectSpec) -> list[Finding]:
    minimum_height = int(knowledge_value("CN.RES.DOOR.OPENING.MIN", "minimum_height_mm", 2000))
    minimum_width = int(knowledge_value("CN.RES.DOOR.OPENING.MIN", "bathroom_width_mm", 700))
    findings: list[Finding] = []
    if spec.defaults.door_height_mm < minimum_height:
        findings.append(Finding(
            rule_id="CANDIDATE.CN.RES.DOOR.DEFAULT_HEIGHT",
            outcome=Outcome.PASS,
            severity=Severity.WARNING,
            message=f"默认门洞高度 {spec.defaults.door_height_mm} mm 低于候选阈值 {minimum_height} mm。",
            actual={"height_mm": spec.defaults.door_height_mm},
            expected={"candidate_min_mm": minimum_height},
        ))
    for door in spec.doors:
        if door.width_mm >= minimum_width and door.height_mm >= minimum_height:
            continue
        findings.append(Finding(
            rule_id="CANDIDATE.CN.RES.DOOR.DRAFT_MIN",
            outcome=Outcome.PASS,
            severity=Severity.WARNING,
            message=f"门 {door.id} 的门洞尺寸低于住宅门洞候选最小值，须按房间用途复核。",
            object_ids=[door.id],
            actual={"width_mm": door.width_mm, "height_mm": door.height_mm},
            expected={"candidate_width_min_mm": minimum_width, "candidate_height_min_mm": minimum_height},
        ))
    return findings


def _entry_door_candidate(spec: ProjectSpec) -> list[Finding]:
    intents = [
        intent for intent in spec.object_intents
        if intent.category in {"entry_door", "入户大门"}
        or "入户门" in (intent.source_text or "")
        or "大门" in (intent.source_text or "")
    ]
    dimensioned = next((intent for intent in reversed(intents) if "width_mm" in intent.parameters), None)
    if not dimensioned:
        return []
    candidate_width = int(knowledge_value("CN.RES.DOOR.OPENING.MIN", "entry_width_mm", 900))
    candidate_height = int(knowledge_value("CN.RES.DOOR.OPENING.MIN", "minimum_height_mm", 2000))
    width = _coerce_int(dimensioned.parameters.get("width_mm", 0), 0)
    height = _coerce_int(
        dimensioned.parameters.get("height_mm", spec.defaults.door_height_mm),
        spec.defaults.door_height_mm,
    )
    if width <= 0 or height <= 0:
        return [Finding(
            rule_id="CANDIDATE.CN.RES.ENTRY_DOOR.INVALID_DIMENSION",
            outcome=Outcome.PASS,
            severity=Severity.WARNING,
            message="入户门洞尺寸参数无法解析为有效数值，须人工核对门洞宽高。",
            actual={"width_mm": width, "height_mm": height},
            expected={"candidate_width_min_mm": candidate_width, "candidate_height_min_mm": candidate_height},
        )]
    if width >= candidate_width and height >= candidate_height:
        return []
    return [Finding(
        rule_id="CANDIDATE.CN.RES.ENTRY_DOOR.MIN",
        outcome=Outcome.PASS,
        severity=Severity.WARNING,
        message="入户门洞尺寸低于知识库候选阈值，须核对现行规范和产品净开尺寸。",
        actual={"width_mm": width, "height_mm": height},
        expected={"candidate_width_min_mm": candidate_width, "candidate_height_min_mm": candidate_height},
    )]


def _coerce_int(value: object, default: int) -> int:
    """Model-controlled parameters may hold strings or None; never crash rules."""
    if isinstance(value, bool) or value is None:
        return default
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def _window_sill_candidate(spec: ProjectSpec) -> list[Finding]:
    candidate = int(knowledge_value("CN.RES.WINDOW.SILL.GUARD", "candidate_sill_height_mm", 900))
    if spec.defaults.window_sill_height_mm >= candidate:
        return []
    return [Finding(
        rule_id="CANDIDATE.CN.RES.WINDOW.SILL_GUARD",
        outcome=Outcome.PASS,
        severity=Severity.WARNING,
        message="默认窗台高度低于候选阈值，外窗必须进一步校核可踏面与防护。",
        actual={"window_sill_height_mm": spec.defaults.window_sill_height_mm},
        expected={"candidate_guard_threshold_mm": candidate},
    )]


def _renovation_source_gate(spec: ProjectSpec) -> list[Finding]:
    if spec.project_context.building_condition != "renovation" or spec.cad_imports:
        return []
    return [Finding(
        rule_id="PROCESS.RENOVATION.SOURCE_DRAWING",
        outcome=Outcome.PASS,
        severity=Severity.WARNING,
        message="既有住宅尚未绑定经确认的 CAD 现状依据，施工图深化前必须完成测绘与源图确认。",
    )]


def _floor_layer_gate(spec: ProjectSpec) -> list[Finding]:
    asks_for_floor = "地板" in spec.source_text or "楼板" in spec.source_text
    has_finish = any("地板" in preference and "完成面" in preference for preference in spec.explicit_preferences)
    has_slab = any("结构楼板" in preference for preference in spec.explicit_preferences)
    if not asks_for_floor or (has_finish and has_slab):
        return []
    return [Finding(
        rule_id="PROCESS.FLOOR.FINISH_SLAB_SEPARATION",
        outcome=Outcome.PASS,
        severity=Severity.WARNING,
        message="地面要求尚未同时明确饰面层与结构楼板层，深化前应分层记录材料、厚度和标高。",
    )]


def _open_kitchen_gas_alarm(spec: ProjectSpec) -> list[Finding]:
    """Open kitchen connected to the living space: gas alarm + shutoff is a mandatory plan-review item."""
    if spec.project_context.kitchen_type != "open":
        return []
    return [Finding(
        rule_id="MEP.GAS.OPEN_KITCHEN.ALARM",
        outcome=Outcome.PASS,
        severity=Severity.WARNING,
        message=(
            "开放式厨房使用燃气：须设置家用燃气泄漏报警器（距顶板≤0.3m）并联动切断阀与机械排风；"
            "报警器电源不得经插座分断开关。具体以当地审图口径为准。"
        ),
        actual={"kitchen_type": spec.project_context.kitchen_type},
        expected={"alarm_required": True, "detector_height_mm": knowledge_value(
            "CN.GAS.OPEN_KITCHEN.ALARM", "detector_height_mm", 300)},
    )]


def _fridge_dedicated_circuit(spec: ProjectSpec) -> list[Finding]:
    """When the client mentions a refrigerator, suggest a dedicated circuit (the most commonly omitted residential electrical item)."""
    has_fridge = any(intent.category == "refrigerator" for intent in spec.object_intents)
    if not has_fridge:
        return []
    return [Finding(
        rule_id="MEP.FRIDGE.DEDICATED_CIRCUIT",
        outcome=Outcome.PASS,
        severity=Severity.WARNING,
        message=(
            "冰箱建议从配电箱单独敷设 16A 支路（2.5mm²），不与其他插座共回路；"
            "外出断电、跳闸检修均不影响冷藏。"
        ),
        actual={"refrigerator_intent": True},
        expected={"breaker_a": knowledge_value("CN.ELECTRIC.FRIDGE.CIRCUIT", "breaker_a", 16)},
    )]


RULES = (
    Rule("INPUT.REQUIRED", _required_inputs),
    Rule("INPUT.BATHROOM.COUNT_MATCH", _bathroom_locations),
    Rule("GEO.ROOM", _room_geometry),
    Rule("GEO.ROOM.PROPORTIONS", _room_proportions),
    Rule("GEO.DOOR.WITHIN_HOST", _door_host),
    Rule("CANDIDATE.CN.RES.CLEAR_HEIGHT", _clear_height_candidate),
    Rule("CANDIDATE.CN.RES.DOOR.DIMENSIONS", _door_dimension_candidates),
    Rule("CANDIDATE.CN.RES.ENTRY_DOOR", _entry_door_candidate),
    Rule("CANDIDATE.CN.RES.WINDOW.SILL", _window_sill_candidate),
    Rule("PROCESS.RENOVATION.SOURCE_DRAWING", _renovation_source_gate),
    Rule("PROCESS.FLOOR.LAYERS", _floor_layer_gate),
    Rule("MEP.GAS.OPEN_KITCHEN.ALARM", _open_kitchen_gas_alarm),
    Rule("MEP.FRIDGE.DEDICATED_CIRCUIT", _fridge_dedicated_circuit),
)


def validate_spec(spec: ProjectSpec) -> ValidationResult:
    findings = [finding for rule in RULES for finding in rule.evaluator(spec)]
    custom = evaluate_custom_rules(spec)
    findings.extend(custom)
    if any(finding.outcome == Outcome.FAIL for finding in findings):
        outcome = Outcome.FAIL
    elif any(finding.outcome == Outcome.ASK for finding in findings):
        outcome = Outcome.ASK
    else:
        outcome = Outcome.PASS
    return ValidationResult(
        outcome=outcome,
        findings=findings,
        checked_rule_count=len(RULES) + len(custom),
    )
