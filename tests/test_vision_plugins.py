"""Plugin integration tests for the independent external vision agent.

Covers plan-from-image and product-to-model in disabled / mock / configured
modes, strict degradation on malformed output and auth failures, and the
custom-furniture API path.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
from pathlib import Path

import httpx
import pytest

from residential_design.api import (
    app,
    get_agent,
    get_plugin_registry,
    get_settings,
    get_store,
    get_vision_agent,
)
from residential_design.config import Settings
from residential_design.plugins import (
    PluginContext,
    PluginRunRequest,
    PluginStatus,
    UserAssetLibrary,
    build_registry,
)
from residential_design.plugins.builtin.plan_from_image import (
    ExtractedOpening,
    ExtractedRoom,
    ImagePlanExtraction,
    PlanFromImagePlugin,
)
from residential_design.plugins.builtin.product_to_model import ProductToModelPlugin
from residential_design.vision import (
    PROBE_IMAGE_DATA_URL,
    OpenAICompatibleVisionAgent,
    ExternalVisionAgent,
)

PNG_BYTES = base64.b64decode(PROBE_IMAGE_DATA_URL.split(",", 1)[1])
PNG_SHA256 = hashlib.sha256(PNG_BYTES).hexdigest()
SECRET_KEY = "plugin-" + "vision-secret-77c1"
OPENAI_BASE = "https://vlm.example/v1"


def plan_payload(**overrides) -> dict:
    payload: dict[str, object] = {
        "rooms": [
            {"name": "客厅", "x": 0.0, "y": 0.0, "w": 0.6, "d": 0.6},
            {"name": "主卧", "x": 0.6, "y": 0.0, "w": 0.4, "d": 0.6},
        ],
        "openings": [
            {"type": "entry", "side": "south", "offset": 0.1, "width": 0.12},
            {"type": "window", "side": "north", "offset": 0.2, "width": 0.3},
        ],
        "total_width_mm": 10800,
        "total_depth_mm": 7200,
        "scale_known": True,
        "notes": ["图纸标注总尺寸 10800×7200。"],
        "confidence": 0.86,
    }
    payload.update(overrides)
    return payload


def furniture_payload(**overrides) -> dict:
    payload: dict[str, object] = {
        "category": "armchair",
        "style_label": "北欧白蜡木扶手椅",
        "material": "白蜡木",
        "upholstery": "wood",
        "primary_color_hex": "#B08A63",
        "secondary_color_hex": "#C3BBA9",
        "cushion_count": 1,
        "arm_style": "round",
        "leg_style": "wood",
        "confidence": 0.91,
        "dimension_confidence": 0.82,
        "notes": "可见实木框架与浅色坐垫。",
        "warnings": [],
    }
    payload.update(overrides)
    return payload


def _settings(tmp_path: Path, **overrides) -> Settings:
    base: dict[str, object] = {
        "_env_file": None,
        "agent_mode": "mock",
        "user_asset_path": tmp_path / "user_assets.json",
        "vision_agent_mode": "disabled",
        "vision_agent_base_url": None,
        "vision_agent_api_key": None,
        "vision_agent_model": None,
        "vision_agent_app_id": None,
    }
    base.update(overrides)
    return Settings(**base)


def _context(tmp_path: Path, **overrides) -> PluginContext:
    settings = _settings(tmp_path, **overrides)
    return PluginContext(
        settings=settings, library=UserAssetLibrary(settings.user_asset_path)
    )


def _openai_settings(tmp_path: Path, **overrides) -> Settings:
    return _settings(
        tmp_path,
        vision_agent_mode="openai_compatible",
        vision_agent_base_url=OPENAI_BASE,
        vision_agent_model="qwen-vl-test",
        vision_agent_api_key=SECRET_KEY,
        vision_agent_label="外部视觉端点",
        **overrides,
    )


def _openai_agent(handler, tmp_path: Path, **overrides) -> OpenAICompatibleVisionAgent:
    return OpenAICompatibleVisionAgent(
        _openai_settings(tmp_path, **overrides), transport=httpx.MockTransport(handler)
    )


def _openai_reply(content: str, *, model: str = "qwen-vl-test") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "chatcmpl-plugin",
            "model": model,
            "choices": [
                {"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        },
    )


# ---------------------------------------------------------------------------
# plan-from-image
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_plan_from_image_disabled_stays_needs_provider(tmp_path):
    registry = build_registry()
    result = await registry.run(
        "plan-from-image",
        PluginRunRequest(payload={"image_data_url": PROBE_IMAGE_DATA_URL}),
        _context(tmp_path),
    )

    assert result.status == PluginStatus.NEEDS_PROVIDER
    assert result.provider is None
    assert "视觉" in result.output["message"]
    assert result.output["vision_mode"] == "disabled"
    assert result.output["error"]["code"] == "disabled"
    assert "extraction" not in result.output
    assert "内置 API 视觉模型已移除" in " ".join(result.warnings)


@pytest.mark.asyncio
async def test_plan_from_image_unconfigured_openai_reports_not_configured(tmp_path):
    registry = build_registry()
    context = _context(tmp_path, vision_agent_mode="openai_compatible")
    result = await registry.run(
        "plan-from-image",
        PluginRunRequest(payload={"image_data_url": PROBE_IMAGE_DATA_URL}),
        context,
    )

    assert result.status == PluginStatus.NEEDS_PROVIDER
    assert result.output["vision_mode"] == "openai_compatible"
    assert result.output["error"]["code"] == "not_configured"
    assert "BASE_URL" in result.output["error"]["message"]
    assert "MODEL" in result.output["error"]["message"]
    assert "extraction" not in result.output
    assert any("BASE_URL" in warning for warning in result.warnings)


@pytest.mark.asyncio
async def test_plan_from_image_mock_vision_returns_structured_provenance(tmp_path):
    registry = build_registry()
    result = await registry.run(
        "plan-from-image",
        PluginRunRequest(payload={"image_data_url": PROBE_IMAGE_DATA_URL}),
        _context(tmp_path, vision_agent_mode="mock"),
    )

    assert result.status == PluginStatus.COMPLETED
    output = result.output
    assert output["requires_review"] is True
    extraction = ImagePlanExtraction.model_validate(output["extraction"])
    assert len(extraction.rooms) == 5
    assert len(extraction.openings) == 4
    assert isinstance(extraction.rooms[0], ExtractedRoom)
    assert isinstance(extraction.openings[0], ExtractedOpening)
    provenance = output["provenance"]
    assert provenance["mode"] == "mock"
    assert provenance["mock"] is True
    assert provenance["requires_review"] is True
    assert provenance["source"] == "mock-vision-agent"
    assert provenance["model"] == "mock-vision-agent-v1"
    assert provenance["task"] == "analyze_plan_image"
    assert provenance["confidence"] == 0.5
    assert provenance["scale_known"] is False
    assert provenance["image_sha256"] == PNG_SHA256
    assert provenance["image_bytes"] == len(PNG_BYTES)
    assert provenance["telemetry"]["latency_ms"] is not None
    assert result.provider == "mock-vision-agent"
    assert "MockVisionAgent" in result.warnings[0]
    assert "未读取真实图片" in result.warnings[0]
    assert any("归一化" in warning for warning in result.warnings)


@pytest.mark.asyncio
async def test_plan_from_image_openai_vision_success_request_and_provenance(tmp_path):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert str(request.url) == "https://vlm.example/v1/chat/completions"
        assert request.headers["Authorization"] == f"Bearer {SECRET_KEY}"
        body = json.loads(request.content)
        parts = body["messages"][1]["content"]
        assert parts[1]["image_url"]["url"] == PROBE_IMAGE_DATA_URL
        assert "analyze_plan_image" in parts[0]["text"]
        assert "ImagePlanExtraction" in parts[0]["text"]
        assert "scale_known" in parts[0]["text"]
        return _openai_reply("```json\n" + json.dumps(plan_payload(), ensure_ascii=False) + "\n```")

    agent = _openai_agent(handler, tmp_path)
    plugin = PlanFromImagePlugin(vision_agent=agent)
    context = _context(
        tmp_path,
        vision_agent_mode="openai_compatible",
        vision_agent_base_url=OPENAI_BASE,
        vision_agent_model="qwen-vl-test",
        vision_agent_api_key=SECRET_KEY,
    )
    result = await plugin.run(
        PluginRunRequest(payload={"image_data_url": PROBE_IMAGE_DATA_URL}), context
    )

    assert result.status == PluginStatus.COMPLETED
    assert len(requests) == 1
    output = result.output
    extraction = output["extraction"]
    assert [room["name"] for room in extraction["rooms"]] == ["客厅", "主卧"]
    assert extraction["total_width_mm"] == 10800
    assert extraction["scale_known"] is True
    assert extraction["confidence"] == pytest.approx(0.86)
    provenance = output["provenance"]
    assert provenance["mode"] == "openai_compatible"
    assert provenance["mock"] is False
    assert provenance["source"] == "openai-compatible-vision:qwen-vl-test"
    assert provenance["model"] == "qwen-vl-test"
    assert provenance["label"] == "外部视觉端点"
    assert provenance["confidence"] == pytest.approx(0.86)
    assert provenance["scale_known"] is True
    assert provenance["image_sha256"] == PNG_SHA256
    assert provenance["telemetry"]["total_tokens"] == 15
    assert provenance["telemetry"]["task_id"] == "chatcmpl-plugin"
    assert result.provider == "openai-compatible-vision:qwen-vl-test"
    assert any("标注总尺寸" in warning for warning in result.warnings)
    assert any("需人工确认" in warning for warning in result.warnings)
    assert "MockVisionAgent" not in " ".join(result.warnings)
    assert SECRET_KEY not in json.dumps(result.model_dump(), ensure_ascii=False)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("content", "expected_code"),
    [
        ("好的，这是识别结果：客厅很大。", "invalid_output"),
        ("{broken json", "invalid_output"),
        (
            json.dumps(
                plan_payload(rooms=[{"name": "客厅", "x": 0.8, "y": 0.0, "w": 0.4, "d": 0.5}]),
                ensure_ascii=False,
            ),
            "invalid_output",
        ),
        (
            json.dumps({**plan_payload(), "unexpected": 1}, ensure_ascii=False),
            "invalid_output",
        ),
        (json.dumps({"unavailable": True, "reason": "图片模糊"}), "vision_unavailable"),
    ],
)
async def test_plan_from_image_bad_model_output_degrades_to_needs_provider(
    tmp_path, content, expected_code
):
    def handler(request: httpx.Request) -> httpx.Response:
        return _openai_reply(content)

    agent = _openai_agent(handler, tmp_path)
    plugin = PlanFromImagePlugin(vision_agent=agent)
    result = await plugin.run(
        PluginRunRequest(payload={"image_data_url": PROBE_IMAGE_DATA_URL}),
        _context(tmp_path, vision_agent_mode="openai_compatible"),
    )

    assert result.status == PluginStatus.NEEDS_PROVIDER
    assert result.provider is None
    assert "extraction" not in result.output
    assert result.output["error"]["code"] == expected_code
    assert result.output["vision_mode"] == "openai_compatible"
    joined = " ".join(result.warnings)
    assert "已降级为 needs_provider" in joined
    assert "不会伪造识别结果" in joined
    assert SECRET_KEY not in json.dumps(result.model_dump(), ensure_ascii=False)


@pytest.mark.asyncio
async def test_plan_from_image_auth_failure_degrades_without_retry_or_key_leak(tmp_path):
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(401, json={"error": f"invalid key {SECRET_KEY}"})

    settings = _settings(
        tmp_path,
        vision_agent_mode="external",
        vision_agent_base_url="https://vision.example/api/proxy/api/v1",
        vision_agent_app_id="vision-app-001",
        vision_agent_api_key=SECRET_KEY,
        vision_agent_model="qwen-vl-max",
        vision_agent_label="外部视觉智能体",
        vision_agent_max_retries=3,
    )

    async def no_sleep(delay: float) -> None:
        raise AssertionError("401 must not be retried")

    agent = ExternalVisionAgent(
        settings, transport=httpx.MockTransport(handler), sleep=no_sleep
    )
    plugin = PlanFromImagePlugin(vision_agent=agent)
    context = PluginContext(settings=settings, library=UserAssetLibrary(settings.user_asset_path))
    result = await plugin.run(
        PluginRunRequest(payload={"image_data_url": PROBE_IMAGE_DATA_URL}), context
    )

    assert result.status == PluginStatus.NEEDS_PROVIDER
    assert result.output["error"]["code"] == "auth_failed"
    assert "鉴权失败" in result.output["error"]["message"]
    assert "extraction" not in result.output
    assert len(calls) == 1
    dumped = json.dumps(result.model_dump(), ensure_ascii=False)
    assert SECRET_KEY not in dumped
    assert "auth_failed" in " ".join(result.warnings)


@pytest.mark.asyncio
async def test_plan_from_image_rejects_invalid_and_oversized_image_inputs(tmp_path):
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return _openai_reply(json.dumps(plan_payload(), ensure_ascii=False))

    agent = _openai_agent(handler, tmp_path, vision_agent_max_image_bytes=1024)
    plugin = PlanFromImagePlugin(vision_agent=agent)
    context = _context(tmp_path, vision_agent_mode="openai_compatible")

    gif = await plugin.run(
        PluginRunRequest(payload={"image_data_url": "data:image/gif;base64,R0lGODlhAQABAAAAACw="}),
        context,
    )
    assert gif.status == PluginStatus.NEEDS_INPUT
    assert gif.output["error"]["code"] == "invalid_input"
    assert gif.questions and gif.questions[0].id == "image_data_url"

    fake_png = "data:image/png;base64," + base64.b64encode(b"not really a png").decode("ascii")
    wrong_magic = await plugin.run(
        PluginRunRequest(payload={"image_data_url": fake_png}), context
    )
    assert wrong_magic.status == PluginStatus.NEEDS_INPUT
    assert wrong_magic.output["error"]["code"] == "invalid_input"

    oversized = b"\x89PNG\r\n\x1a\n" + b"\x00" * 2048
    big = "data:image/png;base64," + base64.b64encode(oversized).decode("ascii")
    too_big = await plugin.run(
        PluginRunRequest(payload={"image_data_url": big}), context
    )
    assert too_big.status == PluginStatus.NEEDS_INPUT
    assert too_big.output["error"]["code"] == "image_too_large"

    local_path = await plugin.run(
        PluginRunRequest(payload={"image_data_url": "C:\\Users\\public\\plan.png"}), context
    )
    assert local_path.status == PluginStatus.NEEDS_INPUT
    assert "error" not in local_path.output
    assert calls == []

    ok = await plugin.run(
        PluginRunRequest(payload={"image_data_url": PROBE_IMAGE_DATA_URL}), context
    )
    assert ok.status == PluginStatus.COMPLETED
    assert len(calls) == 1


# ---------------------------------------------------------------------------
# product-to-model
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_product_to_model_disabled_keeps_deterministic_approximation(tmp_path):
    registry = build_registry()
    result = await registry.run(
        "product-to-model",
        PluginRunRequest(
            payload={
                "image_data_url": PROBE_IMAGE_DATA_URL,
                "category": "sofa",
                "width_mm": 2100,
                "depth_mm": 900,
                "height_mm": 780,
            }
        ),
        _context(tmp_path),
    )

    assert result.status == PluginStatus.COMPLETED
    asset = result.output["asset"]
    assert result.output["source"] == "parametric-defaults"
    assert result.output["mode"] == "parametric-approximation"
    assert asset["mode"] == "parametric-approximation"
    assert asset["source"] == "parametric-defaults"
    assert asset["provider"] == "deterministic-parametric"
    assert asset["category"] == "sofa"
    assert asset["material"] == "科技布 · 燕麦"
    assert asset["finish"] == "#a9a193"
    assert asset["needs_verification"] is True
    assert asset["confidence"] == 0.75
    assert asset["thumbnail_data_url"].startswith("data:image/jpeg;base64,")
    provenance = result.output["provenance"]
    assert provenance["mode"] == "deterministic"
    assert provenance["source"] == "parametric-defaults"
    assert provenance["mock"] is False
    assert provenance["requires_review"] is True
    assert asset["spec"]["provenance"] == provenance
    assert any("内置 API 视觉模型已移除" in warning for warning in result.warnings)
    assert any("需人工复核" in warning for warning in result.warnings)
    assert SECRET_KEY not in json.dumps(result.model_dump(), ensure_ascii=False)


@pytest.mark.asyncio
async def test_product_to_model_openai_vision_reads_category_material_color(tmp_path):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        body = json.loads(request.content)
        parts = body["messages"][1]["content"]
        assert parts[1]["image_url"]["url"] == PROBE_IMAGE_DATA_URL
        assert "analyze_furniture_image" in parts[0]["text"]
        assert "FurnitureVisionResult" in parts[0]["text"]
        assert '"width_mm":850' in parts[0]["text"]
        return _openai_reply(json.dumps(furniture_payload(), ensure_ascii=False))

    agent = _openai_agent(handler, tmp_path)
    plugin = ProductToModelPlugin(vision_agent=agent)
    context = _context(tmp_path, vision_agent_mode="openai_compatible")
    result = await plugin.run(
        PluginRunRequest(
            payload={
                "image_data_url": PROBE_IMAGE_DATA_URL,
                "width_mm": 850,
                "depth_mm": 850,
                "height_mm": 800,
                "save_to_library": False,
            }
        ),
        context,
    )

    assert result.status == PluginStatus.COMPLETED
    assert len(requests) == 1
    output = result.output
    asset = output["asset"]
    assert asset["category"] == "armchair"
    assert asset["material"] == "白蜡木"
    assert asset["finish"] == "#b08a63"
    assert asset["name"] == "北欧白蜡木扶手椅"
    assert asset["width_mm"] == 850 and asset["depth_mm"] == 850 and asset["height_mm"] == 800
    assert asset["mode"] == "vision-parametric"
    assert asset["source"] == "vision-agent:openai_compatible"
    assert asset["provider"] == "openai-compatible-vision:qwen-vl-test"
    assert asset["confidence"] == pytest.approx(0.91)
    # Vision-derived attributes always keep the review flag, even when sizes are given.
    assert asset["needs_verification"] is True
    assert output["mode"] == "vision-parametric"
    assert output["source"] == "vision-agent:openai_compatible"
    assert output["saved_to_library"] is False
    assert any("视觉识别风格：北欧白蜡木扶手椅" in item for item in asset["features"])
    assert asset["thumbnail_data_url"].startswith("data:image/jpeg;base64,")
    provenance = output["provenance"]
    assert provenance["mode"] == "openai_compatible"
    assert provenance["mock"] is False
    assert provenance["model"] == "qwen-vl-test"
    assert provenance["task"] == "analyze_furniture_image"
    assert provenance["confidence"] == pytest.approx(0.91)
    assert provenance["dimension_confidence"] == pytest.approx(0.82)
    assert provenance["image_sha256"] == PNG_SHA256
    assert provenance["telemetry"]["total_tokens"] == 15
    assert asset["spec"]["provenance"] == provenance
    assert result.provider == "openai-compatible-vision:qwen-vl-test"
    joined = " ".join(result.warnings)
    assert "需人工复核" in joined
    assert "MockVisionAgent" not in joined
    assert SECRET_KEY not in json.dumps(result.model_dump(), ensure_ascii=False)


@pytest.mark.asyncio
async def test_product_to_model_user_fields_override_vision_estimates(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return _openai_reply(json.dumps(furniture_payload(), ensure_ascii=False))

    agent = _openai_agent(handler, tmp_path)
    plugin = ProductToModelPlugin(vision_agent=agent)
    result = await plugin.run(
        PluginRunRequest(
            payload={
                "image_data_url": PROBE_IMAGE_DATA_URL,
                "category": "sofa",
                "material": "用户指定材质",
                "finish": "#112233",
                "name": "用户命名",
                "width_mm": 2000,
                "depth_mm": 900,
                "height_mm": 800,
                "save_to_library": False,
            }
        ),
        _context(tmp_path, vision_agent_mode="openai_compatible"),
    )

    asset = result.output["asset"]
    assert asset["category"] == "sofa"
    assert asset["material"] == "用户指定材质"
    assert asset["finish"] == "#112233"
    assert asset["name"] == "用户命名"
    assert asset["mode"] == "vision-parametric"
    assert asset["needs_verification"] is True


@pytest.mark.asyncio
async def test_product_to_model_mock_vision_is_marked_as_mock(tmp_path):
    registry = build_registry()
    result = await registry.run(
        "product-to-model",
        PluginRunRequest(
            payload={
                "image_data_url": PROBE_IMAGE_DATA_URL,
                "width_mm": 2200,
                "depth_mm": 950,
                "height_mm": 780,
                "save_to_library": False,
            }
        ),
        _context(tmp_path, vision_agent_mode="mock"),
    )

    assert result.status == PluginStatus.COMPLETED
    asset = result.output["asset"]
    assert asset["category"] == "sofa"
    assert asset["material"] == "棉麻布艺"
    assert asset["finish"] == "#9a9488"
    assert asset["mode"] == "vision-parametric"
    assert asset["source"] == "vision-agent:mock"
    assert asset["provider"] == "mock-vision-agent"
    assert asset["needs_verification"] is True
    provenance = result.output["provenance"]
    assert provenance["mode"] == "mock"
    assert provenance["mock"] is True
    assert provenance["model"] == "mock-vision-agent-v1"
    assert provenance["image_sha256"] == PNG_SHA256
    assert result.provider == "mock-vision-agent"
    assert "MockVisionAgent" in result.warnings[0]
    assert "不得作为设计依据" in result.warnings[0]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("content", "expected_code"),
    [
        ("这不是 JSON", "invalid_output"),
        (json.dumps(furniture_payload(category="spaceship"), ensure_ascii=False), "invalid_output"),
        (json.dumps(furniture_payload(confidence=1.5), ensure_ascii=False), "invalid_output"),
        (json.dumps({**furniture_payload(), "provider": "extra"}, ensure_ascii=False), "invalid_output"),
        (json.dumps({"unavailable": True, "reason": "太暗"}), "vision_unavailable"),
    ],
)
async def test_product_to_model_bad_model_output_degrades_to_deterministic(
    tmp_path, content, expected_code
):
    def handler(request: httpx.Request) -> httpx.Response:
        return _openai_reply(content)

    agent = _openai_agent(handler, tmp_path)
    plugin = ProductToModelPlugin(vision_agent=agent)
    result = await plugin.run(
        PluginRunRequest(
            payload={
                "image_data_url": PROBE_IMAGE_DATA_URL,
                "category": "sofa",
                "width_mm": 2100,
                "depth_mm": 900,
                "height_mm": 780,
                "save_to_library": False,
            }
        ),
        _context(tmp_path, vision_agent_mode="openai_compatible"),
    )

    assert result.status == PluginStatus.COMPLETED
    output = result.output
    assert output["source"] == "parametric-defaults"
    assert output["mode"] == "parametric-approximation"
    assert output["provenance"]["mode"] == "deterministic"
    assert output["provenance"]["mock"] is False
    asset = output["asset"]
    assert asset["mode"] == "parametric-approximation"
    assert asset["material"] == "科技布 · 燕麦"
    assert asset["needs_verification"] is True
    joined = " ".join(result.warnings)
    assert "外接视觉智能体调用失败" in joined
    assert expected_code in joined
    assert "已回退确定性参数化近似" in joined
    assert SECRET_KEY not in json.dumps(result.model_dump(), ensure_ascii=False)


@pytest.mark.asyncio
async def test_product_to_model_auth_failure_degrades_without_retry_or_key_leak(tmp_path):
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(401, text=f"invalid key {SECRET_KEY}")

    async def no_sleep(delay: float) -> None:
        raise AssertionError("401 must not be retried")

    settings = _settings(
        tmp_path,
        vision_agent_mode="openai_compatible",
        vision_agent_base_url=OPENAI_BASE,
        vision_agent_model="qwen-vl-test",
        vision_agent_api_key=SECRET_KEY,
        vision_agent_max_retries=2,
    )
    agent = OpenAICompatibleVisionAgent(
        settings, transport=httpx.MockTransport(handler), sleep=no_sleep
    )
    plugin = ProductToModelPlugin(vision_agent=agent)
    result = await plugin.run(
        PluginRunRequest(
            payload={
                "image_data_url": PROBE_IMAGE_DATA_URL,
                "category": "sofa",
                "width_mm": 2100,
                "depth_mm": 900,
                "height_mm": 780,
                "save_to_library": False,
            }
        ),
        PluginContext(settings=settings, library=UserAssetLibrary(settings.user_asset_path)),
    )

    assert result.status == PluginStatus.COMPLETED
    assert result.output["source"] == "parametric-defaults"
    assert result.output["mode"] == "parametric-approximation"
    assert len(calls) == 1
    dumped = json.dumps(result.model_dump(), ensure_ascii=False)
    assert SECRET_KEY not in dumped
    assert "auth_failed" in dumped


@pytest.mark.asyncio
async def test_product_to_model_invalid_image_input_degrades_to_deterministic(tmp_path):
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return _openai_reply(json.dumps(furniture_payload(), ensure_ascii=False))

    agent = _openai_agent(handler, tmp_path)
    plugin = ProductToModelPlugin(vision_agent=agent)
    result = await plugin.run(
        PluginRunRequest(
            payload={
                "image_data_url": "data:image/png;base64,AAAA",
                "category": "sofa",
                "width_mm": 2100,
                "depth_mm": 900,
                "height_mm": 780,
                "save_to_library": False,
            }
        ),
        _context(tmp_path, vision_agent_mode="openai_compatible"),
    )

    assert result.status == PluginStatus.COMPLETED
    assert result.output["source"] == "parametric-defaults"
    assert result.output["mode"] == "parametric-approximation"
    assert result.output["provenance"]["mode"] == "deterministic"
    assert any("图片输入不符合视觉智能体要求" in warning for warning in result.warnings)
    assert calls == []


# ---------------------------------------------------------------------------
# custom furniture API
# ---------------------------------------------------------------------------
_API_FACTORIES = (get_settings, get_agent, get_vision_agent, get_store, get_plugin_registry)


def _clear_api_caches() -> None:
    for factory in _API_FACTORIES:
        factory.cache_clear()


@pytest.mark.asyncio
async def test_custom_furniture_api_uses_vision_agent_and_falls_back_on_failure(
    monkeypatch, tmp_path
):
    monkeypatch.setenv("DESIGN_AGENT_MODE", "mock")
    monkeypatch.setenv("DESIGN_DATABASE_PATH", str(tmp_path / "custom.db"))
    monkeypatch.setenv("DESIGN_USER_ASSET_PATH", str(tmp_path / "user_assets.json"))
    monkeypatch.setenv("DESIGN_UPDATE_MANIFEST_PATH", str(tmp_path / "update.json"))
    for key, value in {
        "DESIGN_VISION_AGENT_MODE": "mock",
        "DESIGN_VISION_AGENT_BASE_URL": "",
        "DESIGN_VISION_AGENT_API_KEY": "",
        "DESIGN_VISION_AGENT_MODEL": "",
        "DESIGN_VISION_AGENT_APP_ID": "",
    }.items():
        monkeypatch.setenv(key, value)
    _clear_api_caches()
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=60
        ) as client:
            created = await client.post(
                "/v1/projects",
                json={"text": "90平方米新房，层高2.8米，封闭厨房，一个卫生间在东侧"},
            )
            assert created.status_code == 201
            project_id = created.json()["spec"]["project_id"]

            files = {"image": ("sofa.png", io.BytesIO(PNG_BYTES), "image/png")}
            data = {
                "width_mm": "2200",
                "depth_mm": "950",
                "height_mm": "780",
                "name": "视觉定制沙发",
            }
            response = await client.post(
                f"/v1/projects/{project_id}/furniture/custom", data=data, files=files
            )
            assert response.status_code == 201, response.text
            record = response.json()
            assert record["name"] == "视觉定制沙发"
            assert record["category"] == "sofa"
            params = record["params"]
            assert params["extraction_source"] == "vision:mock"
            assert params["primary_color_hex"] == "#9a9488"
            assert params["vision_provenance"]["mode"] == "mock"
            assert params["vision_provenance"]["model"] == "mock-vision-agent-v1"
            assert params["vision_provenance"]["telemetry"]["image_sha256"] == PNG_SHA256
            assert "外接视觉智能体识别" in params["notes"]
            assert record["extraction"]["style_label"] == "现代简约布艺沙发（Mock）"

            # When the configured vision agent fails, the API falls back to the
            # deterministic heuristic and records the heuristic source.
            def unauthorized(request: httpx.Request) -> httpx.Response:
                return httpx.Response(401, text=f"invalid key {SECRET_KEY}")

            failing_settings = _settings(
                tmp_path,
                vision_agent_mode="openai_compatible",
                vision_agent_base_url=OPENAI_BASE,
                vision_agent_model="qwen-vl-test",
                vision_agent_api_key=SECRET_KEY,
            )
            failing_agent = OpenAICompatibleVisionAgent(
                failing_settings, transport=httpx.MockTransport(unauthorized)
            )
            app.dependency_overrides[get_vision_agent] = lambda: failing_agent
            second_project = await client.post(
                "/v1/projects",
                json={"text": "90平方米新房，层高2.8米，封闭厨房，一个卫生间在东侧"},
            )
            assert second_project.status_code == 201
            second_project_id = second_project.json()["spec"]["project_id"]
            files2 = {"image": ("sofa2.png", io.BytesIO(PNG_BYTES), "image/png")}
            data2 = {
                "width_mm": "2200",
                "depth_mm": "950",
                "height_mm": "780",
                "name": "降级沙发",
            }
            fallback = await client.post(
                f"/v1/projects/{second_project_id}/furniture/custom", data=data2, files=files2
            )
            assert fallback.status_code == 201, fallback.text
            fallback_record = fallback.json()
            assert fallback_record["params"]["extraction_source"] == "heuristic"
            assert "确定性启发式" in fallback_record["params"]["notes"]
            assert fallback_record["category"] == "sofa"
            assert "vision_provenance" not in fallback_record["params"]
            assert SECRET_KEY not in fallback.text
    finally:
        app.dependency_overrides.pop(get_vision_agent, None)
        _clear_api_caches()
