import json

import httpx
import pytest
from pydantic import SecretStr

from residential_design.config import ProviderConnection, Settings
from residential_design.models import IntentResult
from residential_design.providers import (
    FailoverIntentProvider,
    IntentProvider,
    ModelProviderError,
    OpenAICompatibleProvider,
    deterministic_object_intents,
)


def test_deterministic_scene_commands_extract_entry_and_furniture_move():
    intents = deterministic_object_intents("增加1100x2200入户大门，把客厅沙发向右移动500毫米并旋转90度，再增加一盏台灯")
    by_category = {item.category: item for item in intents}

    assert by_category["entry_door"].parameters["width_mm"] == 1100
    assert by_category["entry_door"].parameters["height_mm"] == 2200
    assert by_category["sofa"].parameters == {
        "action": "move",
        "dx_mm": 500,
        "rotation_deg": 90,
        "room_name": "客厅",
    }
    assert by_category["table_lamp"].parameters["action"] == "add"


def test_deterministic_case_furniture_dimensions_select_catalog_substitute():
    intent = deterministic_object_intents(
        "在客厅增加2800×1120×580沙发，在餐厅增加2500×1000×750餐桌"
    )
    by_category = {item.category: item for item in intent}

    assert by_category["sofa"].parameters["catalog_id"] == "sofa_case_modular_2800"
    assert by_category["sofa"].parameters["width_mm"] == 2800
    assert by_category["table"].parameters == {
        "action": "add",
        "room_name": "餐厅",
        "width_mm": 2500,
        "depth_mm": 1000,
        "height_mm": 750,
        "catalog_id": "dining_table_case_8",
    }


def intent_payload():
    return {
        "project_context": {
            "area_min_m2": 90,
            "area_max_m2": 100,
            "floor_height_mm": 2800,
            "structure_type": "frame",
            "building_condition": "new",
            "kitchen_type": "closed",
            "bathroom_count": 1,
            "bathroom_locations": ["东侧"],
        },
        "object_intents": [],
        "explicit_preferences": [],
        "unresolved_phrases": [],
        "provenance": [],
    }


@pytest.mark.asyncio
async def test_responses_protocol_and_output_parsing():
    async def handler(request: httpx.Request):
        assert request.url.path == "/v1/responses"
        assert request.headers["Authorization"] == "Bearer test-key"
        body = json.loads(request.content)
        assert body["model"] == "glm-test"
        return httpx.Response(
            200,
            json={
                "output": [
                    {
                        "content": [
                            {"type": "output_text", "text": json.dumps(intent_payload())}
                        ]
                    }
                ]
            },
        )

    settings = Settings(provider_mode="environment", intent_model="glm-test")
    connection = ProviderConnection(
        source="test",
        base_url="https://gateway.example/v1",
        api_key=SecretStr("test-key"),
        wire_api="responses",
    )
    provider = OpenAICompatibleProvider(
        settings, connection, transport=httpx.MockTransport(handler)
    )

    result = await provider.extract("90 到 100 平方米")

    assert isinstance(result, IntentResult)
    assert result.project_context.floor_height_mm == 2800


@pytest.mark.asyncio
async def test_chat_vision_uses_chat_content_types():
    class ReviewResult(IntentResult):
        pass

    async def handler(request: httpx.Request):
        assert request.url.path == "/v1/chat/completions"
        body = json.loads(request.content)
        content = body["messages"][1]["content"]
        assert content[0]["type"] == "image_url"
        assert content[-1]["type"] == "text"
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": json.dumps(intent_payload())}}
                ]
            },
        )

    settings = Settings(provider_mode="environment")
    connection = ProviderConnection(
        source="test",
        base_url="https://gateway.example/v1",
        api_key=SecretStr("test-key"),
        wire_api="chat_completions",
    )
    provider = OpenAICompatibleProvider(
        settings, connection, transport=httpx.MockTransport(handler)
    )

    result = await provider.invoke_json(
        model="vision-test",
        system="review",
        user="inspect",
        result_type=ReviewResult,
        image_data_urls=["data:image/png;base64,AA=="],
    )

    assert isinstance(result, ReviewResult)


@pytest.mark.asyncio
async def test_anthropic_protocol_does_not_duplicate_v1():
    async def handler(request: httpx.Request):
        assert request.url.path == "/v1/messages"
        assert request.headers["x-api-key"] == "test-key"
        assert request.headers["anthropic-version"] == "2023-06-01"
        body = json.loads(request.content)
        assert body["model"] == "glm-test"
        return httpx.Response(
            200,
            json={
                "content": [
                    {"type": "text", "text": json.dumps(intent_payload())}
                ]
            },
        )

    settings = Settings(intent_model="glm-test")
    connection = ProviderConnection(
        source="zcode:test",
        base_url="https://ai.example",
        api_key=SecretStr("test-key"),
        wire_api="anthropic_messages",
    )
    provider = OpenAICompatibleProvider(
        settings,
        connection,
        default_model="glm-test",
        transport=httpx.MockTransport(handler),
    )

    result = await provider.extract("测试")

    assert result.project_context.floor_height_mm == 2800


@pytest.mark.asyncio
async def test_intent_failover_records_actual_source_and_model():
    class StubProvider(IntentProvider):
        def __init__(self, result=None, error=None):
            self.result = result
            self.error = error

        async def extract(self, text: str) -> IntentResult:
            if self.error:
                raise self.error
            return self.result

        async def probe(self, model: str) -> str:
            return "ok"

    fallback_result = IntentResult()
    provider = FailoverIntentProvider(
        StubProvider(error=ModelProviderError("primary unavailable")),
        StubProvider(result=fallback_result),
        primary_source="zcode:ahei",
        fallback_source="ccswitch:ahei",
        primary_model="glm-5.3",
        fallback_model="gpt-5.6-sol",
    )

    result = await provider.extract("测试")

    assert result is fallback_result
    from residential_design.providers import current_provider_usage

    assert current_provider_usage("unknown", "unknown") == ("ccswitch:ahei", "gpt-5.6-sol")


def cad_manifest():
    return {
        "source": {"filename": "plan.dwg", "dxf_version": "AC1032"},
        "candidates": [
            {"id": "view_1", "width_mm": 9000, "height_mm": 7000},
            {"id": "view_2", "width_mm": 12000, "height_mm": 9000},
        ],
        "layers": [
            {"name": "A-WALL", "entity_count": 20, "entity_types": {"LINE": 20}},
            {"name": "0", "entity_count": 5, "entity_types": {"LINE": 5}},
        ],
        "blocks": [
            {"name": "DOOR", "insert_count": 4, "definition_entity_count": 3}
        ],
        "text_samples": ["客厅"],
    }


def response_output(payload):
    return {
        "output": [
            {"content": [{"type": "output_text", "text": json.dumps(payload)}]}
        ]
    }


@pytest.mark.asyncio
async def test_cad_analysis_splits_text_and_single_image_requests():
    requests = []

    async def handler(request: httpx.Request):
        body = json.loads(request.content)
        requests.append(body)
        content = body["input"][1]["content"]
        if isinstance(content, list):
            assert sum(item["type"] == "input_image" for item in content) == 1
            return httpx.Response(
                200,
                json=response_output(
                    {
                        "recommended_candidate_id": "view_2",
                        "confidence": 0.91,
                        "reason": "完整住宅平面",
                        "warnings": [],
                    }
                ),
            )
        return httpx.Response(
            200,
            json=response_output(
                {
                    "drawing_summary": "住宅平面",
                    "layer_mappings": [
                        {
                            "layer_name": "A-WALL",
                            "category": "wall",
                            "confidence": 0.99,
                            "reason": "图层名明确",
                        }
                    ],
                    "detected_room_names": ["客厅"],
                    "warnings": [],
                }
            ),
        )

    settings = Settings(provider_mode="environment", intent_model="gpt-5.6-sol")
    connection = ProviderConnection(
        source="test",
        base_url="https://gateway.example/v1",
        api_key=SecretStr("test-key"),
        wire_api="responses",
    )
    provider = OpenAICompatibleProvider(
        settings, connection, max_retries=0, transport=httpx.MockTransport(handler)
    )

    result = await provider.analyze_cad(
        cad_manifest(), ["data:image/png;base64,AA=="]
    )

    assert len(requests) == 2
    assert result.recommended_candidate_id == "view_2"
    assert result.layer_mappings[0].layer_name == "A-WALL"
    assert not any("请求失败" in warning for warning in result.warnings)


@pytest.mark.asyncio
async def test_cad_analysis_keeps_text_result_when_vision_request_fails():
    async def handler(request: httpx.Request):
        body = json.loads(request.content)
        content = body["input"][1]["content"]
        if isinstance(content, list):
            return httpx.Response(500, text="vision unavailable")
        return httpx.Response(
            200,
            json=response_output(
                {
                    "drawing_summary": "住宅平面",
                    "layer_mappings": [],
                    "detected_room_names": [],
                    "warnings": [],
                }
            ),
        )

    settings = Settings(provider_mode="environment", intent_model="gpt-5.6-sol")
    connection = ProviderConnection(
        source="test",
        base_url="https://gateway.example/v1",
        api_key=SecretStr("test-key"),
        wire_api="responses",
    )
    provider = OpenAICompatibleProvider(
        settings, connection, max_retries=0, transport=httpx.MockTransport(handler)
    )

    result = await provider.analyze_cad(
        cad_manifest(), ["data:image/png;base64,AA=="]
    )

    assert result.recommended_candidate_id == "view_1"
    assert result.drawing_summary == "住宅平面"
    assert any("候选图像请求失败" in warning for warning in result.warnings)
