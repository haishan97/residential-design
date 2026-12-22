from __future__ import annotations

import math
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from ..base import (
    Capability,
    PluginContext,
    PluginManifest,
    PluginQuestion,
    PluginRunRequest,
    PluginRunResult,
    PluginStatus,
    QuestionOption,
)

Side = Literal["north", "south", "east", "west"]


class PlanRoom(BaseModel):
    name: str
    type: str
    x_mm: int
    y_mm: int
    w_mm: int
    d_mm: int
    area_m2: float


class PlanOpening(BaseModel):
    type: Literal["entry", "window", "door"]
    side: Side
    offset_mm: int
    width_mm: int


class ZoningOption(BaseModel):
    id: str
    label: str
    description: str
    score: float
    score_basis: str = "规则化参考分，非施工图审查"
    rooms: list[PlanRoom]


class DescriptionPlan(BaseModel):
    width_mm: int
    depth_mm: int
    area_m2: float
    orientation: Side
    entry: Side
    mep: dict[str, str] = Field(default_factory=dict)
    rooms: list[PlanRoom]
    openings: list[PlanOpening]
    zoning_options: list[ZoningOption]
    assumptions: list[str]
    questions: list[PluginQuestion] = Field(default_factory=list)


_SIDE_WORDS = {
    "南": "south",
    "南侧": "south",
    "南向": "south",
    "朝南": "south",
    "北": "north",
    "北侧": "north",
    "北向": "north",
    "朝北": "north",
    "东": "east",
    "东侧": "east",
    "东向": "east",
    "朝东": "east",
    "西": "west",
    "西侧": "west",
    "西向": "west",
    "朝西": "west",
}
_ORIENTATION_RE = re.compile(r"(朝南|朝北|朝东|朝西|南向|北向|东向|西向)")
_ENTRY_RE = re.compile(r"(?:入户门|入户|入口|大门|门)[^。；;\n]{0,8}?(东侧|西侧|南侧|北侧|东|西|南|北)")
_WATER_RE = re.compile(r"(?:水管|水表|给水|水路)[^。；;\n]{0,10}?(厨房|卫生间|东侧|西侧|南侧|北侧)")
_POWER_RE = re.compile(r"(?:配电箱|电箱|强电|电表)[^。；;\n]{0,10}?(玄关|厨房|卫生间|东侧|西侧|南侧|北侧)")
_GAS_RE = re.compile(r"(燃气|煤气)[^。；;\n]{0,10}?(厨房|无|没有|不设)")
_AREA_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:平方米|平米|㎡|m2|m²)", re.IGNORECASE)
_BEDROOM_RE = re.compile(r"([一二两三四五1-5])\s*(?:室|房|居)")

_CN_NUM = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "1": 1, "2": 2, "3": 3, "4": 4, "5": 5}

_QUESTIONS: dict[str, PluginQuestion] = {
    "orientation": PluginQuestion(
        id="orientation",
        prompt="主要采光面朝向哪一侧？",
        options=[
            QuestionOption(value="south", label="南"),
            QuestionOption(value="north", label="北"),
            QuestionOption(value="east", label="东"),
            QuestionOption(value="west", label="西"),
        ],
        hint="朝向决定主要开窗面，也会影响房间分区建议。",
    ),
    "entry": PluginQuestion(
        id="entry",
        prompt="入户门在哪一侧？",
        options=[
            QuestionOption(value="north", label="北侧"),
            QuestionOption(value="south", label="南侧"),
            QuestionOption(value="east", label="东侧"),
            QuestionOption(value="west", label="西侧"),
        ],
    ),
    "water": PluginQuestion(
        id="water",
        prompt="给水/水表大致在什么位置？",
        options=[
            QuestionOption(value="厨房", label="厨房"),
            QuestionOption(value="卫生间", label="卫生间"),
            QuestionOption(value="east", label="东侧"),
            QuestionOption(value="west", label="西侧"),
            QuestionOption(value="south", label="南侧"),
            QuestionOption(value="north", label="北侧"),
        ],
        hint="用于把厨房、卫生间和阳台的水路尽量集中，减少穿墙。",
    ),
    "power": PluginQuestion(
        id="power",
        prompt="配电箱/强电进线在哪一侧？",
        options=[
            QuestionOption(value="玄关", label="玄关"),
            QuestionOption(value="厨房", label="厨房"),
            QuestionOption(value="east", label="东侧"),
            QuestionOption(value="west", label="西侧"),
        ],
    ),
    "gas": PluginQuestion(
        id="gas",
        prompt="燃气点位在哪里？",
        options=[
            QuestionOption(value="厨房", label="厨房"),
            QuestionOption(value="无", label="无燃气"),
            QuestionOption(value="待定", label="待定"),
        ],
    ),
}


def _parse_text(text: str) -> dict[str, Any]:
    parsed: dict[str, Any] = {}
    area = _AREA_RE.search(text)
    if area:
        parsed["area_m2"] = float(area.group(1))
    orientation = _ORIENTATION_RE.search(text)
    if orientation:
        parsed["orientation"] = _SIDE_WORDS.get(orientation.group(1))
    entry = _ENTRY_RE.search(text)
    if entry:
        parsed["entry"] = _SIDE_WORDS.get(entry.group(1))
    water = _WATER_RE.search(text)
    if water:
        parsed["water"] = _normalize_mep(water.group(1))
    power = _POWER_RE.search(text)
    if power:
        parsed["power"] = _normalize_mep(power.group(1))
    gas = _GAS_RE.search(text)
    if gas:
        location = gas.group(2)
        parsed["gas"] = "无" if location in {"无", "没有", "不设"} else location
    bedrooms = _BEDROOM_RE.search(text)
    if bedrooms:
        parsed["bedrooms"] = _CN_NUM.get(bedrooms.group(1), 2)
    return parsed


def _merge_answers(payload: dict[str, Any]) -> dict[str, Any]:
    merged = dict(payload)
    answers = payload.get("answers")
    if isinstance(answers, dict):
        for key in ("orientation", "entry", "water", "power", "gas"):
            value = answers.get(key)
            if value not in (None, ""):
                merged[key] = value
    return merged


def _normalize_side(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if cleaned in {"north", "south", "east", "west"}:
        return cleaned
    return _SIDE_WORDS.get(cleaned)


def _normalize_mep(value: Any) -> str:
    text = str(value or "").strip()
    return _SIDE_WORDS.get(text, text)


def _dimensions(area_m2: float) -> tuple[int, int]:
    area = max(30.0, min(400.0, area_m2))
    ratio = 1.32 if area >= 80 else 1.18
    width = round(math.sqrt(area * 1_000_000 * ratio) / 100) * 100
    depth = round((area * 1_000_000 / width) / 100) * 100
    width = max(5000, min(20000, width))
    depth = max(4500, min(16000, depth))
    return width, depth


_LAYOUTS: dict[str, tuple[str, str, float, list[tuple[str, str, float, float, float, float]]]] = {
    "public": (
        "公区优先",
        "客厅与餐厅占据主要采光面，卧室集中在一侧，适合日常会客和家庭活动。",
        88.2,
        [
            ("客厅", "living", 0.0, 0.0, 0.58, 0.52),
            ("餐厅", "dining", 0.0, 0.52, 0.58, 0.20),
            ("厨房", "kitchen", 0.58, 0.0, 0.42, 0.28),
            ("天井", "courtyard", 0.58, 0.28, 0.06, 0.24),
            ("公卫", "bath", 0.64, 0.28, 0.14, 0.24),
            ("主卫", "bath", 0.78, 0.28, 0.22, 0.24),
            ("主卧", "master", 0.58, 0.52, 0.42, 0.48),
            ("次卧", "second", 0.0, 0.72, 0.29, 0.28),
            ("阳台", "balcony", 0.29, 0.72, 0.29, 0.28),
        ],
    ),
    "bedroom": (
        "卧室优先",
        "主卧与次卧面积更大，公区压缩为紧凑的客厅+餐厅，适合长期居住。",
        86.4,
        [
            ("客厅", "living", 0.0, 0.0, 0.52, 0.55),
            ("餐厅", "dining", 0.0, 0.55, 0.52, 0.20),
            ("厨房", "kitchen", 0.52, 0.0, 0.24, 0.30),
            ("主卫", "bath", 0.76, 0.0, 0.24, 0.30),
            ("天井", "courtyard", 0.52, 0.30, 0.06, 0.20),
            ("公卫", "bath", 0.58, 0.30, 0.18, 0.20),
            ("储藏", "storage", 0.76, 0.30, 0.24, 0.20),
            ("主卧", "master", 0.52, 0.50, 0.48, 0.50),
            ("次卧", "second", 0.0, 0.75, 0.26, 0.25),
            ("阳台", "balcony", 0.26, 0.75, 0.26, 0.25),
        ],
    ),
    "storage": (
        "收纳优先",
        "增加衣帽间与独立储藏，客厅略收窄，适合物品多、需要隐藏收纳的家庭。",
        84.9,
        [
            ("客厅", "living", 0.0, 0.0, 0.55, 0.50),
            ("餐厅", "dining", 0.0, 0.50, 0.55, 0.18),
            ("厨房", "kitchen", 0.55, 0.0, 0.27, 0.28),
            ("储藏", "storage", 0.82, 0.0, 0.18, 0.28),
            ("天井", "courtyard", 0.55, 0.28, 0.06, 0.24),
            ("公卫", "bath", 0.61, 0.28, 0.21, 0.24),
            ("主卫", "bath", 0.82, 0.28, 0.18, 0.24),
            ("主卧", "master", 0.55, 0.52, 0.45, 0.48),
            ("次卧", "second", 0.0, 0.68, 0.275, 0.32),
            ("储藏", "storage", 0.275, 0.68, 0.275, 0.32),
        ],
    ),
}


def _rooms_for_layout(
    layout: list[tuple[str, str, float, float, float, float]], width_mm: int, depth_mm: int
) -> list[PlanRoom]:
    rooms: list[PlanRoom] = []
    for name, room_type, x, y, w, d in layout:
        x_mm = round(width_mm * x / 10) * 10
        y_mm = round(depth_mm * y / 10) * 10
        x2_mm = round(width_mm * (x + w) / 10) * 10
        y2_mm = round(depth_mm * (y + d) / 10) * 10
        w_mm = max(300, x2_mm - x_mm)
        d_mm = max(300, y2_mm - y_mm)
        rooms.append(
            PlanRoom(
                name=name,
                type=room_type,
                x_mm=x_mm,
                y_mm=y_mm,
                w_mm=w_mm,
                d_mm=d_mm,
                area_m2=round(w_mm * d_mm / 1_000_000, 1),
            )
        )
    return rooms


def _openings(orientation: Side, entry: Side, width_mm: int, depth_mm: int) -> list[PlanOpening]:
    openings = [
        PlanOpening(
            type="entry",
            side=entry,
            offset_mm=round((width_mm if entry in {"north", "south"} else depth_mm) * 0.5),
            width_mm=1000,
        )
    ]
    span = width_mm if orientation in {"north", "south"} else depth_mm
    for index, ratio in enumerate((0.32, 0.68)):
        openings.append(
            PlanOpening(
                type="window",
                side=orientation,
                offset_mm=round(span * ratio),
                width_mm=1800 if index == 0 else 1400,
            )
        )
    return openings


class PlanFromDescriptionPlugin:
    manifest = PluginManifest(
        id="plan-from-description",
        name="语音 / 文字生成平面图",
        version="0.1.0",
        description=(
            "根据面积、房间、朝向、入户和水电位置生成方案级平面图，并给出公区优先、"
            "卧室优先、收纳优先三套区域划分。缺少关键信息时会逐项追问。"
        ),
        capabilities=[Capability.PLAN_FROM_DESCRIPTION],
        provider_required=False,
        license="Project-Internal-1.0",
        config={"questions": list(_QUESTIONS)},
    )

    async def run(
        self, request: PluginRunRequest, context: PluginContext
    ) -> PluginRunResult:
        payload = _merge_answers(request.payload)
        text = str(payload.get("text") or "")
        parsed = _parse_text(text)
        merged: dict[str, Any] = {**parsed, **{k: v for k, v in payload.items() if v not in (None, "")}}

        orientation = _normalize_side(merged.get("orientation"))
        entry = _normalize_side(merged.get("entry"))
        water = str(merged.get("water") or "").strip()
        power = str(merged.get("power") or "").strip()
        gas = str(merged.get("gas") or "").strip()

        questions = [
            _QUESTIONS[key]
            for key, value in (
                ("orientation", orientation),
                ("entry", entry),
                ("water", water),
                ("power", power),
                ("gas", gas),
            )
            if not value
        ]
        if questions:
            return PluginRunResult(
                plugin_id=self.manifest.id,
                status=PluginStatus.NEEDS_INPUT,
                output={
                    "parsed": {
                        "area_m2": merged.get("area_m2"),
                        "orientation": orientation,
                        "entry": entry,
                        "mep": {"water": water, "power": power, "gas": gas},
                    },
                    "message": "还需要确认朝向、入户与水电位置后才能给出可用的区域划分。",
                },
                questions=questions,
                warnings=["方案级尺寸，施工前必须现场测绘并复核结构。"],
                license=self.manifest.license,
            )

        try:
            area = float(merged.get("area_m2") or 90)
        except (TypeError, ValueError):
            area = 90.0
        width_mm, depth_mm = _dimensions(area)
        options: list[ZoningOption] = []
        for option_id, (label, description, score, layout) in _LAYOUTS.items():
            options.append(
                ZoningOption(
                    id=option_id,
                    label=label,
                    description=description,
                    score=score,
                    rooms=_rooms_for_layout(layout, width_mm, depth_mm),
                )
            )
        recommended = options[0]
        plan = DescriptionPlan(
            width_mm=width_mm,
            depth_mm=depth_mm,
            area_m2=round(width_mm * depth_mm / 1_000_000, 1),
            orientation=orientation,
            entry=entry,
            mep={"water": water, "power": power, "gas": gas},
            rooms=recommended.rooms,
            openings=_openings(orientation, entry, width_mm, depth_mm),
            zoning_options=options,
            assumptions=[
                f"面积按 {area:.1f} ㎡ 解析，方案外轮廓按 {width_mm / 1000:.2f} × {depth_mm / 1000:.2f} m 生成。",
                f"主要采光面：{orientation}；入户：{entry}。",
                f"给水：{water}；强电：{power}；燃气：{gas}。",
                "房间尺寸为方案级参考，未包含结构墙厚、梁柱、管井与规范退距。",
            ],
        )
        return PluginRunResult(
            plugin_id=self.manifest.id,
            status=PluginStatus.COMPLETED,
            output={
                "plan": plan.model_dump(),
                "recommended_option": recommended.id,
                "options": [option.model_dump() for option in options],
            },
            warnings=[
                "方案级尺寸，施工前必须现场测绘并复核结构、消防与燃气规范。",
                "区域划分为规则化参考，不是唯一答案；可继续用文字调整。",
            ],
            license=self.manifest.license,
        )
