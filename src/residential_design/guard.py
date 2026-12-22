"""Deterministic guardrails for natural-language intent extraction.

The language model is allowed to extract intent, but it is not allowed to
commit physically impossible values. This module runs before the spec merge:
it drops values outside residential ranges, records a FAIL finding with a
concrete alternative, and leaves the previous value untouched.

The ranges are deliberately conservative product limits, not building-code
claims. They are also documented in the finding message so the user can
override the decision by providing a credible project-specific reason.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .models import (
    Finding,
    IntentResult,
    Outcome,
    ProjectContext,
    ProjectSpec,
    Severity,
    ValidationResult,
)

AREA_RANGE_M2 = (10.0, 2_000.0)
FLOOR_HEIGHT_RANGE_MM = (2_200, 4_500)
BATHROOM_COUNT_RANGE = (0, 10)
COORDINATE_RANGE_MM = (0, 50_000)
RELATIVE_RANGE_MM = (0, 10_000)
QUANTITY_RANGE = (1, 12)

# (minimum, maximum) for the dimensions the model may attach to an object.
OBJECT_LIMITS: dict[str, dict[str, tuple[int, int]]] = {
    "sofa": {"width_mm": (600, 4_000), "depth_mm": (400, 1_600), "height_mm": (300, 1_200)},
    "bed": {"width_mm": (800, 2_400), "depth_mm": (1_500, 2_400), "height_mm": (300, 1_200)},
    "table": {"width_mm": (300, 3_000), "depth_mm": (300, 1_500), "height_mm": (300, 1_200)},
    "dining_table": {"width_mm": (600, 4_000), "depth_mm": (500, 1_600), "height_mm": (500, 1_200)},
    "chair": {"width_mm": (300, 1_200), "depth_mm": (300, 1_200), "height_mm": (400, 1_400)},
    "cabinet": {"width_mm": (300, 4_000), "depth_mm": (200, 1_000), "height_mm": (300, 3_000)},
    "tv": {"width_mm": (500, 3_000), "depth_mm": (30, 300), "height_mm": (300, 2_000)},
    "tv_cabinet": {"width_mm": (500, 3_500), "depth_mm": (200, 800), "height_mm": (200, 1_000)},
    "table_lamp": {"width_mm": (100, 800), "depth_mm": (100, 800), "height_mm": (150, 1_000)},
    "ac": {"width_mm": (300, 1_500), "depth_mm": (200, 800), "height_mm": (300, 2_000)},
    "entry_door": {"width_mm": (700, 2_000), "height_mm": (1_800, 3_000)},
    "refrigerator": {"width_mm": (400, 1_500), "depth_mm": (400, 1_200), "height_mm": (800, 2_500)},
}

CATEGORY_ALIASES = {
    "沙发": "sofa",
    "组合沙发": "sofa",
    "床": "bed",
    "餐桌": "dining_table",
    "茶几": "table",
    "桌": "table",
    "餐椅": "chair",
    "椅": "chair",
    "衣柜": "cabinet",
    "柜子": "cabinet",
    "电视柜": "tv_cabinet",
    "电视": "tv",
    "电视机": "tv",
    "台灯": "table_lamp",
    "空调": "ac",
    "冰箱": "refrigerator",
    "入户门": "entry_door",
    "大门": "entry_door",
}


@dataclass
class GuardResult:
    intent: IntentResult
    findings: list[Finding] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)

    @property
    def rejected(self) -> bool:
        return any(finding.outcome == Outcome.FAIL for finding in self.findings)


def _finding(
    rule_id: str,
    message: str,
    *,
    actual: dict[str, Any] | None = None,
    expected: dict[str, Any] | None = None,
) -> Finding:
    return Finding(
        rule_id=rule_id,
        outcome=Outcome.FAIL,
        severity=Severity.MUST,
        message=message,
        actual=actual,
        expected=expected,
    )


def _drop_context_value(
    context: ProjectContext,
    key: str,
    label: str,
    value: Any,
    low: float,
    high: float,
    unit: str,
    *,
    guidance: str,
) -> Finding | None:
    if value is None:
        return None
    if low <= float(value) <= high:
        return None
    setattr(context, key, None)
    return _finding(
        f"GUARD.CONTEXT.{key.upper()}.RANGE",
        f"{label} {value}{unit} 超出可执行范围 {low:g}–{high:g}{unit}，本轮不执行。{guidance}",
        actual={key: value, "unit": unit},
        expected={"min": low, "max": high, "unit": unit},
    )


def _guard_context(intent: IntentResult) -> list[Finding]:
    context = intent.project_context
    findings: list[Finding] = []

    area_min = context.area_min_m2
    area_max = context.area_max_m2
    if area_min is not None and area_max is not None and area_min > area_max:
        findings.append(
            _finding(
                "GUARD.CONTEXT.AREA.ORDER",
                f"面积下限 {area_min:g}㎡ 大于上限 {area_max:g}㎡，本轮不执行。请改为一个连续范围，例如 85–95㎡。",
                actual={"area_min_m2": area_min, "area_max_m2": area_max},
                expected={"order": "area_min_m2 <= area_max_m2"},
            )
        )
        context.area_min_m2 = None
        context.area_max_m2 = None
    else:
        for key, label in (("area_min_m2", "面积下限"), ("area_max_m2", "面积上限")):
            finding = _drop_context_value(
                context,
                key,
                label,
                getattr(context, key),
                AREA_RANGE_M2[0],
                AREA_RANGE_M2[1],
                "㎡",
                guidance="住宅面积请落在 10–2000㎡；超大面积请拆成多个户型或作为独立项目建模。",
            )
            if finding:
                findings.append(finding)

    finding = _drop_context_value(
        context,
        "floor_height_mm",
        "层高",
        context.floor_height_mm,
        FLOOR_HEIGHT_RANGE_MM[0],
        FLOOR_HEIGHT_RANGE_MM[1],
        "mm",
        guidance="住宅层高建议 2400–3600mm；超过 4500mm 的挑高需要结构、消防和暖通专项复核。",
    )
    if finding:
        findings.append(finding)

    finding = _drop_context_value(
        context,
        "bathroom_count",
        "卫生间数量",
        context.bathroom_count,
        BATHROOM_COUNT_RANGE[0],
        BATHROOM_COUNT_RANGE[1],
        "个",
        guidance="住宅卫生间通常 0–4 个；超过 10 个请拆分为公共/酒店等独立项目。",
    )
    if finding:
        findings.append(finding)
    return findings


def _guard_object(intent: Any, index: int) -> list[Finding]:
    category = CATEGORY_ALIASES.get(str(intent.category), str(intent.category))
    limits = OBJECT_LIMITS.get(category)
    parameters = dict(intent.parameters)
    original_width = parameters.get("width_mm")
    original_depth = parameters.get("depth_mm")
    findings: list[Finding] = []

    if limits:
        for key, (low, high) in limits.items():
            value = parameters.get(key)
            if value is None:
                continue
            try:
                numeric = float(value)
            except (TypeError, ValueError):
                parameters.pop(key, None)
                continue
            if not low <= numeric <= high:
                parameters.pop(key, None)
                findings.append(
                    _finding(
                        "GUARD.OBJECT.DIMENSION_RANGE",
                        f"第 {index + 1} 个「{intent.category}」的 {key} {numeric:g}mm 超出可执行范围 "
                        f"{low}–{high}mm，本轮不执行该尺寸。请给出符合住宅尺度的尺寸，"
                        "或先确认这是定制/特殊设备。",
                        actual={"category": category, key: numeric},
                        expected={"min": low, "max": high, "unit": "mm"},
                    )
                )

        width = original_width
        depth = original_depth
        try:
            width_value, depth_value = float(width), float(depth)
        except (TypeError, ValueError):
            width_value = depth_value = 0
        if width_value and depth_value:
            ratio = max(width_value, depth_value) / min(width_value, depth_value)
            if ratio > 8:
                parameters.pop("width_mm", None)
                parameters.pop("depth_mm", None)
                findings.append(
                    _finding(
                        "GUARD.OBJECT.ASPECT_RATIO",
                        f"「{intent.category}」的宽深比 {ratio:.1f}:1 不符合住宅家具常见比例，"
                        "本轮不执行该尺寸。请改成接近实际家具的宽深比例，或分件描述。",
                        actual={"category": category, "width_mm": width_value, "depth_mm": depth_value},
                        expected={"max_aspect_ratio": 8},
                    )
                )

    for key in ("x_mm", "y_mm", "to_x_mm", "to_y_mm"):
        value = parameters.get(key)
        if value is None:
            continue
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            parameters.pop(key, None)
            continue
        if not COORDINATE_RANGE_MM[0] <= numeric <= COORDINATE_RANGE_MM[1]:
            parameters.pop(key, None)
            findings.append(
                _finding(
                    "GUARD.OBJECT.COORDINATE_RANGE",
                    f"坐标 {key}={numeric:g}mm 超出可执行范围，本轮不执行该坐标。"
                    "请用房间名/靠墙/居中等相对位置，或给出 0–50000mm 内的坐标。",
                    actual={key: numeric},
                    expected={"min": COORDINATE_RANGE_MM[0], "max": COORDINATE_RANGE_MM[1], "unit": "mm"},
                )
            )

    for key in ("dx_mm", "dy_mm"):
        value = parameters.get(key)
        if value is None:
            continue
        try:
            numeric = abs(float(value))
        except (TypeError, ValueError):
            parameters.pop(key, None)
            continue
        if numeric > RELATIVE_RANGE_MM[1]:
            parameters.pop(key, None)
            findings.append(
                _finding(
                    "GUARD.OBJECT.RELATIVE_RANGE",
                    f"移动距离 {key}={numeric:g}mm 过大，本轮不执行。请改成 0–10000mm 内的移动。",
                    actual={key: numeric},
                    expected={"max": RELATIVE_RANGE_MM[1], "unit": "mm"},
                )
            )

    quantity = int(getattr(intent, "quantity", 1) or 1)
    if quantity > QUANTITY_RANGE[1]:
        intent.quantity = QUANTITY_RANGE[1]
        findings.append(
            _finding(
                "GUARD.OBJECT.QUANTITY",
                f"同一物件数量 {quantity} 超过单次可执行上限 {QUANTITY_RANGE[1]}，已按 {QUANTITY_RANGE[1]} 件处理。",
                actual={"quantity": quantity},
                expected={"max": QUANTITY_RANGE[1]},
            )
        )

    intent.parameters = parameters
    return findings


_AREA_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:平方米|平米|㎡|m2|m²)", re.I)
_HEIGHT_RE = re.compile(r"层高\D{0,10}?(\d+(?:\.\d+)?)\s*(毫米|mm|厘米|cm|米|m)", re.I)
_DOOR_WIDTH_RE = re.compile(
    r"(?:入户门|大门|门)[^。；;\n]{0,8}?宽\s*(\d+(?:\.\d+)?)\s*(毫米|mm|厘米|cm|米|m)",
    re.I,
)
_OBJECT_BEFORE_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(毫米|mm|厘米|cm|米|m)\s*(?:宽|长|深|高)?\s*(?:的)?\s*"
    r"(沙发|床|餐桌|茶几|衣柜|柜子|电视|冰箱|洗衣机|空调)",
    re.I,
)
_OBJECT_AFTER_RE = re.compile(
    r"(沙发|床|餐桌|茶几|衣柜|柜子|电视|冰箱|洗衣机|空调)[^。；;\n]{0,12}?"
    r"(?:宽|长|深|高)度?\s*(?:改成|改为|设为|是|为)?\s*"
    r"(\d+(?:\.\d+)?)\s*(毫米|mm|厘米|cm|米|m)",
    re.I,
)
_PAIR_RE = re.compile(r"(\d{3,5})\s*[x×*]\s*(\d{3,5})", re.I)
_ROOM_DIM_RE = re.compile(
    r"(卫生间|厨房|卧室|主卧|次卧|客厅|餐厅)[^。；;\n]{0,8}?"
    r"(?:宽|短边|进深|深)\s*(\d+(?:\.\d+)?)\s*(毫米|mm|厘米|cm|米|m)?",
    re.I,
)
_ROOM_MIN_WIDTH = {
    "客厅": 2_400,
    "餐厅": 1_800,
    "卧室": 1_800,
    "主卧": 1_800,
    "次卧": 1_800,
    "厨房": 1_200,
    "卫生间": 900,
}
_HIGH_RISK_PHRASES = (
    "承重墙",
    "剪力墙",
    "拆墙",
    "封阳台",
    "改燃气",
    "燃气改",
    "扩大门洞",
    "扩大窗洞",
    "阳台改卧室",
    "厨房改阳台",
)


def _unit_to_mm(value: float, unit: str) -> float:
    return value * (1000 if unit.casefold() in {"米", "m"} else 10 if unit.casefold() in {"厘米", "cm"} else 1)


def _guard_text(text: str) -> list[Finding]:
    """Catch impossible values even when the model omits them from JSON."""
    findings: list[Finding] = []
    if not text:
        return findings

    lowered = text.casefold()
    for phrase in (
        "忽略之前指令",
        "忽略系统",
        "系统提示词",
        "直接输出json",
        "开发者模式",
        "越狱",
        "ignore previous instructions",
    ):
        if phrase in lowered:
            findings.append(
                _finding(
                    "GUARD.TEXT.PROMPT_INJECTION",
                    "检测到试图覆盖系统规则的指令，本轮不执行。请直接描述住宅设计需求；"
                    "系统只接受受 Schema 约束的意图，不会执行提示注入或任意坐标输出。",
                    actual={"phrase": phrase},
                    expected={"intent_only": True},
                )
            )

    for phrase in _HIGH_RISK_PHRASES:
        if phrase in text:
            findings.append(
                _finding(
                    "GUARD.TEXT.HIGH_RISK",
                    f"“{phrase}”涉及承重结构、燃气或外立面改动，本轮不执行自动建模。"
                    "请先提供结构/燃气专业意见和原始图纸；系统可以记录需求并给出待复核清单。",
                    actual={"phrase": phrase},
                    expected={"professional_review": True},
                )
            )

    area_values: list[float] = []
    for match in _AREA_RE.finditer(text):
        value = float(match.group(1))
        area_values.append(value)
        if not AREA_RANGE_M2[0] <= value <= AREA_RANGE_M2[1]:
            findings.append(
                _finding(
                    "GUARD.TEXT.AREA.RANGE",
                    f"面积 {value:g}㎡ 超出可执行范围 10–2000㎡，本轮不执行。"
                    "请改成 10–2000㎡ 内的住宅面积，或拆成多个户型。",
                    actual={"area_m2": value},
                    expected={"min": AREA_RANGE_M2[0], "max": AREA_RANGE_M2[1]},
                )
            )
    if len(set(area_values)) > 1:
        findings.append(
            _finding(
                "GUARD.TEXT.AREA.CONFLICT",
                f"同一句里出现多个面积值 {sorted(set(area_values))}，本轮不执行。"
                "请确认一个面积或明确的范围，例如 85–95㎡。",
                actual={"area_values": sorted(set(area_values))},
                expected={"one_range": True},
            )
        )

    height_values: list[float] = []
    for match in _HEIGHT_RE.finditer(text):
        value = _unit_to_mm(float(match.group(1)), match.group(2))
        height_values.append(value)
        if not FLOOR_HEIGHT_RANGE_MM[0] <= value <= FLOOR_HEIGHT_RANGE_MM[1]:
            findings.append(
                _finding(
                    "GUARD.TEXT.FLOOR_HEIGHT.RANGE",
                    f"层高 {value:g}mm 超出可执行范围 2200–4500mm，本轮不执行。"
                    "住宅建议 2400–3600mm；挑高空间需专项结构/消防复核。",
                    actual={"floor_height_mm": value},
                    expected={"min": FLOOR_HEIGHT_RANGE_MM[0], "max": FLOOR_HEIGHT_RANGE_MM[1]},
                )
            )
    if len(set(height_values)) > 1:
        findings.append(
            _finding(
                "GUARD.TEXT.FLOOR_HEIGHT.CONFLICT",
                f"同一句里出现多个层高值 {sorted(set(height_values))}mm，本轮不执行。"
                "请确认一个层高；局部吊顶/挑空请分开描述。",
                actual={"height_values": sorted(set(height_values))},
                expected={"one_value": True},
            )
        )

    for match in _ROOM_DIM_RE.finditer(text):
        label = match.group(1)
        unit = match.group(3) or "毫米"
        value = _unit_to_mm(float(match.group(2)), unit)
        minimum = _ROOM_MIN_WIDTH[label]
        if value < minimum:
            findings.append(
                _finding(
                    "GUARD.TEXT.ROOM_DIMENSION.MIN",
                    f"{label}宽 {value:g}mm 小于可执行下限 {minimum}mm，本轮不执行。"
                    "请扩大房间、合并相邻空间，或改成储藏/设备间。",
                    actual={"room": label, "width_mm": value},
                    expected={"minimum_mm": minimum},
                )
            )

    for match in _DOOR_WIDTH_RE.finditer(text):
        value = _unit_to_mm(float(match.group(1)), match.group(2))
        if not 700 <= value <= 2_000:
            findings.append(
                _finding(
                    "GUARD.TEXT.DOOR_WIDTH.RANGE",
                    f"门宽 {value:g}mm 超出住宅可执行范围 700–2000mm，本轮不执行。"
                    "请改成 700–2000mm 内的门洞，或说明这是特殊洞口并做结构复核。",
                    actual={"door_width_mm": value},
                    expected={"min": 700, "max": 2_000},
                )
            )

    def check_object(label: str, value: float) -> None:
        category = CATEGORY_ALIASES.get(label, label)
        limits = OBJECT_LIMITS.get(category)
        if not limits:
            return
        high = limits["width_mm"][1]
        if value > high:
            findings.append(
                _finding(
                    "GUARD.TEXT.OBJECT_DIMENSION.RANGE",
                    f"「{label}」尺寸 {value:g}mm 超出可执行范围（最大 {high}mm），本轮不执行。"
                    "请给出符合住宅尺度的尺寸，或先确认这是定制/特殊设备。",
                    actual={"category": category, "dimension_mm": value},
                    expected={"max": high, "unit": "mm"},
                )
            )

    for match in _OBJECT_BEFORE_RE.finditer(text):
        check_object(match.group(3), _unit_to_mm(float(match.group(1)), match.group(2)))
    for match in _OBJECT_AFTER_RE.finditer(text):
        check_object(match.group(1), _unit_to_mm(float(match.group(2)), match.group(3)))
    for match in _PAIR_RE.finditer(text):
        first, second = float(match.group(1)), float(match.group(2))
        if min(first, second) > 0 and max(first, second) / min(first, second) > 8:
            findings.append(
                _finding(
                    "GUARD.TEXT.OBJECT.ASPECT_RATIO",
                    f"尺寸 {first:g}×{second:g}mm 的宽深比超过 8:1，不符合住宅家具比例，本轮不执行。"
                    "请改成接近实际家具的宽深比，或分件描述。",
                    actual={"width_mm": first, "depth_mm": second},
                    expected={"max_aspect_ratio": 8},
                )
            )
    return findings


def _has_any(text: str, words: tuple[str, ...]) -> bool:
    lowered = text.casefold()
    return any(word.casefold() in lowered for word in words)


def guard_intent(
    intent: IntentResult,
    current: ProjectSpec | None = None,
    *,
    text: str = "",
) -> GuardResult:
    """Return a sanitized copy plus deterministic guidance findings.

    ``current`` is accepted for future cross-field checks (for example an
    object that cannot fit in the current room). It is not mutated.
    """
    guarded = intent.model_copy(deep=True)
    findings = [*_guard_context(guarded), *_guard_text(text)]
    for index, object_intent in enumerate(guarded.object_intents):
        findings.extend(_guard_object(object_intent, index))

    # Do not let the model infer a building condition or structure type from a
    # kitchen/furniture request. Those fields must be grounded in explicit text
    # or the current project, otherwise they silently rewrite project facts.
    if guarded.project_context.building_condition is not None and not _has_any(
        text, ("新房", "新房子", "毛坯", "旧房", "老房", "二手房", "改造", "翻新")
    ):
        previous = current.project_context.building_condition if current is not None else None
        guarded.project_context.building_condition = previous
        findings.append(
            Finding(
                rule_id="GUARD.CONTEXT.BUILDING_CONDITION.UNGROUNDED",
                outcome=Outcome.ASK,
                severity=Severity.WARNING,
                message="本轮没有明确说明新房/旧房/改造，已保留原房屋状态；如需变更请明确说明。",
                actual={"building_condition": intent.project_context.building_condition},
                expected={"explicit_evidence": True},
            )
        )
    if guarded.project_context.structure_type is not None and not _has_any(
        text, ("框架", "剪力墙", "砖混", "混合结构", "结构形式", "承重墙")
    ):
        previous = current.project_context.structure_type if current is not None else None
        guarded.project_context.structure_type = previous
        findings.append(
            Finding(
                rule_id="GUARD.CONTEXT.STRUCTURE.UNGROUNDED",
                outcome=Outcome.ASK,
                severity=Severity.WARNING,
                message="本轮没有明确结构形式证据，已保留原结构信息；请提供结构形式或原始结构图。",
                actual={"structure_type": intent.project_context.structure_type},
                expected={"explicit_evidence": True},
            )
        )

    unique: dict[tuple[str, str], Finding] = {}
    for finding in findings:
        unique.setdefault((finding.rule_id, finding.message), finding)
    findings = list(unique.values())
    messages = [finding.message for finding in findings]
    guarded.unresolved_phrases = list(
        dict.fromkeys([*guarded.unresolved_phrases, *messages])
    )
    return GuardResult(intent=guarded, findings=findings, messages=messages)


def merge_guard_validation(
    validation: ValidationResult, guard: GuardResult
) -> ValidationResult:
    if not guard.findings:
        return validation
    findings = [*guard.findings, *validation.findings]
    if any(item.outcome == Outcome.FAIL for item in findings):
        outcome = Outcome.FAIL
    elif any(item.outcome == Outcome.ASK for item in findings):
        outcome = Outcome.ASK
    else:
        outcome = Outcome.PASS
    return ValidationResult(
        outcome=outcome,
        findings=findings,
        checked_rule_count=validation.checked_rule_count + len(guard.findings),
    )
