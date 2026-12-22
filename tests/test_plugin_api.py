from __future__ import annotations

import httpx
import pytest

from residential_design.api import (
    app,
    get_plugin_registry,
    get_agent,
    get_settings,
    get_store,
)


@pytest.mark.asyncio
async def test_plugin_api_end_to_end(monkeypatch, tmp_path):
    monkeypatch.setenv("DESIGN_AGENT_MODE", "mock")
    monkeypatch.setenv("DESIGN_DATABASE_PATH", str(tmp_path / "app.db"))
    monkeypatch.setenv("DESIGN_USER_ASSET_PATH", str(tmp_path / "user_assets.json"))
    monkeypatch.setenv("DESIGN_UPDATE_MANIFEST_PATH", str(tmp_path / "update.json"))
    for factory in (
        get_settings,
        get_agent,
        get_store,
        get_plugin_registry,
    ):
        factory.cache_clear()
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            plugins = await client.get("/v1/plugins")
            assert plugins.status_code == 200
            manifests = plugins.json()
            assert len(manifests) == 6
            assert {item["id"] for item in manifests} == {
                "brand-sourcing",
                "capture-to-asset",
                "licensed-asset-provider",
                "plan-from-description",
                "plan-from-image",
                "product-to-model",
            }

            missing = await client.post(
                "/v1/plugins/plan-from-description/run",
                json={"payload": {"text": "90 平方米"}},
            )
            assert missing.status_code == 200
            assert missing.json()["status"] == "needs_input"
            assert len(missing.json()["questions"]) == 5

            complete = await client.post(
                "/v1/plugins/plan-from-description/run",
                json={
                    "payload": {
                        "text": (
                            "90 平方米，朝南，入户在西侧，水管在东侧，"
                            "配电箱在玄关，燃气在厨房"
                        )
                    }
                },
            )
            assert complete.status_code == 200
            body = complete.json()
            assert body["status"] == "completed"
            assert len(body["output"]["options"]) == 3
            assert body["output"]["plan"]["orientation"] == "south"

            licenses = await client.get("/v1/licenses/summary")
            assert licenses.status_code == 200
            assert licenses.json()["total"] >= 45

            remote = await client.get("/v1/assets/remote")
            assert remote.status_code == 200
            assert remote.json()["total"] == 3

            added = await client.post(
                "/v1/library/assets",
                json={
                    "id": "user_test",
                    "name": "测试柜",
                    "category": "cabinet",
                    "width_mm": 1200,
                    "depth_mm": 400,
                    "height_mm": 1800,
                    "license": "User-Provided-1.0",
                },
            )
            assert added.status_code == 200, added.text
            assert added.json()["asset"]["id"] == "user_test"

            listed = await client.get("/v1/library/assets")
            assert listed.status_code == 200
            assert listed.json()["total"] == 1

            deleted = await client.delete("/v1/library/assets/user_test")
            assert deleted.status_code == 200
            assert deleted.json()["deleted"] is True

            update = await client.get(
                "/v1/system/update", params={"current": "0.0.0", "platform": "web"}
            )
            assert update.status_code == 200
            assert update.json()["latest"]
            assert update.json()["update_available"] is False
    finally:
        for factory in (
            get_settings,
            get_agent,
            get_store,
            get_plugin_registry,
        ):
            factory.cache_clear()
