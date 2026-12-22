"""Design style variants.

Each variant is a deterministic palette + finish scheme plus a small
layout emphasis tweak, so candidates differ in both look and measured
composition score. Application reuses the furniture-overlay pipeline,
which is exactly what the client's manual picks already go through.
"""

from __future__ import annotations

from dataclasses import field

from pydantic import BaseModel

from .aesthetics import AestheticReport, _is_dining, aesthetic_report
from .models import ProjectPreview


class VariantDefinition(BaseModel):
    style_id: str
    label: str
    description: str
    wall_color_hex: str
    floor_finish: str
    # category → material preset id or "#rrggbb"
    finish_by_category: dict[str, str]
    # layout emphasis: "axis" snaps dining x to the sofa x, "air" opens the
    # coffee-table walkway by nudging it toward the sofa, "none" keeps geometry.
    layout_emphasis: str = "none"


STYLE_VARIANTS: tuple[VariantDefinition, ...] = (
    VariantDefinition(
        style_id="modern",
        label="现代简约",
        description="灰调主色 + 石材茶几，构图均衡优先，适合小户型放大空间感。",
        wall_color_hex="#F4F4F1",
        floor_finish="mat_oak",
        finish_by_category={
            "sofa": "#4A4A48",
            "bed": "#AEB4BC",
            "table": "#D8D6D0",
            "dining_table": "#8A6B4F",
            "tv_cabinet": "#3E3E3C",
            "cabinet": "#DDDAD3",
        },
        layout_emphasis="none",
    ),
    VariantDefinition(
        style_id="cream",
        label="奶油风",
        description="奶油白墙 + 浅木地板 + 米咖布艺，微调布局拉开采光面通道。",
        wall_color_hex="#F3EBDC",
        floor_finish="#C9A97E",
        finish_by_category={
            "sofa": "#E4D7C3",
            "bed": "#EFE6D8",
            "table": "#E8E0D2",
            "dining_table": "#C7A57E",
            "tv_cabinet": "#D9CBB4",
            "cabinet": "#F0E9DC",
        },
        layout_emphasis="air",
    ),
    VariantDefinition(
        style_id="new_chinese",
        label="新中式",
        description="深胡桃木 + 赭红织物，餐桌与沙发对齐轴线，强调秩序感。",
        wall_color_hex="#EFE9E0",
        floor_finish="#4A3524",
        finish_by_category={
            "sofa": "#7E3B32",
            "bed": "#6B4A38",
            "table": "#2E2A26",
            "dining_table": "#3E2F23",
            "tv_cabinet": "#33261B",
            "cabinet": "#4A3524",
        },
        layout_emphasis="axis",
    ),
)


class VariantCandidate(BaseModel):
    """One ranked alternative returned to the client for selection."""

    variant_id: str
    style_id: str
    label: str
    description: str
    wall_color_hex: str
    score: float
    components: list[dict[str, object]]
    asset_finishes: dict[str, str] = field(default_factory=dict)
    asset_positions: dict[str, list[int]] = field(default_factory=dict)
    floor_finish: str = "mat_oak"


def _apply_finishes(base: ProjectPreview, definition: VariantDefinition) -> ProjectPreview:
    preview = base.model_copy(deep=True)
    preview.render.wall_color_hex = definition.wall_color_hex
    for slab in preview.render.floor_slabs:
        slab.finish_material_id = definition.floor_finish
    for asset in preview.render.assets:
        # Client-picked custom colors always win over style presets.
        if asset.provenance == "custom_match":
            continue
        category_key = "dining_table" if _is_dining(asset) else asset.category
        finish = definition.finish_by_category.get(category_key)
        if finish:
            asset.material_id = finish
    return preview


def _axis_emphasis(preview: ProjectPreview) -> dict[str, list[int]]:
    """New Chinese style: align the dining table's Y with the seating band so the living
    zone reads as one axis (raises the measured alignment share)."""
    coffee = next((asset for asset in preview.render.assets if asset.category == "table" and "coffee" in asset.catalog_id), None)
    dining = next(
        (asset for asset in preview.render.assets
         if asset.category == "table" and "dining" in asset.catalog_id),
        None,
    )
    if coffee is None or dining is None or dining.position.y_mm == coffee.position.y_mm:
        return {}
    from .preview import find_asset_conflict  # local import avoids cycle

    candidate = dining.model_copy(update={
        "position": dining.position.model_copy(update={"y_mm": coffee.position.y_mm})
    })
    others = [asset for asset in preview.render.assets if asset.id != dining.id]
    if find_asset_conflict(others, candidate) is None:
        return {dining.id: [candidate.position.x_mm, candidate.position.y_mm]}
    return {}


def _air_emphasis(preview: ProjectPreview) -> dict[str, list[int]]:
    """Cream style: widen the sofa↔coffee knee room to 500 mm for an airier feel."""
    coffee = next((asset for asset in preview.render.assets if asset.category == "table" and "coffee" in asset.catalog_id), None)
    sofas = [asset for asset in preview.render.assets if asset.category == "sofa"]
    if coffee is None or not sofas:
        return {}
    from .preview import find_asset_conflict

    sofa = sofas[0]
    sofa_front = sofa.position.y_mm + sofa.depth_mm / 2  # rot 180 → front faces +y
    knee = coffee.position.y_mm - coffee.depth_mm / 2 - sofa_front
    if knee >= 500:
        return {}
    shift = int(500 - knee)
    candidate = coffee.model_copy(update={
        "position": coffee.position.model_copy(update={"y_mm": coffee.position.y_mm + shift})
    })
    others = [asset for asset in preview.render.assets if asset.id != coffee.id]
    if find_asset_conflict(others, candidate) is None:
        return {coffee.id: [candidate.position.x_mm, candidate.position.y_mm]}
    return {}


def build_variant_candidates(base: ProjectPreview) -> list[VariantCandidate]:
    """Score every style variant against the same aesthetic engine."""
    candidates: list[VariantCandidate] = []
    for definition in STYLE_VARIANTS:
        preview = _apply_finishes(base, definition)
        moves: dict[str, list[int]] = {}
        if definition.layout_emphasis == "axis":
            moves = _axis_emphasis(preview)
        elif definition.layout_emphasis == "air":
            moves = _air_emphasis(preview)
        for asset_id, position in moves.items():
            asset = next((item for item in preview.render.assets if item.id == asset_id), None)
            if asset is not None:
                asset.position = asset.position.model_copy(update={"x_mm": position[0], "y_mm": position[1]})
        report: AestheticReport = aesthetic_report(preview)
        candidates.append(
            VariantCandidate(
                variant_id=f"variant_{definition.style_id}",
                style_id=definition.style_id,
                label=definition.label,
                description=definition.description,
                wall_color_hex=definition.wall_color_hex,
                score=report.score,
                components=[component.model_dump() for component in report.components],
                asset_finishes={
                    asset.id: asset.material_id
                    for asset in preview.render.assets
                    if asset.category in definition.finish_by_category
                    and asset.provenance != "custom_match"
                },
                asset_positions=moves,
                floor_finish=definition.floor_finish,
            )
        )
    candidates.sort(key=lambda item: item.score, reverse=True)
    for rank, candidate in enumerate(candidates, start=1):
        candidate.variant_id = f"variant_{rank}_{candidate.style_id}"
    return candidates
