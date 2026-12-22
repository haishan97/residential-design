from __future__ import annotations

from pathlib import Path

import pytest

from residential_design.config import Settings
from residential_design.plugins import (
    Capability,
    PluginContext,
    PluginRunRequest,
    PluginStatus,
    UserAssetLibrary,
    build_registry,
)

PNG_1PX = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl2nXQAAAAASUVORK5CYII="
)


def _context(tmp_path: Path) -> PluginContext:
    settings = Settings(
        agent_mode="mock",
        deepseek_api_key=None,
        user_asset_path=tmp_path / "user_assets.json",
    )
    return PluginContext(
        settings=settings,
        library=UserAssetLibrary(settings.user_asset_path),
    )


def _overlap(a: dict, b: dict) -> bool:
    return (
        a["x_mm"] < b["x_mm"] + b["w_mm"]
        and a["x_mm"] + a["w_mm"] > b["x_mm"]
        and a["y_mm"] < b["y_mm"] + b["d_mm"]
        and a["y_mm"] + a["d_mm"] > b["y_mm"]
    )


@pytest.mark.asyncio
async def test_registry_exposes_six_capabilities(tmp_path):
    registry = build_registry()
    manifests = registry.manifests()
    assert len(manifests) == 6
    capabilities = {cap for manifest in manifests for cap in manifest.capabilities}
    assert capabilities == {
        Capability.CAPTURE_TO_ASSET,
        Capability.PLAN_FROM_DESCRIPTION,
        Capability.PLAN_FROM_IMAGE,
        Capability.PRODUCT_TO_MODEL,
        Capability.ASSET_PROVIDER,
        Capability.BRAND_SOURCING,
    }


@pytest.mark.asyncio
async def test_description_plan_asks_then_generates_three_zoning_options(tmp_path):
    registry = build_registry()
    context = _context(tmp_path)

    missing = await registry.run(
        "plan-from-description",
        PluginRunRequest(payload={"text": "90 平方米"}),
        context,
    )
    assert missing.status == PluginStatus.NEEDS_INPUT
    assert {question.id for question in missing.questions} == {
        "orientation",
        "entry",
        "water",
        "power",
        "gas",
    }

    complete = await registry.run(
        "plan-from-description",
        PluginRunRequest(
            payload={
                "text": "90 平方米，朝南，入户在西侧，水管在东侧，配电箱在玄关，燃气在厨房"
            }
        ),
        context,
    )
    assert complete.status == PluginStatus.COMPLETED
    plan = complete.output["plan"]
    assert plan["orientation"] == "south"
    assert plan["entry"] == "west"
    assert plan["mep"] == {"water": "east", "power": "玄关", "gas": "厨房"}
    assert len(complete.output["options"]) == 3
    assert plan["width_mm"] > 5000
    assert plan["depth_mm"] > 4000
    assert {"天井", "公卫", "主卫"} <= {room["name"] for room in plan["rooms"]}
    for option in complete.output["options"]:
        rooms = option["rooms"]
        assert len(rooms) >= 8
        for index, room in enumerate(rooms):
            for other in rooms[index + 1 :]:
                assert not _overlap(room, other), (option["id"], room["name"], other["name"])
    assert any(opening["type"] == "entry" for opening in plan["openings"])
    assert any(opening["type"] == "window" for opening in plan["openings"])


@pytest.mark.asyncio
async def test_product_to_model_defaults_and_library(tmp_path):
    registry = build_registry()
    context = _context(tmp_path)
    result = await registry.run(
        "product-to-model",
        PluginRunRequest(
            payload={
                "category": "fridge",
                "width_mm": 700,
                "depth_mm": 700,
                "height_mm": 1800,
            }
        ),
        context,
    )
    assert result.status == PluginStatus.COMPLETED
    asset = result.output["asset"]
    assert asset["category"] == "fridge"
    assert asset["width_mm"] == 700
    assert asset["license"] == "User-Provided-1.0"
    assert asset["needs_verification"] is True
    assert result.output["saved_to_library"] is True
    saved = await context.library.list()
    assert saved[0]["id"] == asset["id"]


@pytest.mark.asyncio
async def test_capture_without_provider_returns_explicit_placeholder(tmp_path):
    registry = build_registry()
    context = _context(tmp_path)
    result = await registry.run(
        "capture-to-asset",
        PluginRunRequest(
            payload={
                "photos": [PNG_1PX],
                "name": "拍摄沙发",
                "width_mm": 2000,
                "depth_mm": 900,
                "height_mm": 780,
            }
        ),
        context,
    )
    assert result.status == PluginStatus.COMPLETED
    assert result.output["mode"] == "placeholder-capture"
    assert result.output["provider_required"] is True
    assert any("占位" in warning for warning in result.warnings)
    assert result.output["saved_to_library"] is True


@pytest.mark.asyncio
async def test_remote_asset_provider_is_licensed(tmp_path):
    registry = build_registry()
    result = await registry.run(
        "licensed-asset-provider",
        PluginRunRequest(payload={}),
        _context(tmp_path),
    )
    assert result.status == PluginStatus.COMPLETED
    assets = result.output["assets"]
    assert len(assets) == 3
    assert all(asset["commercial_use"] for asset in assets)
    for asset in assets:
        if asset["license"] == "CC-BY-4.0":
            assert asset["attribution"]


@pytest.mark.asyncio
async def test_image_plan_requires_a_vision_provider(tmp_path):
    registry = build_registry()
    result = await registry.run(
        "plan-from-image",
        PluginRunRequest(payload={"image_data_url": PNG_1PX}),
        _context(tmp_path),
    )
    assert result.status == PluginStatus.NEEDS_PROVIDER
    assert "视觉" in result.output["message"]
    assert "内置 API 视觉模型已移除" in " ".join(result.warnings)
