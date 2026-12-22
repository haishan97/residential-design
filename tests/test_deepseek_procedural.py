from __future__ import annotations

import base64
import io
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image
from pydantic import SecretStr

from residential_design.api import app, get_agent, get_plugin_registry, get_settings, get_store
from residential_design.blender import find_blender_executable
from residential_design.config import Settings
from residential_design.plugins.base import PluginContext, PluginRunRequest, PluginStatus
from residential_design.plugins.builtin import capture_to_asset
from residential_design.plugins.builtin.capture_to_asset import CaptureToAssetPlugin
from residential_design.plugins.library import UserAssetLibrary
from residential_design.procedural_modeling import (
    DeepSeekProceduralModeler,
    ProceduralModelError,
    estimate_deepseek_cost_cny,
    generate_deepseek_procedural_asset,
    normalize_design,
)

TEST_KEY = "deepseek-test-key-not-real-123456"


def jpeg_data_url(color: tuple[int, int, int] = (140, 125, 110)) -> str:
    image = Image.new("RGB", (96, 72), color)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def raw_design() -> dict[str, Any]:
    return {
        "category": "sofa",
        "style": "现代简约",
        "material": "布艺 + 深色木脚",
        "primary_color": "#8a7f72",
        "summary": "米灰色布艺三人沙发，直扶手，低矮造型",
        "confidence": 0.76,
        "parts": [
            {"name": "base", "shape": "rounded_box", "center": [0.5, 0.5, 0.18], "size": [0.88, 0.86, 0.28], "color": "#8a7f72", "roughness": 0.88, "bevel": 0.22},
            {"name": "seat_left", "shape": "cushion", "center": [0.32, 0.52, 0.36], "size": [0.38, 0.72, 0.16], "color": "#9a8f82", "roughness": 0.9, "bevel": 0.4},
            {"name": "seat_right", "shape": "cushion", "center": [0.68, 0.52, 0.36], "size": [0.38, 0.72, 0.16], "color": "#9a8f82", "roughness": 0.9, "bevel": 0.4},
            {"name": "back", "shape": "cushion", "center": [0.5, 0.88, 0.62], "size": [0.84, 0.16, 0.55], "color": "#8a7f72", "roughness": 0.9, "bevel": 0.4},
            {"name": "arm_left", "shape": "rounded_box", "center": [0.08, 0.5, 0.5], "size": [0.12, 0.9, 0.5], "color": "#7f7468", "roughness": 0.88, "bevel": 0.3},
            {"name": "arm_right", "shape": "rounded_box", "center": [0.92, 0.5, 0.5], "size": [0.12, 0.9, 0.5], "color": "#7f7468", "roughness": 0.88, "bevel": 0.3},
            {"name": "leg1", "shape": "cylinder", "center": [0.1, 0.12, 0.04], "size": [0.04, 0.04, 0.08], "color": "#3b2a20", "roughness": 0.5},
            {"name": "leg2", "shape": "cylinder", "center": [0.9, 0.12, 0.04], "size": [0.04, 0.04, 0.08], "color": "#3b2a20", "roughness": 0.5},
            {"name": "leg3", "shape": "cylinder", "center": [0.1, 0.88, 0.04], "size": [0.04, 0.04, 0.08], "color": "#3b2a20", "roughness": 0.5},
            {"name": "leg4", "shape": "cylinder", "center": [0.9, 0.88, 0.04], "size": [0.04, 0.04, 0.08], "color": "#3b2a20", "roughness": 0.5},
        ],
    }


def deepseek_response(design: dict[str, Any], *, fenced: bool = False) -> dict[str, Any]:
    content = json.dumps(design, ensure_ascii=False)
    if fenced:
        content = "```json\n" + content + "\n```"
    return {
        "id": "chatcmpl-test",
        "choices": [
            {"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
        ],
        "usage": {
            "prompt_tokens": 1200,
            "completion_tokens": 650,
            "total_tokens": 1850,
            "prompt_cache_hit_tokens": 0,
            "prompt_cache_miss_tokens": 1200,
        },
    }


def deepseek_settings(tmp_path: Path) -> Settings:
    return Settings(
        agent_mode="mock",
        user_asset_path=tmp_path / "user_assets.json",
        procedural_model_root=tmp_path / "procedural_models",
        deepseek_api_key=SecretStr(TEST_KEY),
        deepseek_base_url="https://api.deepseek.test/v1",
        deepseek_model="deepseek-flash",
        deepseek_thinking="disabled",
        deepseek_timeout_seconds=10,
        procedural_render_timeout_seconds=90,
    )


def test_normalize_design_clamps_values_and_aliases_shapes() -> None:
    raw = {
        "category": "chair",
        "primary_color": "#ABC",
        "confidence": 3,
        "parts": [
            {"shape": "Sphere", "center": [2, -1, 0.5], "size": [0, 2, 0.1], "color": "red"},
            {"shape": "leg", "center": [0.5, 0.5, 0.1], "size": [0.1, 0.1, 0.2], "color": "#123456"},
        ]
        + [{"shape": "box", "center": [0.5, 0.5, 0.5], "size": [0.1, 0.1, 0.1]} for _ in range(40)],
    }
    design = normalize_design(
        raw, name="椅子", category_hint="chair", width_mm=600, depth_mm=600, height_mm=900
    )
    assert len(design["parts"]) == 32
    first = design["parts"][0]
    assert first["shape"] == "ellipsoid"
    assert first["center"] == [1.0, 0.0, 0.5]
    assert first["size"][0] == 0.005 and first["size"][1] == 1.0
    assert first["color"] == "#aabbcc"
    assert design["parts"][1]["shape"] == "cylinder"
    assert design["confidence"] == 1.0
    assert design["primary_color"] == "#aabbcc"


def test_cost_estimate_peak_and_idle() -> None:
    usage = {
        "prompt_tokens": 1000,
        "completion_tokens": 500,
        "prompt_cache_hit_tokens": 400,
        "prompt_cache_miss_tokens": 600,
    }
    peak = datetime(2026, 12, 22, 2, 0, tzinfo=UTC)   # Tuesday 10:00 Beijing
    idle = datetime(2026, 12, 22, 15, 0, tzinfo=UTC)  # Tuesday 23:00 Beijing
    assert estimate_deepseek_cost_cny(usage, peak) == pytest.approx(0.005216)
    assert estimate_deepseek_cost_cny(usage, idle) == pytest.approx(0.002608)


@pytest.mark.asyncio
async def test_deepseek_request_shape_and_auth_error_redaction() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json=deepseek_response(raw_design(), fenced=True))

    settings = deepseek_settings(Path("tmp") / "unused-deepseek")
    modeler = DeepSeekProceduralModeler(settings, transport=httpx.MockTransport(handler))
    photos = [jpeg_data_url((120 + i * 10, 100, 90)) for i in range(3)]
    result = await modeler.design(
        photos=photos,
        name="布艺三人沙发",
        brief="米灰色，直扶手，深色木脚",
        width_mm=2200,
        depth_mm=950,
        height_mm=800,
        category_hint="sofa",
    )
    assert captured["url"] == "https://api.deepseek.test/v1/chat/completions"
    assert captured["auth"] == f"Bearer {TEST_KEY}"
    body = captured["body"]
    assert body["model"] == "deepseek-flash"
    assert body["response_format"] == {"type": "json_object"}
    assert body["thinking"] == {"type": "disabled"}
    assert body["messages"][0]["role"] == "system"
    user_content = body["messages"][1]["content"]
    assert user_content[0]["type"] == "text"
    assert "2200 mm" in user_content[0]["text"]
    assert [block["type"] for block in user_content[1:]] == ["image_url", "image_url", "image_url"]
    assert user_content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert result["design"]["parts"][0]["shape"] == "rounded_box"
    assert result["usage"]["total_tokens"] == 1850
    assert result["estimated_cost_cny"] > 0

    def unauthorized(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": f"bad key {TEST_KEY}"}})

    failing = DeepSeekProceduralModeler(settings, transport=httpx.MockTransport(unauthorized))
    with pytest.raises(ProceduralModelError) as excinfo:
        await failing.design(
            photos=photos, name="沙发", brief="", width_mm=2200, depth_mm=950, height_mm=800
        )
    assert "鉴权失败" in str(excinfo.value)
    assert TEST_KEY not in str(excinfo.value)


@pytest.mark.asyncio
async def test_capture_plugin_uses_deepseek_branch_when_configured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: dict[str, Any] = {}

    async def fake_generate(settings, library, **kwargs):
        calls.update(kwargs)
        return {
            "asset": {"id": "user_deepseek_test", "name": kwargs["name"], "mode": "llm-procedural"},
            "saved_to_library": True,
            "warnings": ["近似模型"],
            "usage": {"total_tokens": 1850},
            "estimated_cost_cny": 0.003,
        }

    monkeypatch.setattr(capture_to_asset, "generate_deepseek_procedural_asset", fake_generate)
    settings = deepseek_settings(tmp_path)
    context = PluginContext(settings=settings, library=UserAssetLibrary(settings.user_asset_path))
    result = await CaptureToAssetPlugin().run(
        PluginRunRequest(
            payload={
                "photos": [jpeg_data_url(), jpeg_data_url((150, 130, 110)), jpeg_data_url((100, 90, 80))],
                "name": "布艺三人沙发",
                "brief": "米灰色，直扶手，深色木脚",
                "width_mm": 2200,
                "depth_mm": 950,
                "height_mm": 800,
            }
        ),
        context,
    )
    assert result.status == PluginStatus.COMPLETED
    assert result.output["mode"] == "llm-procedural"
    assert result.provider == "deepseek"
    assert result.output["asset"]["id"] == "user_deepseek_test"
    assert calls["brief"] == "米灰色，直扶手，深色木脚"
    assert calls["width_mm"] == 2200 and calls["depth_mm"] == 950 and calls["height_mm"] == 800
    assert len(calls["photos"]) == 3


@pytest.mark.asyncio
async def test_capture_plugin_deepseek_failure_does_not_fall_back_to_fake_asset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def failing_generate(settings, library, **kwargs):
        raise ProceduralModelError("DeepSeek 鉴权失败，请检查 DESIGN_DEEPSEEK_API_KEY。")

    monkeypatch.setattr(capture_to_asset, "generate_deepseek_procedural_asset", failing_generate)
    settings = deepseek_settings(tmp_path)
    context = PluginContext(settings=settings, library=UserAssetLibrary(settings.user_asset_path))
    result = await CaptureToAssetPlugin().run(
        PluginRunRequest(payload={"photos": [jpeg_data_url()] * 3, "name": "沙发"}),
        context,
    )
    assert result.status == PluginStatus.FAILED
    assert result.output["mode"] == "llm-procedural"
    assert "鉴权失败" in result.output["error"]
    assert not settings.user_asset_path.exists()


BLENDER_AVAILABLE = find_blender_executable(Settings(agent_mode="mock")) is not None


@pytest.mark.asyncio
@pytest.mark.skipif(not BLENDER_AVAILABLE, reason="Blender is not installed on this machine")
async def test_deepseek_generate_real_blender_asset_and_api_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=deepseek_response(raw_design()))

    settings = deepseek_settings(tmp_path)
    library = UserAssetLibrary(settings.user_asset_path)
    photos = [jpeg_data_url((120 + i * 12, 100 + i * 5, 90)) for i in range(3)]
    outcome = await generate_deepseek_procedural_asset(
        settings,
        library,
        photos=photos,
        name="布艺三人沙发",
        brief="米灰色，直扶手，深色木脚，整体低矮简约",
        width_mm=2200,
        depth_mm=950,
        height_mm=800,
        category_hint="sofa",
        transport=httpx.MockTransport(handler),
    )
    assert outcome["saved_to_library"] is True
    asset = outcome["asset"]
    assert asset["mode"] == "llm-procedural"
    assert asset["type"] == "llm-procedural"
    assert asset["category"] == "sofa"
    assert asset["needs_verification"] is True
    assert asset["license"] == "User-Provided-1.0"
    assert asset["commercial_use"] is False and asset["redistributable"] is False
    assert asset["width_mm"] == 2200 and asset["depth_mm"] == 950 and asset["height_mm"] == 800
    assert any("非真实" in warning or "不是真实" in warning for warning in outcome["warnings"])
    spec = asset["spec"]
    assert spec["kind"] == "llm-procedural"
    assert spec["deepseek_api_used"] is True
    assert spec["provider"] == "deepseek" and spec["model"] == "deepseek-flash"
    assert spec["glb_url"] == f"/v1/library/assets/{asset['id']}/model"
    assert spec["usage"]["total_tokens"] == 1850
    assert spec["estimated_cost_cny"] > 0
    assert spec["triangle_count"] > 0
    assert spec["part_count"] == 10
    assert spec["measured_dimensions_mm"] == pytest.approx([2200.0, 950.0, 800.0], abs=1.0)
    assert asset["thumbnail_data_url"].startswith("data:image/jpeg;base64,")
    preview_bytes = base64.b64decode(asset["thumbnail_data_url"].split(",", 1)[1])
    with Image.open(io.BytesIO(preview_bytes)) as preview:
        assert preview.format == "JPEG" and preview.width > 100
    model_path = settings.procedural_model_root / spec["model_file"]
    assert model_path.is_file()
    model_bytes = model_path.read_bytes()
    assert model_bytes[:4] == b"glTF"
    assert spec["model_sha256"] and spec["model_bytes"] == len(model_bytes)
    design_path = settings.procedural_model_root / spec["design_file"]
    sidecar = json.loads(design_path.read_text(encoding="utf-8"))
    assert sidecar["model"] == "deepseek-flash" and len(sidecar["design"]["parts"]) == 10
    saved = await library.get(asset["id"])
    assert saved is not None and saved["mode"] == "llm-procedural"

    # The generated GLB and audit record are served through the existing API app.
    monkeypatch.setenv("DESIGN_AGENT_MODE", "mock")
    monkeypatch.setenv("DESIGN_DATABASE_PATH", str(tmp_path / "api.db"))
    monkeypatch.setenv("DESIGN_USER_ASSET_PATH", str(settings.user_asset_path))
    monkeypatch.setenv("DESIGN_PROCEDURAL_MODEL_ROOT", str(settings.procedural_model_root))
    monkeypatch.setenv("DESIGN_UPDATE_MANIFEST_PATH", str(tmp_path / "update.json"))
    for factory in (get_settings, get_agent, get_store, get_plugin_registry):
        factory.cache_clear()
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            download = await client.get(spec["glb_url"])
            assert download.status_code == 200
            assert download.headers["content-type"] == "model/gltf-binary"
            assert download.content == model_bytes
            design = await client.get(f"/v1/library/assets/{asset['id']}/design")
            assert design.status_code == 200
            assert design.json()["design"]["primary_color"] == "#8a7f72"
            missing = await client.get("/v1/library/assets/user_missing/model")
            assert missing.status_code == 404

            # Runtime procedural approximations are exposed to the WebGL
            # workbench with catalog bindings and a lightweight manifest.
            manifest_response = await client.get("/v1/assets/procedural")
            assert manifest_response.status_code == 200
            manifest = manifest_response.json()
            assert manifest["total"] == 1
            entry = manifest["assets"][0]
            assert entry["asset_id"] == asset["id"]
            assert entry["kind"] == "llm-procedural" and entry["approximate"] is True
            assert entry["provider"] == "deepseek" and entry["model"] == "deepseek-flash"
            assert entry["deepseek_api_used"] is True
            assert entry["needs_verification"] is True
            assert entry["bind_catalog_ids"] == ["sofa_3seat_modern"]
            assert entry["model_url"] == spec["glb_url"]
            assert entry["preview_url"] == f"/v1/library/assets/{asset['id']}/preview"
            assert entry["width_mm"] == 2200 and entry["depth_mm"] == 950 and entry["height_mm"] == 800
            assert "thumbnail_data_url" not in entry
            preview = await client.get(entry["preview_url"])
            assert preview.status_code == 200
            assert preview.headers["content-type"] == "image/jpeg"
            assert preview.content[:2] == b"\xff\xd8"
            missing_preview = await client.get("/v1/library/assets/user_missing/preview")
            assert missing_preview.status_code == 404
    finally:
        for factory in (get_settings, get_agent, get_store, get_plugin_registry):
            factory.cache_clear()
