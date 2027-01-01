"""Renovation pitfall knowledge base.

``pitfalls.json`` next to this module is the curated seed: problems people
actually report after moving in (forums, 小红书, B 站 comments), each with how
to notice it in a design, how to fix it and how to verify the fix on site.

Two kinds of entries:

* geometry-backed entries name a detector (``detect``) in ``detectors.py``.
  The deterministic engine reports them from the scene, so the agent never has
  to "remember" them.
* advisory entries (``detect`` is ``null``) cannot be seen in geometry (site
  practice, procurement, lifetime).  The agent surfaces them at the right
  moment through :func:`advisory_for` – when the user mentions the topic, places
  that kind of furniture, or works in that kind of room.

Thresholds live in ``service.ReviewThresholds``; this module only holds the
knowledge and the lookup helpers.
"""
from __future__ import annotations

import json
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from ..models import StrictModel

PitfallSeverity = Literal["fail", "warning", "suggestion"]

PITFALLS_PATH = Path(__file__).with_name("pitfalls.json")


class Pitfall(StrictModel):
    """One real-world pitfall and what to do about it."""

    id: str
    category: str
    title: str
    symptom: str = ""
    cause: str = ""
    # Detector key for geometry-backed entries; None for advisory knowledge.
    detect: str | None = None
    severity: PitfallSeverity = "warning"
    fix: str = ""
    verify: str = ""
    source: str = ""
    url: str = ""


@lru_cache(maxsize=1)
def load_pitfalls() -> tuple[Pitfall, ...]:
    """Load the seed knowledge base (cached for the process lifetime)."""
    raw = json.loads(PITFALLS_PATH.read_text(encoding="utf-8"))
    return tuple(Pitfall.model_validate(item) for item in raw["pitfalls"])


@lru_cache(maxsize=1)
def pitfalls_by_id() -> dict[str, Pitfall]:
    return {item.id: item for item in load_pitfalls()}


@lru_cache(maxsize=1)
def pitfalls_by_detector() -> dict[str, tuple[Pitfall, ...]]:
    """Detector key → pitfalls that detector reports (same severity order)."""
    grouped: dict[str, list[Pitfall]] = {}
    for item in load_pitfalls():
        if item.detect:
            grouped.setdefault(item.detect, []).append(item)
    return {key: tuple(value) for key, value in grouped.items()}


def pitfall(pitfall_id: str) -> Pitfall | None:
    return pitfalls_by_id().get(pitfall_id)


# --- advisory triggers -------------------------------------------------------
# Every id below must be an entry WITHOUT a detector: geometry-backed pitfalls
# are reported by the detectors, and listing them here would say it twice.
# Furniture category → things to confirm before that purchase is finalised.
CATEGORY_ADVISORY: dict[str, tuple[str, ...]] = {
    "ac": ("HVAC.CEILING.CLEAR", "HVAC.DRAIN", "HVAC.PLAN.EARLY"),
    "cabinet": ("CABINET.MEASURE", "CABINET.HINGE", "CABINET.KICK", "PRODUCT.SPEC.SHEET"),
    "tv": ("LAYOUT.FURNISH.FIRST", "LIGHT.GLARE"),
    "tv_cabinet": ("ROBOT.CABLES", "LAYOUT.FURNISH.FIRST"),
    "bed": ("MEP.SOCKET.BED.HEIGHT", "LIGHT.CCT"),
    "table": ("LIGHT.LAYERS", "LIGHT.CCT"),
    "table_lamp": ("LIGHT.CCT",),
    "toilet": ("BATH.TRAP", "BATH.FLOOR.DRAIN"),
}
# Room type → practice that must be confirmed while that room is being edited.
ROOM_ADVISORY: dict[str, tuple[str, ...]] = {
    "bathroom": ("BATH.WATERPROOF.HEIGHT", "BATH.LOOP.TEST", "BATH.FLOOR.DRAIN", "BATH.EXHAUST"),
    "kitchen": ("LIGHT.KITCHEN.UNDER", "APPLIANCE.CUTOUT", "APPLIANCE.MODEL.FIRST", "QC.PHOTO.RECORD"),
    "bedroom": ("MEP.SOCKET.BED.HEIGHT", "SMART.LIGHT.ZONE", "HVAC.PLAN.EARLY"),
    "living_room": ("LIGHT.LAYERS", "LIGHT.GLARE", "SMART.LIGHT.ZONE", "LIGHT.CCT"),
    "dining_room": ("LIGHT.LAYERS", "LIGHT.CCT"),
    "balcony": ("HVAC.OUTDOOR", "ROBOT.WATER.DOCK"),
}
# Substrings in the user's message → topic the user is asking about.
KEYWORD_ADVISORY: dict[str, tuple[str, ...]] = {
    "扫地": ("ROBOT.THRESHOLD", "ROBOT.WATER.DOCK", "ROBOT.CABLES"),
    "机器人": ("ROBOT.THRESHOLD", "ROBOT.WATER.DOCK", "ROBOT.CABLES"),
    "智能": ("MEP.NEUTRAL", "SMART.SWITCH.TYPE", "SMART.SCENES"),
    "开关": ("MEP.NEUTRAL", "SMART.SWITCH.TYPE"),
    "窗帘": ("SMART.CURTAIN", "LIGHT.GLARE"),
    "水电": ("MEP.QUOTE", "MEP.DISCLOSE", "QC.PHOTO.RECORD"),
    "插座": ("MEP.SOCKET.BED.HEIGHT", "MEP.DISCLOSE"),
    "报价": ("MEP.QUOTE", "HVAC.DUCTED"),
    "预算": ("MEP.QUOTE", "HVAC.DUCTED", "CABINET.HINGE"),
    "老化": ("AGE.HOSE", "AGE.SEALANT", "AGE.PAINT"),
    "寿命": ("AGE.HEATER", "CABINET.HINGE", "AGE.WATERPROOF"),
    "几年": ("AGE.PAINT", "AGE.HOSE"),
    "验收": ("QC.ACCEPT.CABINET", "QC.HOLLOW.TILE", "BATH.LOOP.TEST"),
    "防水": ("BATH.WATERPROOF.HEIGHT", "BATH.LOOP.TEST", "AGE.WATERPROOF"),
    "冰箱": ("APPLIANCE.FRIDGE.ZEROGAP", "APPLIANCE.MODEL.FIRST"),
    "嵌入": ("APPLIANCE.CUTOUT", "APPLIANCE.MODEL.FIRST", "PRODUCT.SPEC.SHEET"),
    "蒸烤": ("APPLIANCE.OVEN.VENT", "APPLIANCE.CUTOUT"),
    "洗烘": ("APPLIANCE.WASHER.DEPTH", "APPLIANCE.MODEL.FIRST"),
    "空调": ("HVAC.CEILING.CLEAR", "HVAC.DRAIN", "HVAC.OUTDOOR"),
    "灯": ("LIGHT.LAYERS", "LIGHT.CCT", "LIGHT.GLARE"),
    "定制": ("CABINET.MEASURE", "CABINET.HINGE", "QC.ACCEPT.CABINET"),
    "风管": ("HVAC.DUCTED",),
    "中央空调": ("HVAC.DUCTED",),
}
# Labels that reveal what a generic "cabinet" really is.
_LABEL_ADVISORY: dict[str, tuple[str, ...]] = {
    "冰箱": ("APPLIANCE.FRIDGE.ZEROGAP",),
    "fridge": ("APPLIANCE.FRIDGE.ZEROGAP",),
    "蒸烤": ("APPLIANCE.OVEN.VENT",),
    "oven": ("APPLIANCE.OVEN.VENT",),
    "洗": ("APPLIANCE.WASHER.DEPTH",),
    "基站": ("ROBOT.WATER.DOCK", "ROBOT.THRESHOLD"),
    "dock": ("ROBOT.WATER.DOCK",),
}


def advisory_for(
    text: str = "",
    *,
    rooms: Iterable[str] = (),
    categories: Iterable[str] = (),
    labels: Iterable[str] = (),
    limit: int = 4,
) -> list[Pitfall]:
    """Advisory pitfalls relevant to what the user just did or asked about.

    Scoring is additive (topic keyword 3, room 2, category 2, label 3) so a
    directly mentioned topic wins over an incidental room type.  Geometry-backed
    entries are never returned here; those come from the detectors.
    """
    scores: dict[str, int] = {}
    folded = text.casefold()
    for keyword, ids in KEYWORD_ADVISORY.items():
        if keyword.casefold() in folded:
            for pitfall_id in ids:
                scores[pitfall_id] = scores.get(pitfall_id, 0) + 3
    for room in rooms:
        for pitfall_id in ROOM_ADVISORY.get(room, ()):
            scores[pitfall_id] = scores.get(pitfall_id, 0) + 2
    for category in categories:
        for pitfall_id in CATEGORY_ADVISORY.get(category, ()):
            scores[pitfall_id] = scores.get(pitfall_id, 0) + 2
    for label in labels:
        label_folded = label.casefold()
        for marker, ids in _LABEL_ADVISORY.items():
            if marker.casefold() in label_folded:
                for pitfall_id in ids:
                    scores[pitfall_id] = scores.get(pitfall_id, 0) + 3
    ordered = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    result: list[Pitfall] = []
    for pitfall_id, _score in ordered:
        item = pitfalls_by_id().get(pitfall_id)
        if item is None or item.detect is not None:
            continue
        result.append(item)
        if len(result) >= limit:
            break
    return result


def pitfall_summary(item: Pitfall) -> dict[str, Any]:
    """Compact form for envelopes, API payloads and the workbench panel."""
    return {
        "id": item.id,
        "category": item.category,
        "title": item.title,
        "severity": item.severity,
        "fix": item.fix,
        "verify": item.verify,
        "source": item.source,
        "url": item.url,
    }
