from __future__ import annotations

import json

import httpx
import pytest

from residential_design.api import app


@pytest.mark.asyncio
async def test_plugin_workbench_shell_and_pwa_assets():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        page = await client.get("/plugins")
        assert page.status_code == 200
        assert "插件工作台" in page.text
        assert "plan-from-description" in page.text
        assert "/assets/manifest.webmanifest" in page.text

        worker = await client.get("/sw.js")
        assert worker.status_code == 200
        assert "application/javascript" in worker.headers["content-type"]
        assert "rd-shell" in worker.text
        assert "/v1/" in worker.text

        manifest_response = await client.get("/assets/manifest.webmanifest")
        assert manifest_response.status_code == 200
        manifest = json.loads(manifest_response.text)
        assert manifest["start_url"] == "/"
        assert any(icon["sizes"] == "192x192" for icon in manifest["icons"])
        assert any(icon["purpose"] == "maskable" for icon in manifest["icons"])

        icon = await client.get("/assets/icons/icon-192.png")
        assert icon.status_code == 200
        assert icon.content.startswith(b"\x89PNG\r\n\x1a\n")

        remote_demo = await client.get("/assets/remote-assets.html")
        assert remote_demo.status_code == 200
        assert "远程家具" in remote_demo.text
