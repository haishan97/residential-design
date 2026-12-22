from __future__ import annotations

import json

import httpx
import pytest

from residential_design.agents import (
    AgentError,
    MockSemanticAgent,
    ExternalAgentClient,
    build_semantic_agent,
    current_agent_telemetry,
    current_agent_usage,
    deterministic_object_intents,
    heuristic_furniture_extraction,
)
from residential_design.config import Settings
from residential_design.models import IntentResult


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


def test_deterministic_remove_command_sets_remove_action():
    intents = deterministic_object_intents("删除客厅茶几")
    table = next(item for item in intents if item.category == "table")
    assert table.parameters["action"] == "remove"
    assert table.room_name == "客厅"


def test_deterministic_three_seat_sofa_uses_three_seat_catalog():
    intents = deterministic_object_intents("客厅增加一个三人沙发")
    sofa = next(item for item in intents if item.category == "sofa")
    assert sofa.parameters["catalog_id"] == "sofa_3seat_modern"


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


def make_client(handler, **overrides):
    settings = Settings(
        _env_file=None,
        semantic_agent_base_url="https://agent.example/api/proxy/api/v1",
        semantic_agent_app_id="app-test-001",
        semantic_agent_api_key="test-key",
        semantic_agent_label="住宅设计语义服务智能体",
    )
    return ExternalAgentClient(settings, transport=httpx.MockTransport(handler), **overrides)


def test_build_semantic_agent_selects_mock_or_external():
    mock = build_semantic_agent(Settings(_env_file=None, agent_mode="mock"))
    assert isinstance(mock, MockSemanticAgent)

    real = build_semantic_agent(
        Settings(
            _env_file=None,
            semantic_agent_app_id="app-test-001",
            semantic_agent_api_key="test-key",
        )
    )
    assert isinstance(real, ExternalAgentClient)
    assert real.source == "external-agent:app-test-001"


@pytest.mark.asyncio
async def test_external_agent_protocol_extract_intent_and_provenance():
    seen: dict[str, object] = {"create": 0, "chat": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Apikey"] == "test-key"
        body = json.loads(request.content)
        if request.url.path.endswith("/create_conversation"):
            seen["create"] += 1
            assert body == {"UserID": "residential-design-backend"}
            return httpx.Response(200, json={"Conversation": {"AppConversationID": f"conv-{seen['create']}"}})
        if request.url.path.endswith("/chat_query_v2"):
            seen["chat"] += 1
            assert body["ResponseMode"] == "blocking"
            assert body["AppConversationID"] == f"conv-{seen['chat']}"
            assert body["UserID"] == "residential-design-backend"
            envelope = json.loads(body["Query"])
            seen["envelope"] = envelope
            assert envelope["contract_version"] == "1.0"
            assert envelope["task"] == "extract_intent"
            assert envelope["schema"]["title"] == "IntentResult"
            assert envelope["input"]["text"] == "90到100平方米，放冰箱"
            answer = "```json\n" + json.dumps(intent_payload(), ensure_ascii=False) + "\n```"
            return httpx.Response(
                200,
                json={
                    "answer": answer,
                    "total_tokens": 321,
                    "input_tokens": 300,
                    "output_tokens": 21,
                    "latency": 1.25,
                    "app_version": "v1.2.3",
                    "task_id": "task-001",
                },
            )
        raise AssertionError(f"unexpected path {request.url.path}")

    client = make_client(handler)
    result = await client.extract("90到100平方米，放冰箱")

    assert isinstance(result, IntentResult)
    assert result.project_context.floor_height_mm == 2800
    # Deterministic parser still contributes concrete scene commands.
    assert any(item.category == "refrigerator" for item in result.object_intents)
    assert seen["create"] == 1 and seen["chat"] == 1
    assert current_agent_usage("x", "y") == (
        "external-agent:app-test-001",
        "住宅设计语义服务智能体@v1.2.3",
    )
    telemetry = current_agent_telemetry()
    assert telemetry["total_tokens"] == 321
    assert telemetry["app_version"] == "v1.2.3"
    assert telemetry["task"] == "extract_intent"


@pytest.mark.asyncio
async def test_external_agent_uses_fresh_conversation_for_each_task():
    created: list[str] = []
    replies = iter(
        [
            json.dumps(intent_payload(), ensure_ascii=False),
            json.dumps({"reply": "已收到，正在按确定性规则核对。"}, ensure_ascii=False),
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/create_conversation"):
            conversation = f"conv-{len(created) + 1}"
            created.append(conversation)
            return httpx.Response(200, json={"Conversation": {"AppConversationID": conversation}})
        body = json.loads(request.content)
        assert body["AppConversationID"] == created[-1]
        return httpx.Response(200, json={"answer": next(replies), "app_version": "v1.0.0"})

    client = make_client(handler)
    await client.extract("90平方米")
    reply = await client.compose_reply("你好", {"spec_version": 1})

    assert created == ["conv-1", "conv-2"]
    assert reply == "已收到，正在按确定性规则核对。"


@pytest.mark.asyncio
async def test_external_agent_rejects_invalid_json_and_schema_violations():
    answers = iter(["这不是 JSON", json.dumps({"project_context": {"area_min_m2": "很大"}})])

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/create_conversation"):
            return httpx.Response(200, json={"Conversation": {"AppConversationID": "conv-x"}})
        return httpx.Response(200, json={"answer": next(answers), "app_version": "v1.0.0"})

    client = make_client(handler)
    with pytest.raises(AgentError, match="JSON"):
        await client.extract("90平方米")
    with pytest.raises(AgentError, match="IntentResult schema"):
        await client.extract("90平方米")


@pytest.mark.asyncio
async def test_external_agent_reply_requires_non_empty_reply_field():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/create_conversation"):
            return httpx.Response(200, json={"Conversation": {"AppConversationID": "conv-x"}})
        return httpx.Response(200, json={"answer": json.dumps({"reply": ""}), "app_version": "v1.0.0"})

    client = make_client(handler)
    with pytest.raises(AgentError, match="reply"):
        await client.compose_reply("你好", {})


@pytest.mark.asyncio
async def test_compose_reply_accepts_plain_text_and_recovers_unescaped_newlines():
    answers = iter(
        [
            "这是智能体直接返回的自然语言回复。",
            '{"reply":"第一行\n第二行，含 \\"引号\\"。"}',
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/create_conversation"):
            return httpx.Response(200, json={"Conversation": {"AppConversationID": "conv-r"}})
        return httpx.Response(200, json={"answer": next(answers), "app_version": "v1.0.1"})

    client = make_client(handler)
    assert await client.compose_reply("你好", {}) == "这是智能体直接返回的自然语言回复。"
    recovered = await client.compose_reply("你好", {})
    assert "第一行\n第二行" in recovered
    assert '"引号"' in recovered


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


@pytest.mark.asyncio
async def test_cad_layers_use_external_text_agent_and_vision_falls_back_deterministically():
    tasks: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/create_conversation"):
            return httpx.Response(200, json={"Conversation": {"AppConversationID": "conv-cad"}})
        envelope = json.loads(json.loads(request.content)["Query"])
        tasks.append(envelope["task"])
        assert envelope["task"] == "analyze_cad_layers"
        assert envelope["input"]["manifest"]["layers"][0]["name"] == "A-WALL"
        return httpx.Response(
            200,
            json={
                "answer": json.dumps(
                    {
                        "drawing_summary": "住宅平面图",
                        "layer_mappings": [
                            {
                                "layer_name": "A-WALL",
                                "category": "wall",
                                "confidence": 0.99,
                                "reason": "图层名明确",
                            },
                            {
                                "layer_name": "NOT-IN-MANIFEST",
                                "category": "wall",
                                "confidence": 0.5,
                                "reason": "清单外",
                            },
                        ],
                        "detected_room_names": ["客厅"],
                        "warnings": [],
                    },
                    ensure_ascii=False,
                ),
                "app_version": "v1.0.0",
            },
        )

    client = make_client(handler)
    result = await client.analyze_cad(cad_manifest(), ["data:image/png;base64,AA=="])

    assert tasks == ["analyze_cad_layers"]
    assert [mapping.layer_name for mapping in result.layer_mappings] == ["A-WALL"]
    assert result.recommended_candidate_id == "view_1"
    assert result.drawing_summary == "住宅平面图"
    assert any("清单外图层" in warning for warning in result.warnings)
    assert any("候选图像请求不可用" in warning for warning in result.warnings)


@pytest.mark.asyncio
async def test_furniture_vision_disabled_returns_heuristic_without_network_calls():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(500, json={"error": "should not be called"})

    client = make_client(handler)
    extraction = await client.analyze_furniture_image(
        "data:image/png;base64,AA==", width_mm=2200, depth_mm=950, height_mm=850
    )

    assert calls["n"] == 0
    assert extraction.category == "sofa"
    assert "确定性启发式" in extraction.notes
    assert heuristic_furniture_extraction(800, 800, 1800).category == "cabinet"


@pytest.mark.asyncio
async def test_furniture_vision_enabled_reports_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/create_conversation"):
            return httpx.Response(200, json={"Conversation": {"AppConversationID": "conv-v"}})
        return httpx.Response(
            200,
            json={"answer": json.dumps({"unavailable": True, "reason": "vision_unavailable"})},
        )

    client = make_client(handler, vision_enabled=True)
    with pytest.raises(AgentError, match="vision_unavailable"):
        await client.analyze_furniture_image(
            "data:image/png;base64,AA==", width_mm=2200, depth_mm=950, height_mm=850
        )
