"""Tests for the independent external vision-agent adapters (v0.4.0).

All network traffic is simulated with ``httpx.MockTransport``; no real
credential or external endpoint is ever contacted.
"""
from __future__ import annotations

import base64
import hashlib
import json

import httpx
import pytest
from pydantic import ValidationError

from residential_design.api import (
    app,
    get_agent,
    get_plugin_registry,
    get_settings,
    get_store,
    get_vision_agent,
)
from residential_design.config import AgentConfigurationError, Settings, load_settings
from residential_design.vision import (
    PROBE_IMAGE_DATA_URL,
    DisabledVisionAgent,
    FurnitureVisionResult,
    ImagePlanExtraction,
    MockVisionAgent,
    OpenAICompatibleVisionAgent,
    ExternalVisionAgent,
    VisionAgentError,
    VisionAuthError,
    VisionConfigurationError,
    VisionImageTooLargeError,
    VisionInputError,
    VisionOutputError,
    VisionUnavailableError,
    build_vision_agent,
    current_vision_telemetry,
    parse_json_object_strict,
)

SECRET_KEY = "vision-" + "secret-key-9f3a"
PNG_BYTES = base64.b64decode(PROBE_IMAGE_DATA_URL.split(",", 1)[1])


def make_settings(**overrides) -> Settings:
    base: dict[str, object] = {
        "_env_file": None,
        "vision_agent_mode": "external",
        "vision_agent_base_url": "https://vision.example/api/proxy/api/v1",
        "vision_agent_app_id": "vision-app-001",
        "vision_agent_api_key": SECRET_KEY,
        "vision_agent_model": "qwen-vl-max",
        "vision_agent_label": "测试视觉智能体",
        "vision_agent_user_id": "vision-user",
    }
    base.update(overrides)
    return Settings(**base)


def furniture_payload(**overrides) -> dict:
    payload: dict[str, object] = {
        "category": "sofa",
        "style_label": "现代简约布艺沙发",
        "material": "棉麻布艺",
        "upholstery": "fabric",
        "primary_color_hex": "#A9A193",
        "secondary_color_hex": "#5D4A3C",
        "cushion_count": 3,
        "arm_style": "square",
        "leg_style": "wood",
        "confidence": 0.88,
        "dimension_confidence": 0.72,
        "notes": "三人位布艺沙发，低扶手。",
        "warnings": [],
    }
    payload.update(overrides)
    return payload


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


def fake_sleep():
    delays: list[float] = []

    async def _sleep(delay: float) -> None:
        delays.append(delay)

    return delays, _sleep


def external_agent(handler, **settings_overrides) -> ExternalVisionAgent:
    delays, sleep = fake_sleep()
    agent = ExternalVisionAgent(
        make_settings(**settings_overrides),
        transport=httpx.MockTransport(handler),
        sleep=sleep,
    )
    agent.test_delays = delays  # type: ignore[attr-defined]
    return agent


def external_ok_handler(answers: list[str], envelopes: list[dict], calls: list[httpx.Request]):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        assert request.headers["Apikey"] == SECRET_KEY
        if request.url.path.endswith("/create_conversation"):
            return httpx.Response(
                200, json={"Conversation": {"AppConversationID": "conv-vision-1"}}
            )
        assert request.url.path.endswith("/chat_query_v2")
        body = json.loads(request.content)
        assert body["ResponseMode"] == "blocking"
        assert body["AppConversationID"] == "conv-vision-1"
        assert body["UserID"] == "vision-user"
        envelopes.append(json.loads(body["Query"]))
        return httpx.Response(
            200,
            json={
                "answer": answers.pop(0),
                "app_version": "v2.0.0",
                "total_tokens": 123,
                "input_tokens": 100,
                "output_tokens": 23,
                "latency": 1.5,
                "task_id": "task-v1",
            },
        )

    return handler


# ---------------------------------------------------------------------------
# configuration
# ---------------------------------------------------------------------------
def test_default_vision_mode_is_disabled_and_needs_no_credentials(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for name in (
        "DESIGN_VISION_AGENT_MODE",
        "DESIGN_VISION_AGENT_BASE_URL",
        "DESIGN_VISION_AGENT_API_KEY",
        "DESIGN_VISION_AGENT_MODEL",
        "DESIGN_VISION_AGENT_APP_ID",
        "DESIGN_VISION_AGENT_ALLOW_IMAGE_URLS",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DESIGN_AGENT_MODE", "mock")

    settings = load_settings()

    assert settings.vision_agent_mode == "disabled"
    assert settings.vision_agent_base_url is None
    assert settings.vision_agent_api_key is None
    assert settings.vision_agent_model is None
    assert settings.vision_agent_app_id is None
    assert settings.vision_agent_label == "住宅设计视觉智能体"
    assert settings.vision_agent_timeout_seconds == 60.0
    assert settings.vision_agent_max_retries == 1
    assert settings.vision_agent_max_image_bytes == 4_194_304
    assert settings.vision_agent_verify_tls is True
    assert settings.vision_agent_allow_image_urls is False

    agent = build_vision_agent(settings)
    assert isinstance(agent, DisabledVisionAgent)
    status = agent.status()
    assert status.mode == "disabled"
    assert status.enabled is False
    assert status.available is False
    assert status.vision_available is False
    assert status.credentials_configured is False
    assert status.api_key_configured is False
    assert status.base_url is None
    assert status.app_id is None
    assert status.model is None
    assert status.error is None
    assert status.max_image_bytes == 4_194_304
    assert status.image_url_input_enabled is False


def test_openai_compatible_connector_ships_no_default_endpoint_or_key():
    settings = Settings(
        _env_file=None,
        vision_agent_mode="openai_compatible",
        vision_agent_base_url=None,
        vision_agent_api_key=None,
        vision_agent_model=None,
        vision_agent_app_id=None,
    )

    assert settings.vision_agent_base_url is None
    assert settings.vision_agent_api_key is None
    assert settings.vision_agent_model is None
    agent = build_vision_agent(settings)
    assert isinstance(agent, OpenAICompatibleVisionAgent)
    assert agent.available is False
    assert agent.credentials_configured is False
    assert agent.base_url is None
    assert agent.config_error is not None
    assert "BASE_URL" in agent.config_error
    assert "MODEL" in agent.config_error


def test_vision_agent_is_independent_from_text_agent_credentials():
    settings = make_settings(
        semantic_agent_app_id="text-app-999",
        semantic_agent_api_key="text-key-should-not-be-used",
        semantic_agent_base_url="https://text.example/api",
        vision_agent_app_id="vision-app-001",
        vision_agent_api_key=SECRET_KEY,
    )
    agent = build_vision_agent(settings)

    assert isinstance(agent, ExternalVisionAgent)
    assert agent.app_id == "vision-app-001"
    assert agent.source == "external-vision-agent:vision-app-001"
    assert agent.available is True
    assert agent.credentials_configured is True
    assert agent.api_key_configured is True
    assert agent.verify_tls is True
    assert agent._api_key == SECRET_KEY
    assert "text-key-should-not-be-used" not in agent._secret_values()
    status = agent.status()
    assert status.enabled is True
    assert status.available is True
    assert status.vision_available is True
    assert status.base_url == "https://vision.example/api/proxy/api/v1"
    assert status.app_id == "vision-app-001"
    assert status.model == "qwen-vl-max"
    assert status.label == "测试视觉智能体"
    assert status.error is None


def test_external_vision_missing_or_invalid_config_is_reported_not_raised():
    missing = build_vision_agent(
        Settings(
            _env_file=None,
            vision_agent_mode="external",
            vision_agent_base_url=None,
            vision_agent_api_key="",
            vision_agent_app_id=None,
            vision_agent_model=None,
        )
    )
    assert isinstance(missing, ExternalVisionAgent)
    assert missing.available is False
    assert missing.credentials_configured is False
    assert missing.config_error is not None
    assert "APP_ID" in missing.config_error
    assert "API_KEY" in missing.config_error
    # Base URL falls back to the public External OpenAPI base only for external mode.
    assert missing.base_url == "https://agent-platform.example.com/api/proxy/api/v1"

    invalid = build_vision_agent(
        make_settings(vision_agent_base_url="https://user:pass@vision.example/api?token=abc")
    )
    assert invalid.available is False
    assert invalid.config_error is not None
    assert "内嵌凭据" in invalid.config_error
    assert "pass" not in (invalid.base_url or "")
    assert "token" not in (invalid.base_url or "")


def test_mock_and_openai_compatible_modes_availability():
    mock = build_vision_agent(Settings(_env_file=None, vision_agent_mode="mock"))
    assert isinstance(mock, MockVisionAgent)
    assert mock.available is True
    assert mock.credentials_configured is True
    assert mock.source == "mock-vision-agent"
    assert mock.model == "mock-vision-agent-v1"

    openai = build_vision_agent(
        Settings(
            _env_file=None,
            vision_agent_mode="openai_compatible",
            vision_agent_base_url="https://vlm.example/v1/",
            vision_agent_model="qwen2.5-vl-72b",
        )
    )
    assert isinstance(openai, OpenAICompatibleVisionAgent)
    assert openai.available is True
    assert openai.credentials_configured is True
    assert openai.api_key_configured is False
    assert openai.source == "openai-compatible-vision:qwen2.5-vl-72b"
    assert openai.base_url == "https://vlm.example/v1"
    assert openai._endpoint() == "https://vlm.example/v1/chat/completions"


def test_load_settings_rejects_placeholder_vision_key(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DESIGN_AGENT_MODE", "mock")
    monkeypatch.setenv("DESIGN_VISION_AGENT_MODE", "external")
    monkeypatch.setenv("DESIGN_VISION_AGENT_API_KEY", "replace-me")

    with pytest.raises(AgentConfigurationError, match="DESIGN_VISION_AGENT_API_KEY"):
        load_settings()

    monkeypatch.setenv("DESIGN_VISION_AGENT_MODE", "disabled")
    settings = load_settings()
    assert settings.vision_agent_mode == "disabled"


# ---------------------------------------------------------------------------
# disabled / mock behaviour
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_disabled_agent_never_touches_network_and_probe_reports_disabled():
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        raise AssertionError("disabled vision agent must not perform network calls")

    settings = Settings(_env_file=None, vision_agent_mode="disabled")
    agent = build_vision_agent(settings, transport=httpx.MockTransport(handler))
    assert isinstance(agent, DisabledVisionAgent)

    with pytest.raises(VisionConfigurationError) as plan_exc:
        await agent.analyze_plan_image(PROBE_IMAGE_DATA_URL)
    assert plan_exc.value.code == "not_configured"
    assert "未启用" in str(plan_exc.value)

    with pytest.raises(VisionConfigurationError):
        await agent.analyze_furniture_image(
            PROBE_IMAGE_DATA_URL, width_mm=2200, depth_mm=950, height_mm=780
        )

    probe = await agent.probe()
    assert probe.ok is False
    assert probe.mode == "disabled"
    assert probe.error_code == "disabled"
    assert probe.error is not None and "未启用" in probe.error
    assert probe.latency_ms == 0
    assert probe.model is None
    assert calls == []


@pytest.mark.asyncio
async def test_mock_agent_returns_schema_valid_structures_and_never_claims_real_vision():
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        raise AssertionError("mock vision agent must not perform network calls")

    agent = build_vision_agent(
        Settings(_env_file=None, vision_agent_mode="mock"),
        transport=httpx.MockTransport(handler),
    )
    plan = await agent.analyze_plan_image(PROBE_IMAGE_DATA_URL)
    furniture = await agent.analyze_furniture_image(
        PROBE_IMAGE_DATA_URL, width_mm=2200, depth_mm=950, height_mm=780
    )
    probe = await agent.probe()

    assert isinstance(plan, ImagePlanExtraction)
    assert len(plan.rooms) == 5
    assert plan.scale_known is False
    assert plan.total_width_mm is None
    assert any("MockVisionAgent" in note for note in plan.notes)
    assert isinstance(furniture, FurnitureVisionResult)
    assert furniture.category == "sofa"
    assert "MockVisionAgent" in furniture.notes
    assert furniture.confidence < 0.8
    assert probe.ok is True
    assert probe.mode == "mock"
    assert probe.model == "mock-vision-agent-v1"
    assert probe.source == "mock-vision-agent"
    assert calls == []


@pytest.mark.asyncio
async def test_mock_agent_still_rejects_local_paths():
    agent = build_vision_agent(Settings(_env_file=None, vision_agent_mode="mock"))
    with pytest.raises(VisionInputError):
        await agent.analyze_plan_image("C:\\Users\\public\\floorplan.png")
    with pytest.raises(VisionInputError):
        await agent.analyze_plan_image("file:///etc/passwd")


# ---------------------------------------------------------------------------
# External protocol
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_external_vision_request_structure_auth_and_plan_result():
    envelopes: list[dict] = []
    calls: list[httpx.Request] = []
    handler = external_ok_handler(
        [json.dumps(plan_payload(), ensure_ascii=False)], envelopes, calls
    )
    agent = external_agent(handler)

    result = await agent.analyze_plan_image(PROBE_IMAGE_DATA_URL)

    assert isinstance(result, ImagePlanExtraction)
    assert [room.name for room in result.rooms] == ["客厅", "主卧"]
    assert result.openings[0].type == "entry"
    assert result.total_width_mm == 10800
    assert result.total_depth_mm == 7200
    assert result.scale_known is True
    assert result.confidence == pytest.approx(0.86)

    assert len(envelopes) == 1
    envelope = envelopes[0]
    assert envelope["contract_version"] == "1.0"
    assert envelope["task"] == "analyze_plan_image"
    assert envelope["schema"]["title"] == "ImagePlanExtraction"
    assert envelope["schema"]["additionalProperties"] is False
    assert envelope["input"]["image_data_url"] == PROBE_IMAGE_DATA_URL
    assert "given_dimensions_mm" not in envelope["input"]
    assert [request.url.path for request in calls] == [
        "/api/proxy/api/v1/create_conversation",
        "/api/proxy/api/v1/chat_query_v2",
    ]
    assert json.loads(calls[0].content) == {"UserID": "vision-user"}
    assert calls[0].headers["Apikey"] == SECRET_KEY
    assert calls[1].headers["Apikey"] == SECRET_KEY
    assert agent.test_delays == []  # type: ignore[attr-defined]

    telemetry = current_vision_telemetry()
    assert telemetry["mode"] == "external"
    assert telemetry["source"] == "external-vision-agent:vision-app-001"
    assert telemetry["model"] == "qwen-vl-max"
    assert telemetry["task"] == "analyze_plan_image"
    assert telemetry["total_tokens"] == 123
    assert telemetry["input_tokens"] == 100
    assert telemetry["output_tokens"] == 23
    assert telemetry["app_version"] == "v2.0.0"
    assert telemetry["task_id"] == "task-v1"
    assert telemetry["image_bytes"] == len(PNG_BYTES)
    assert telemetry["image_sha256"] == hashlib.sha256(PNG_BYTES).hexdigest()
    assert telemetry["attempts"] == 1


@pytest.mark.asyncio
async def test_external_vision_furniture_result_and_given_dimensions():
    envelopes: list[dict] = []
    calls: list[httpx.Request] = []
    handler = external_ok_handler(
        [json.dumps(furniture_payload(), ensure_ascii=False)], envelopes, calls
    )
    agent = external_agent(handler)

    result = await agent.analyze_furniture_image(
        PROBE_IMAGE_DATA_URL, width_mm=2200, depth_mm=950, height_mm=780
    )

    assert isinstance(result, FurnitureVisionResult)
    assert result.category == "sofa"
    assert result.primary_color_hex == "#a9a193"
    assert result.secondary_color_hex == "#5d4a3c"
    assert result.material == "棉麻布艺"
    assert result.dimension_confidence == pytest.approx(0.72)
    assert result.to_furniture_extraction(source_label="测试").category == "sofa"

    envelope = envelopes[0]
    assert envelope["task"] == "analyze_furniture_image"
    assert envelope["schema"]["title"] == "FurnitureVisionResult"
    assert envelope["schema"]["additionalProperties"] is False
    assert envelope["input"]["given_dimensions_mm"] == {
        "width_mm": 2200,
        "depth_mm": 950,
        "height_mm": 780,
    }
    assert envelope["input"]["image_data_url"] == PROBE_IMAGE_DATA_URL
    assert current_vision_telemetry()["task"] == "analyze_furniture_image"


@pytest.mark.asyncio
async def test_external_vision_unavailable_envelope_is_explicit():
    envelopes: list[dict] = []
    calls: list[httpx.Request] = []
    handler = external_ok_handler(
        [json.dumps({"unavailable": True, "reason": "图片太模糊，无法识别"})],
        envelopes,
        calls,
    )
    agent = external_agent(handler)

    with pytest.raises(VisionUnavailableError) as exc:
        await agent.analyze_plan_image(PROBE_IMAGE_DATA_URL)
    assert exc.value.code == "vision_unavailable"
    assert "图片太模糊" in str(exc.value)


# ---------------------------------------------------------------------------
# OpenAI-compatible protocol
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_openai_compatible_request_structure_auth_and_result():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert str(request.url) == "https://vlm.example/v1/chat/completions"
        assert request.headers["Authorization"] == f"Bearer {SECRET_KEY}"
        assert request.headers["Content-Type"] == "application/json"
        body = json.loads(request.content)
        assert body["model"] == "qwen2.5-vl-72b"
        assert body["temperature"] == 0
        assert body["max_tokens"] == 1500
        assert body["stream"] is False
        assert [message["role"] for message in body["messages"]] == ["system", "user"]
        parts = body["messages"][1]["content"]
        assert [part["type"] for part in parts] == ["text", "image_url"]
        assert parts[1]["image_url"]["url"] == PROBE_IMAGE_DATA_URL
        assert "analyze_furniture_image" in parts[0]["text"]
        assert "FurnitureVisionResult" in parts[0]["text"]
        assert "given_dimensions_mm" in parts[0]["text"]
        assert "unavailable" in parts[0]["text"]
        content = "```json\n" + json.dumps(furniture_payload(), ensure_ascii=False) + "\n```"
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-vision-1",
                "model": "qwen2.5-vl-72b-actual",
                "choices": [
                    {"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
                ],
                "usage": {"prompt_tokens": 500, "completion_tokens": 80, "total_tokens": 580},
            },
        )

    settings = Settings(
        _env_file=None,
        vision_agent_mode="openai_compatible",
        vision_agent_base_url="https://vlm.example/v1/",
        vision_agent_model="qwen2.5-vl-72b",
        vision_agent_api_key=SECRET_KEY,
        vision_agent_label="外部视觉端点",
    )
    delays, sleep = fake_sleep()
    agent = OpenAICompatibleVisionAgent(
        settings, transport=httpx.MockTransport(handler), sleep=sleep
    )

    result = await agent.analyze_furniture_image(
        PROBE_IMAGE_DATA_URL, width_mm=2200, depth_mm=950, height_mm=780
    )

    assert result.category == "sofa"
    assert len(requests) == 1
    assert delays == []
    telemetry = current_vision_telemetry()
    assert telemetry["mode"] == "openai_compatible"
    assert telemetry["source"] == "openai-compatible-vision:qwen2.5-vl-72b"
    assert telemetry["model"] == "qwen2.5-vl-72b-actual"
    assert telemetry["total_tokens"] == 580
    assert telemetry["input_tokens"] == 500
    assert telemetry["output_tokens"] == 80
    assert telemetry["task_id"] == "chatcmpl-vision-1"
    assert telemetry["task"] == "analyze_furniture_image"
    assert telemetry["image_sha256"] == hashlib.sha256(PNG_BYTES).hexdigest()


@pytest.mark.asyncio
async def test_openai_compatible_keyless_endpoint_omits_authorization_header():
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["authorization"] = request.headers.get("authorization")
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(plan_payload(), ensure_ascii=False)
                        },
                        "finish_reason": "stop",
                    }
                ]
            },
        )

    settings = Settings(
        _env_file=None,
        vision_agent_mode="openai_compatible",
        vision_agent_base_url="https://vlm.example/v1/chat/completions",
        vision_agent_model="local-vlm",
    )
    agent = OpenAICompatibleVisionAgent(settings, transport=httpx.MockTransport(handler))
    result = await agent.analyze_plan_image(PROBE_IMAGE_DATA_URL)

    assert isinstance(result, ImagePlanExtraction)
    assert seen["authorization"] is None
    assert agent.api_key_configured is False


# ---------------------------------------------------------------------------
# strict output validation
# ---------------------------------------------------------------------------
def test_parse_json_object_strict_rejects_prose_and_non_objects():
    assert parse_json_object_strict('```json\n{"ok": true}\n```') == {"ok": True}
    assert parse_json_object_strict('  {"a": 1}  ') == {"a": 1}
    for text in ("这不是 JSON", '好的，结果是 {"a": 1}', '{"a": 1} 多余文字', "{", "```json\n{\"a\":1}"):
        with pytest.raises(VisionOutputError) as exc:
            parse_json_object_strict(text)
        assert exc.value.code == "invalid_output"
    with pytest.raises(VisionOutputError, match="必须是对象"):
        parse_json_object_strict("[1, 2, 3]")
    with pytest.raises(VisionOutputError, match="空文本"):
        parse_json_object_strict("   ")


@pytest.mark.asyncio
async def test_malformed_json_from_model_fails_with_output_error():
    envelopes: list[dict] = []
    calls: list[httpx.Request] = []
    handler = external_ok_handler(["好的，这是识别结果：客厅很大。"], envelopes, calls)
    agent = external_agent(handler)

    with pytest.raises(VisionOutputError) as exc:
        await agent.analyze_plan_image(PROBE_IMAGE_DATA_URL)
    assert exc.value.code == "invalid_output"
    assert "畸形 JSON" in str(exc.value)


@pytest.mark.asyncio
async def test_schema_violating_model_output_fails_explicitly():
    bad_plan = plan_payload(rooms=[{"name": "客厅", "x": 0.8, "y": 0.0, "w": 0.4, "d": 0.5}])
    envelopes: list[dict] = []
    calls: list[httpx.Request] = []
    handler = external_ok_handler(
        [json.dumps(bad_plan, ensure_ascii=False)], envelopes, calls
    )
    agent = external_agent(handler)

    with pytest.raises(VisionOutputError) as exc:
        await agent.analyze_plan_image(PROBE_IMAGE_DATA_URL)
    assert exc.value.code == "invalid_output"
    assert "ImagePlanExtraction schema" in str(exc.value)


@pytest.mark.asyncio
async def test_openai_compatible_truncated_or_empty_content_fails():
    responses = iter(
        [
            {"choices": [{"message": {"content": '{"rooms": ['}, "finish_reason": "length"}]},
            {"choices": [{"message": {"content": "   "}, "finish_reason": "stop"}]},
            {"choices": []},
            {"unexpected": True},
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=next(responses))

    settings = Settings(
        _env_file=None,
        vision_agent_mode="openai_compatible",
        vision_agent_base_url="https://vlm.example/v1",
        vision_agent_model="local-vlm",
    )
    agent = OpenAICompatibleVisionAgent(settings, transport=httpx.MockTransport(handler))
    for _ in range(4):
        with pytest.raises(VisionOutputError) as exc:
            await agent.analyze_plan_image(PROBE_IMAGE_DATA_URL)
        assert exc.value.code == "invalid_output"


@pytest.mark.parametrize(
    "payload",
    [
        plan_payload(rooms=[]),
        plan_payload(rooms=[{"name": "客厅", "x": 0.8, "y": 0.0, "w": 0.4, "d": 0.5}]),
        plan_payload(rooms=[{"name": "客厅", "x": -0.1, "y": 0.0, "w": 0.4, "d": 0.5}]),
        plan_payload(rooms=[{"name": "   ", "x": 0.0, "y": 0.0, "w": 0.4, "d": 0.5}]),
        plan_payload(rooms=[{"name": "客厅", "x": 0.0, "y": 0.0, "w": 0.0, "d": 0.5}]),
        plan_payload(openings=[{"type": "gate", "side": "south", "offset": 0.1, "width": 0.2}]),
        plan_payload(openings=[{"type": "door", "side": "up", "offset": 0.1, "width": 0.2}]),
        plan_payload(openings=[{"type": "door", "side": "south", "offset": 0.9, "width": 0.2}]),
        plan_payload(scale_known=True, total_width_mm=None),
        plan_payload(scale_known=True, total_depth_mm=None),
        plan_payload(scale_known=False, total_width_mm=10800, total_depth_mm=7200),
        plan_payload(total_width_mm=50),
        plan_payload(confidence=1.2),
        plan_payload(confidence=-0.1),
        plan_payload(scale_known="yes"),
        plan_payload(notes=["x" * 201]),
        {**plan_payload(), "provider": "extra-field"},
    ],
)
def test_image_plan_extraction_schema_is_strict(payload):
    with pytest.raises(ValidationError):
        ImagePlanExtraction.model_validate(payload)


@pytest.mark.parametrize(
    "overrides",
    [
        {"confidence": 1.1},
        {"confidence": -0.01},
        {"dimension_confidence": 2.0},
        {"category": "spaceship"},
        {"upholstery": "plastic"},
        {"primary_color_hex": "red"},
        {"secondary_color_hex": "#12345"},
        {"cushion_count": 5},
        {"cushion_count": 0},
        {"arm_style": "curved"},
        {"leg_style": "stone"},
        {"style_label": "   "},
        {"material": ""},
        {"material": "   "},
        {"notes": "x" * 401},
        {"warnings": ["w"] * 9},
        {"category": "sofa", "provider": "extra-field"},
    ],
)
def test_furniture_vision_result_schema_is_strict(overrides):
    with pytest.raises(ValidationError):
        FurnitureVisionResult.model_validate(furniture_payload(**overrides))


def test_furniture_vision_result_maps_only_supported_categories():
    assert FurnitureVisionResult.model_validate(
        furniture_payload(category="armchair")
    ).to_furniture_extraction().category == "chair"
    assert FurnitureVisionResult.model_validate(
        furniture_payload(category="lamp")
    ).to_furniture_extraction().category == "table_lamp"
    assert FurnitureVisionResult.model_validate(
        furniture_payload(category="wardrobe")
    ).to_furniture_extraction().category == "cabinet"
    assert (
        FurnitureVisionResult.model_validate(
            furniture_payload(category="fridge")
        ).to_furniture_extraction()
        is None
    )
    extraction = FurnitureVisionResult.model_validate(
        furniture_payload(notes="y" * 400)
    ).to_furniture_extraction(source_label="模型A")
    assert len(extraction.notes) == 400
    assert extraction.notes.startswith("外接视觉智能体识别（模型A）：")


# ---------------------------------------------------------------------------
# image input safety
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_image",
    [
        "",
        "C:\\Users\\public\\floorplan.png",
        "/etc/passwd",
        "file:///etc/passwd",
        "ftp://images.example/plan.png",
        "data:image/svg+xml;base64,PHN2Zy8+",
        "data:image/gif;base64,R0lGODlhAQABAAAAACw=",
        "data:text/plain;base64,aGVsbG8=",
        "data:image/png;base64,not-base64!!",
        "data:image/png;base64,AAAA",
        "data:image/png;base64," + base64.b64encode(b"not a png at all").decode("ascii"),
        "data:image/jpeg;base64," + base64.b64encode(PNG_BYTES).decode("ascii"),
        "data:image/webp;base64," + base64.b64encode(b"RIFF\x00\x00\x00\x00NOPE").decode("ascii"),
        "https://images.example/plan.png",
    ],
)
async def test_image_input_rejects_paths_wrong_types_and_uncontrolled_urls(bad_image):
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(500, json={"error": "should not be called"})

    agent = external_agent(handler)
    with pytest.raises(VisionInputError) as exc:
        await agent.analyze_plan_image(bad_image)
    assert exc.value.code == "invalid_input"
    assert calls == []


@pytest.mark.asyncio
async def test_oversized_image_is_rejected_before_any_network_call():
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(500, json={"error": "should not be called"})

    agent = external_agent(handler, vision_agent_max_image_bytes=1024)
    oversized = b"\x89PNG\r\n\x1a\n" + b"\x00" * 2048
    data_url = "data:image/png;base64," + base64.b64encode(oversized).decode("ascii")

    with pytest.raises(VisionImageTooLargeError) as exc:
        await agent.analyze_plan_image(data_url)
    assert exc.value.code == "image_too_large"
    assert calls == []

    # A small image passes the same guard and reaches the (mocked) upstream.
    envelopes: list[dict] = []
    ok_handler = external_ok_handler(
        [json.dumps(plan_payload(), ensure_ascii=False)], envelopes, calls
    )
    ok_agent = external_agent(ok_handler, vision_agent_max_image_bytes=1024)
    result = await ok_agent.analyze_plan_image(PROBE_IMAGE_DATA_URL)
    assert isinstance(result, ImagePlanExtraction)
    assert len(envelopes) == 1


@pytest.mark.asyncio
async def test_controlled_public_image_url_is_fetched_and_reencoded(monkeypatch):
    validated: list[str] = []

    def fake_validate(url: str) -> str:
        validated.append(url)
        return url

    monkeypatch.setattr("residential_design.vision.validate_public_http_url", fake_validate)
    envelopes: list[dict] = []
    calls: list[httpx.Request] = []
    ok_handler = external_ok_handler(
        [json.dumps(plan_payload(), ensure_ascii=False), json.dumps(plan_payload(), ensure_ascii=False)],
        envelopes,
        calls,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            calls.append(request)
            if request.url.path == "/plan.png":
                return httpx.Response(200, content=PNG_BYTES, headers={"content-type": "image/png"})
            if request.url.path == "/redirect.png":
                return httpx.Response(302, headers={"location": "http://127.0.0.1/secret.png"})
            if request.url.path == "/page.html":
                return httpx.Response(200, content=b"<html></html>", headers={"content-type": "text/html"})
            if request.url.path == "/huge.png":
                return httpx.Response(
                    200,
                    content=b"\x89PNG\r\n\x1a\n" + b"\x00" * 4096,
                    headers={"content-type": "image/png"},
                )
            return httpx.Response(404)
        return ok_handler(request)

    agent = external_agent(
        handler, vision_agent_allow_image_urls=True, vision_agent_max_image_bytes=1024
    )
    result = await agent.analyze_plan_image("https://images.example/plan.png")

    assert isinstance(result, ImagePlanExtraction)
    assert validated == ["https://images.example/plan.png"]
    assert envelopes[0]["input"]["image_data_url"] == PROBE_IMAGE_DATA_URL
    assert any(request.method == "GET" for request in calls)

    with pytest.raises(VisionInputError, match="HTTP 302"):
        await agent.analyze_plan_image("https://images.example/redirect.png")
    with pytest.raises(VisionInputError, match="Content-Type"):
        await agent.analyze_plan_image("https://images.example/page.html")
    with pytest.raises(VisionImageTooLargeError):
        await agent.analyze_plan_image("https://images.example/huge.png")


@pytest.mark.asyncio
async def test_private_and_non_http_image_urls_are_rejected_by_ssrf_guard():
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(500)

    agent = external_agent(handler, vision_agent_allow_image_urls=True)
    for url in (
        "http://127.0.0.1:8000/plan.png",
        "http://10.0.0.5/plan.png",
        "http://169.254.169.254/latest/meta-data/",
        "http://localhost/plan.png",
        "https://user:pass@images.example/plan.png",
        "gopher://127.0.0.1:6379/_INFO",
    ):
        with pytest.raises(VisionInputError) as exc:
            await agent.analyze_plan_image(url)
        assert exc.value.code == "invalid_input"
    assert calls == []


# ---------------------------------------------------------------------------
# retry / auth / redaction
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
@pytest.mark.parametrize("status", [401, 403])
async def test_auth_failures_are_not_retried_and_never_leak_the_key(status):
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(status, json={"error": f"invalid Apikey: {SECRET_KEY}"})

    agent = external_agent(handler, vision_agent_max_retries=3)

    with pytest.raises(VisionAuthError) as exc:
        await agent.analyze_plan_image(PROBE_IMAGE_DATA_URL)

    assert exc.value.code == "auth_failed"
    assert "不会重试" in str(exc.value)
    assert SECRET_KEY not in str(exc.value)
    assert len(calls) == 1
    assert agent.test_delays == []  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_non_retryable_client_error_fails_once_without_leaking_key():
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(400, json={"error": f"bad request for {SECRET_KEY}"})

    agent = external_agent(handler, vision_agent_max_retries=2)
    with pytest.raises(VisionAgentError) as exc:
        await agent.analyze_plan_image(PROBE_IMAGE_DATA_URL)
    assert exc.value.code == "upstream_error"
    assert SECRET_KEY not in str(exc.value)
    assert "[REDACTED]" in str(exc.value)
    assert len(calls) == 1
    assert agent.test_delays == []  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_429_and_503_are_retried_then_succeed():
    created: list[int] = []
    envelopes: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/create_conversation"):
            created.append(1)
            if len(created) == 1:
                return httpx.Response(429, headers={"retry-after": "1"}, text="slow down")
            if len(created) == 2:
                return httpx.Response(503, text="upstream unavailable")
            return httpx.Response(200, json={"Conversation": {"AppConversationID": "conv-retry"}})
        body = json.loads(request.content)
        assert body["AppConversationID"] == "conv-retry"
        envelopes.append(json.loads(body["Query"]))
        return httpx.Response(
            200, json={"answer": json.dumps(plan_payload(), ensure_ascii=False)}
        )

    agent = external_agent(handler, vision_agent_max_retries=2)
    result = await agent.analyze_plan_image(PROBE_IMAGE_DATA_URL)

    assert isinstance(result, ImagePlanExtraction)
    assert len(created) == 3
    assert len(envelopes) == 1
    delays = agent.test_delays  # type: ignore[attr-defined]
    assert len(delays) == 2
    assert delays[0] >= 1.0
    assert current_vision_telemetry()["attempts"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "expected_code"),
    [(500, "upstream_error"), (502, "upstream_error"), (503, "upstream_error"), (429, "rate_limited")],
)
async def test_retryable_status_exhaustion_is_bounded_and_redacted(status, expected_code):
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(status, text=f"upstream failure echoing {SECRET_KEY}")

    agent = external_agent(handler, vision_agent_max_retries=1)
    with pytest.raises(VisionAgentError) as exc:
        await agent.analyze_plan_image(PROBE_IMAGE_DATA_URL)

    assert exc.value.code == expected_code
    assert SECRET_KEY not in str(exc.value)
    assert len(calls) == 2
    assert len(agent.test_delays) == 1  # type: ignore[attr-defined]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error_factory", "expected_code"),
    [
        (lambda request: httpx.ConnectError("connection refused", request=request), "network_error"),
        (lambda request: httpx.ReadTimeout("timed out", request=request), "timeout"),
    ],
)
async def test_network_errors_are_retried_and_bounded(error_factory, expected_code):
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        raise error_factory(request)

    agent = external_agent(handler, vision_agent_max_retries=2)
    with pytest.raises(VisionAgentError) as exc:
        await agent.analyze_plan_image(PROBE_IMAGE_DATA_URL)
    assert exc.value.code == expected_code
    assert SECRET_KEY not in str(exc.value)
    assert len(calls) == 3
    assert len(agent.test_delays) == 2  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_network_error_is_retried_then_succeeds():
    created: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/create_conversation"):
            created.append(1)
            if len(created) == 1:
                raise httpx.ConnectError("temporary network glitch", request=request)
            return httpx.Response(200, json={"Conversation": {"AppConversationID": "conv-net"}})
        return httpx.Response(
            200, json={"answer": json.dumps(plan_payload(), ensure_ascii=False)}
        )

    agent = external_agent(handler, vision_agent_max_retries=1)
    result = await agent.analyze_plan_image(PROBE_IMAGE_DATA_URL)
    assert isinstance(result, ImagePlanExtraction)
    assert len(created) == 2
    assert len(agent.test_delays) == 1  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# probe
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_external_probe_success_shape_and_request():
    envelopes: list[dict] = []
    calls: list[httpx.Request] = []
    handler = external_ok_handler(
        [json.dumps({"ok": True, "vision": True})], envelopes, calls
    )
    agent = external_agent(handler)

    result = await agent.probe()

    assert result.ok is True
    assert result.mode == "external"
    assert result.source == "external-vision-agent:vision-app-001"
    assert result.label == "测试视觉智能体"
    assert result.model == "qwen-vl-max"
    assert result.error is None
    assert result.error_code is None
    assert result.app_version == "v2.0.0"
    assert result.latency_ms is not None and result.latency_ms >= 0
    envelope = envelopes[0]
    assert envelope["task"] == "vision_probe"
    assert envelope["schema"]["properties"]["ok"]["type"] == "boolean"
    assert envelope["input"]["image_data_url"] == PROBE_IMAGE_DATA_URL
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_external_probe_failures_are_sanitised():
    calls: list[httpx.Request] = []

    def unauthorized(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(401, json={"error": f"bad Apikey {SECRET_KEY}"})

    agent = external_agent(unauthorized, vision_agent_max_retries=2)
    result = await agent.probe()
    assert result.ok is False
    assert result.mode == "external"
    assert result.error_code == "auth_failed"
    assert result.error is not None
    assert SECRET_KEY not in result.error
    assert len(calls) == 1

    envelopes: list[dict] = []
    unavailable_handler = external_ok_handler(
        [json.dumps({"unavailable": True, "reason": "cannot see image"})], envelopes, calls
    )
    unavailable = await external_agent(unavailable_handler).probe()
    assert unavailable.ok is False
    assert unavailable.error_code == "vision_unavailable"

    envelopes = []
    not_vision_handler = external_ok_handler(
        [json.dumps({"ok": True, "vision": False})], envelopes, calls
    )
    not_vision = await external_agent(not_vision_handler).probe()
    assert not_vision.ok is False
    assert not_vision.error_code == "vision_unavailable"
    assert not_vision.error is not None and "未确认可读图" in not_vision.error


@pytest.mark.asyncio
async def test_unconfigured_probe_reports_not_configured_without_network():
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(500)

    agent = ExternalVisionAgent(
        Settings(_env_file=None, vision_agent_mode="external", vision_agent_api_key=""),
        transport=httpx.MockTransport(handler),
    )
    result = await agent.probe()
    assert result.ok is False
    assert result.error_code == "not_configured"
    assert result.error is not None and "APP_ID" in result.error
    assert calls == []


@pytest.mark.asyncio
async def test_openai_compatible_probe_uses_image_url_part():
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen["parts"] = body["messages"][1]["content"]
        return httpx.Response(
            200,
            json={
                "model": "local-vlm-actual",
                "choices": [
                    {
                        "message": {"content": '{"ok": true, "vision": true}'},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    settings = Settings(
        _env_file=None,
        vision_agent_mode="openai_compatible",
        vision_agent_base_url="https://vlm.example/v1",
        vision_agent_model="local-vlm",
    )
    agent = OpenAICompatibleVisionAgent(settings, transport=httpx.MockTransport(handler))
    result = await agent.probe()

    assert result.ok is True
    assert result.mode == "openai_compatible"
    assert result.model == "local-vlm-actual"
    assert result.source == "openai-compatible-vision:local-vlm"
    parts = seen["parts"]
    assert parts[1]["image_url"]["url"] == PROBE_IMAGE_DATA_URL
    assert "vision_probe" in parts[0]["text"]


# ---------------------------------------------------------------------------
# API: status + probe
# ---------------------------------------------------------------------------
_FACTORIES = (get_settings, get_agent, get_vision_agent, get_store, get_plugin_registry)


def _clear_caches() -> None:
    for factory in _FACTORIES:
        factory.cache_clear()


def _configure_env(monkeypatch, tmp_path, **values: str) -> None:
    monkeypatch.setenv("DESIGN_AGENT_MODE", "mock")
    monkeypatch.setenv("DESIGN_DATABASE_PATH", str(tmp_path / "vision-app.db"))
    monkeypatch.setenv("DESIGN_USER_ASSET_PATH", str(tmp_path / "user_assets.json"))
    monkeypatch.setenv("DESIGN_UPDATE_MANIFEST_PATH", str(tmp_path / "update.json"))
    baseline = {
        "DESIGN_VISION_AGENT_MODE": "disabled",
        "DESIGN_VISION_AGENT_BASE_URL": "",
        "DESIGN_VISION_AGENT_API_KEY": "",
        "DESIGN_VISION_AGENT_MODEL": "",
        "DESIGN_VISION_AGENT_APP_ID": "",
        "DESIGN_VISION_AGENT_USER_ID": "residential-design-backend",
        "DESIGN_VISION_AGENT_ALLOW_IMAGE_URLS": "false",
        "DESIGN_VISION_AGENT_VERIFY_TLS": "true",
        "DESIGN_VISION_AGENT_MAX_RETRIES": "1",
        "DESIGN_VISION_AGENT_TIMEOUT_SECONDS": "60",
    }
    baseline.update(values)
    for key, value in baseline.items():
        monkeypatch.setenv(key, value)
    _clear_caches()


@pytest.mark.asyncio
async def test_api_status_disabled_and_mock_probe(monkeypatch, tmp_path):
    _configure_env(monkeypatch, tmp_path)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            status = await client.get("/v1/system/vision-agent")
            assert status.status_code == 200
            body = status.json()
            assert body == {
                "mode": "disabled",
                "enabled": False,
                "available": False,
                "vision_available": False,
                "label": "住宅设计视觉智能体",
                "model": None,
                "base_url": None,
                "app_id": None,
                "credentials_configured": False,
                "api_key_configured": False,
                "error": None,
                "image_url_input_enabled": False,
                "max_image_bytes": 4194304,
            }

            probe = await client.post("/v1/system/vision-agent/probe")
            assert probe.status_code == 200
            probe_body = probe.json()
            assert probe_body["ok"] is False
            assert probe_body["mode"] == "disabled"
            assert probe_body["error_code"] == "disabled"
            assert probe_body["latency_ms"] == 0
            assert probe_body["model"] is None
            assert "未启用" in probe_body["error"]

            # The existing text-agent endpoint keeps its original contract.
            legacy = await client.get("/v1/system/agent")
            assert legacy.status_code == 200
            assert legacy.json()["mode"] == "mock"
            assert legacy.json()["vision_enabled"] is False

        _configure_env(monkeypatch, tmp_path, DESIGN_VISION_AGENT_MODE="mock")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            status = await client.get("/v1/system/vision-agent")
            assert status.status_code == 200
            body = status.json()
            assert body["mode"] == "mock"
            assert body["enabled"] is True
            assert body["available"] is True
            assert body["vision_available"] is True
            assert body["credentials_configured"] is True
            assert body["api_key_configured"] is False
            assert body["model"] == "mock-vision-agent-v1"
            assert body["label"] == "MockVisionAgent（离线测试替身）"
            assert body["error"] is None

            probe = await client.post("/v1/system/vision-agent/probe")
            assert probe.status_code == 200
            probe_body = probe.json()
            assert probe_body["ok"] is True
            assert probe_body["mode"] == "mock"
            assert probe_body["source"] == "mock-vision-agent"
            assert probe_body["model"] == "mock-vision-agent-v1"
            assert probe_body["error_code"] is None
            assert probe_body["error"] is None
    finally:
        _clear_caches()


@pytest.mark.asyncio
async def test_api_status_never_echoes_vision_key_or_url_credentials(monkeypatch, tmp_path):
    _configure_env(
        monkeypatch,
        tmp_path,
        DESIGN_VISION_AGENT_MODE="external",
        DESIGN_VISION_AGENT_BASE_URL="https://vision.example/api/proxy/api/v1",
        DESIGN_VISION_AGENT_APP_ID="vision-app-77",
        DESIGN_VISION_AGENT_API_KEY=SECRET_KEY,
        DESIGN_VISION_AGENT_MODEL="qwen-vl-max",
        DESIGN_VISION_AGENT_LABEL="外部多模态视觉智能体",
    )
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.get("/v1/system/vision-agent")
            assert response.status_code == 200
            assert SECRET_KEY not in response.text
            body = response.json()
            assert body["mode"] == "external"
            assert body["enabled"] is True
            assert body["available"] is True
            assert body["vision_available"] is True
            assert body["credentials_configured"] is True
            assert body["api_key_configured"] is True
            assert body["app_id"] == "vision-app-77"
            assert body["model"] == "qwen-vl-max"
            assert body["label"] == "外部多模态视觉智能体"
            assert body["base_url"] == "https://vision.example/api/proxy/api/v1"
            assert body["error"] is None
            assert "apikey" not in response.text.lower()

        # An invalid base URL with embedded credentials is reported as an error
        # but the public status still strips userinfo and query from base_url.
        _configure_env(
            monkeypatch,
            tmp_path,
            DESIGN_VISION_AGENT_MODE="external",
            DESIGN_VISION_AGENT_BASE_URL=(
                "https://user:supersecret@vision.example/api?token=QUERY_SECRET"
            ),
            DESIGN_VISION_AGENT_APP_ID="vision-app-77",
            DESIGN_VISION_AGENT_API_KEY=SECRET_KEY,
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.get("/v1/system/vision-agent")
            assert response.status_code == 200
            body = response.json()
            assert body["enabled"] is True
            assert body["available"] is False
            assert body["credentials_configured"] is False
            assert body["error"] is not None and "内嵌凭据" in body["error"]
            assert body["base_url"] == "https://vision.example/api"
            for leaked in (SECRET_KEY, "supersecret", "QUERY_SECRET", "token="):
                assert leaked not in response.text
    finally:
        _clear_caches()


@pytest.mark.asyncio
async def test_api_openai_compatible_unconfigured_status_and_probe(monkeypatch, tmp_path):
    _configure_env(monkeypatch, tmp_path, DESIGN_VISION_AGENT_MODE="openai_compatible")
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            status = await client.get("/v1/system/vision-agent")
            assert status.status_code == 200
            body = status.json()
            assert body["mode"] == "openai_compatible"
            assert body["enabled"] is True
            assert body["available"] is False
            assert body["vision_available"] is False
            assert body["credentials_configured"] is False
            assert body["base_url"] is None
            assert body["model"] is None
            assert body["error"] is not None
            assert "BASE_URL" in body["error"]
            assert "MODEL" in body["error"]

            probe = await client.post("/v1/system/vision-agent/probe")
            assert probe.status_code == 200
            probe_body = probe.json()
            assert probe_body["ok"] is False
            assert probe_body["mode"] == "openai_compatible"
            assert probe_body["error_code"] == "not_configured"
            assert probe_body["error"] is not None
            assert "BASE_URL" in probe_body["error"]
    finally:
        _clear_caches()


@pytest.mark.asyncio
async def test_api_probe_success_and_failure_are_redacted(monkeypatch, tmp_path):
    _configure_env(monkeypatch, tmp_path, DESIGN_VISION_AGENT_MODE="mock")
    try:
        envelopes: list[dict] = []
        calls: list[httpx.Request] = []
        ok_agent = external_agent(
            external_ok_handler([json.dumps({"ok": True, "vision": True})], envelopes, calls)
        )
        app.dependency_overrides[get_vision_agent] = lambda: ok_agent
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            ok_response = await client.post("/v1/system/vision-agent/probe")
            assert ok_response.status_code == 200
            assert SECRET_KEY not in ok_response.text
            ok_body = ok_response.json()
            assert ok_body["ok"] is True
            assert ok_body["mode"] == "external"
            assert ok_body["source"] == "external-vision-agent:vision-app-001"
            assert ok_body["model"] == "qwen-vl-max"
            assert ok_body["app_version"] == "v2.0.0"
            assert ok_body["error_code"] is None
            assert ok_body["error"] is None
            assert isinstance(ok_body["latency_ms"], int)

        def unauthorized(request: httpx.Request) -> httpx.Response:
            calls.append(request)
            return httpx.Response(401, text=f"denied for key {SECRET_KEY}")

        failed_agent = external_agent(unauthorized, vision_agent_max_retries=2)
        app.dependency_overrides[get_vision_agent] = lambda: failed_agent
        before_failed_probe = len(calls)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            failed = await client.post("/v1/system/vision-agent/probe")
            assert failed.status_code == 200
            assert SECRET_KEY not in failed.text
            failed_body = failed.json()
            assert failed_body["ok"] is False
            assert failed_body["error_code"] == "auth_failed"
            assert failed_body["error"] is not None
            assert "鉴权失败" in failed_body["error"]
            assert isinstance(failed_body["latency_ms"], int)
            # 401 is never retried: exactly one upstream attempt for the failed probe.
            assert len(calls) - before_failed_probe == 1
    finally:
        app.dependency_overrides.pop(get_vision_agent, None)
        _clear_caches()
