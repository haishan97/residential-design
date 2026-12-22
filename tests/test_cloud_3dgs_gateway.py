from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr

from services.cloud_3dgs_gateway.app import create_app
from services.cloud_3dgs_gateway.config import ClientConfig, GatewaySettings
from services.cloud_3dgs_gateway.crypto import Vault, generate_master_key_b64
from services.cloud_3dgs_gateway.errors import ConfigError
from services.cloud_3dgs_gateway.glb import GlbError, extract_glb_from_zip, inspect_glb
from services.cloud_3dgs_gateway.images import normalize_photo
from services.cloud_3dgs_gateway.storage import GatewayStorage
from services.cloud_3dgs_gateway.vendors import MockVendor, build_demo_glb

TOKEN = "project-side-test-token-7f3a"
OTHER_TOKEN = "other-tenant-test-token-91c2"
PUBLIC_BASE = "https://93.184.216.34"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def image_data_url(
    *, size: tuple[int, int] = (96, 72), color: tuple[int, int, int] = (120, 90, 70), fmt: str = "JPEG"
) -> str:
    image = Image.new("RGB", size, color)
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    mime = "image/png" if fmt == "PNG" else "image/jpeg"
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def payload(count: int = 3, **extra: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "photos": [image_data_url(color=(40 + i * 20, 90, 140)) for i in range(count)],
        "name": "布艺沙发 2.88 米三人位",
        "width_mm": 2200,
        "depth_mm": 950,
        "height_mm": 800,
    }
    data.update(extra)
    return data


def make_settings(tmp_path: Path, **overrides: Any) -> GatewaySettings:
    values: dict[str, Any] = {
        "environment": "test",
        "data_dir": tmp_path / "gateway-data",
        "public_base_url": PUBLIC_BASE,
        "encryption_key": SecretStr(generate_master_key_b64()),
        "clients": [
            ClientConfig(
                id="project-side",
                token=SecretStr(TOKEN),
                rate_limit_per_minute=200,
                max_concurrent=2,
            ),
            ClientConfig(
                id="other-tenant",
                token=SecretStr(OTHER_TOKEN),
                rate_limit_per_minute=200,
                max_concurrent=1,
            ),
        ],
        "vendor": "mock",
        "vendor_license": "User-Provided-1.0",
        "request_deadline_seconds": 2.0,
        "vendor_timeout_seconds": 1.0,
        "vendor_poll_interval_seconds": 0.005,
        "vendor_poll_max_interval_seconds": 0.01,
        "vendor_retry_backoff_seconds": 0.001,
        "vendor_max_retries": 2,
        "upload_url_ttl_seconds": 30,
        "artifact_ttl_seconds": 60,
        "cleanup_interval_seconds": 3600,
        "mock_vendor_delay_seconds": 0.0,
    }
    values.update(overrides)
    return GatewaySettings(**values)


def make_client(settings: GatewaySettings, backend: Any = None, **kwargs: Any) -> TestClient:
    app = create_app(settings, backend=backend or MockVendor(delay=0.0), **kwargs)
    return TestClient(app, base_url=PUBLIC_BASE)


def relative(url: str) -> str:
    parts = urlsplit(url)
    return parts.path + ("?" + parts.query if parts.query else "")


# ---------------------------------------------------------------- health / auth


def test_health_needs_no_auth_and_returns_exact_body(tmp_path: Path) -> None:
    with make_client(make_settings(tmp_path)) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("header", [None, "", "Bearer wrong-token", "Basic abc"])
def test_missing_or_bad_token_is_401_without_secret_echo(tmp_path: Path, header: str | None) -> None:
    headers = {} if header is None else {"Authorization": header}
    with make_client(make_settings(tmp_path)) as client:
        response = client.post("/v1/reconstructions", headers=headers, json=payload())
    assert response.status_code == 401
    body = response.json()
    assert body["error"] == "unauthorized"
    assert set(body) == {"error", "message", "request_id"}
    assert TOKEN not in response.text
    assert "wrong-token" not in response.text
    assert response.headers["www-authenticate"] == "Bearer"


# ------------------------------------------------------------------ validation


def test_zero_or_too_many_or_invalid_photos_are_400(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    with make_client(settings) as client:
        zero = client.post("/v1/reconstructions", headers=AUTH, json={"photos": []})
        assert zero.status_code == 400 and zero.json()["error"] == "invalid_photos"

        nine = client.post("/v1/reconstructions", headers=AUTH, json=payload(count=9))
        assert nine.status_code == 400 and nine.json()["error"] == "invalid_photos"

        bad = payload()
        bad["photos"][1] = "data:image/jpeg;base64,!!!not-base64!!!"
        bad_response = client.post("/v1/reconstructions", headers=AUTH, json=bad)
        assert bad_response.status_code == 400
        assert bad_response.json()["error"] == "invalid_photos"
        assert "!!!not-base64!!!" not in bad_response.text
        assert "data:image" not in bad_response.text

        not_image = payload()
        not_image["photos"][0] = image_data_url().replace("data:image/jpeg", "data:text/plain")
        assert client.post("/v1/reconstructions", headers=AUTH, json=not_image).status_code == 400

        corrupt = payload()
        corrupt["photos"][0] = "data:image/png;base64," + base64.b64encode(b"not an image").decode()
        assert client.post("/v1/reconstructions", headers=AUTH, json=corrupt).status_code == 400


def test_dimensions_defaults_and_invalid_values(tmp_path: Path) -> None:
    with make_client(make_settings(tmp_path)) as client:
        minimal = {"photos": payload()["photos"]}
        ok = client.post("/v1/reconstructions", headers=AUTH, json=minimal)
        assert ok.status_code == 200
        for key, value in (("width_mm", 5), ("width_mm", "2200"), ("depth_mm", True)):
            bad = payload()
            bad[key] = value
            response = client.post("/v1/reconstructions", headers=AUTH, json=bad)
            assert response.status_code == 400
            assert response.json()["error"] == "invalid_dimensions"


def test_content_type_and_json_errors(tmp_path: Path) -> None:
    with make_client(make_settings(tmp_path)) as client:
        wrong_type = client.post(
            "/v1/reconstructions", headers={**AUTH, "Content-Type": "text/plain"}, content=b"{}"
        )
        assert wrong_type.status_code == 415
        broken = client.post(
            "/v1/reconstructions",
            headers={**AUTH, "Content-Type": "application/json"},
            content=b"{not json",
        )
        assert broken.status_code == 400 and broken.json()["error"] == "invalid_json"
        array = client.post("/v1/reconstructions", headers=AUTH, json=[1, 2, 3])
        assert array.status_code == 400


def test_request_body_limit_returns_413(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, max_request_bytes=2048)
    with make_client(settings) as client:
        response = client.post("/v1/reconstructions", headers=AUTH, json=payload())
    assert response.status_code == 413
    assert response.json()["error"] == "payload_too_large"


def test_unknown_route_uses_error_envelope(tmp_path: Path) -> None:
    with make_client(make_settings(tmp_path)) as client:
        response = client.get("/nope")
    assert response.status_code == 404
    assert response.json()["error"] == "not_found"
    assert "request_id" in response.json()


# ----------------------------------------------------------- success + artifact


def test_success_contract_download_delete_and_tenant_isolation(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    with make_client(settings) as client:
        response = client.post("/v1/reconstructions", headers=AUTH, json=payload())
        assert response.status_code == 200, response.text
        body = response.json()
        assert set(body) == {
            "glb_url",
            "license",
            "point_count",
            "confidence",
            "attribution",
            "commercial_use",
            "redistributable",
        }
        assert body["glb_url"].startswith(f"{PUBLIC_BASE}/v1/artifacts/")
        assert body["license"] == "User-Provided-1.0"
        assert body["point_count"] == 3
        assert body["confidence"] == 0.0
        assert body["commercial_use"] is False
        assert body["redistributable"] is False
        assert "联调仿真后端（非真实 3DGS 重建）" in body["attribution"]
        request_id = response.headers["x-request-id"]

        artifact = client.get(relative(body["glb_url"]))
        assert artifact.status_code == 200
        assert artifact.headers["content-type"] == "model/gltf-binary"
        assert artifact.headers["content-disposition"].endswith('.glb"')
        assert artifact.content[:4] == b"glTF"
        assert inspect_glb(artifact.content, max_bytes=10_000, max_triangles=10).triangles == 1

        # Signed URL tampering and filename substitution are rejected.
        parts = urlsplit(body["glb_url"])
        tampered = parts.path + "?" + parts.query[:-1] + ("0" if parts.query[-1] != "0" else "1")
        assert client.get(tampered).status_code == 403
        assert client.get(parts.path.replace(".glb", "_x.glb") + "?" + parts.query).status_code == 404

        # A different tenant cannot delete this request.
        other = client.delete(
            f"/v1/reconstructions/{request_id}",
            headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
        )
        assert other.status_code == 404
        assert client.get(relative(body["glb_url"])).status_code == 200

        deleted = client.delete(f"/v1/reconstructions/{request_id}", headers=AUTH)
        assert deleted.status_code == 200
        assert deleted.json() == {"deleted": True, "request_id": request_id}
        assert client.get(relative(body["glb_url"])).status_code == 404
        assert client.delete(f"/v1/reconstructions/{request_id}", headers=AUTH).status_code == 200

    assert not any((settings.data_dir / "uploads").iterdir())
    assert not any((settings.data_dir / "artifacts").iterdir())


def test_expired_artifact_url_and_missing_artifact(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, artifact_ttl_seconds=60)
    app = create_app(settings, backend=MockVendor(delay=0.0))
    with TestClient(app, base_url=PUBLIC_BASE) as client:
        body = client.post("/v1/reconstructions", headers=AUTH, json=payload()).json()
        parts = urlsplit(body["glb_url"])
        vault = app.state.storage.vault
        artifact_id = parts.path.split("/")[3]
        expired = int(time.time()) - 1
        sig = vault.sign("artifact", artifact_id, expired)
        response = client.get(f"{parts.path}?exp={expired}&sig={sig}")
        assert response.status_code == 403
        assert response.json()["error"] == "invalid_signature"


def test_glb_validation_and_zip_extraction() -> None:
    good = build_demo_glb()
    info = inspect_glb(good, max_bytes=10_000, max_triangles=1)
    assert info.triangles == 1 and info.mesh_count == 1
    with pytest.raises(GlbError):
        inspect_glb(good, max_bytes=10_000, max_triangles=0)
    with pytest.raises(GlbError):
        inspect_glb(b"not a glb at all, definitely not", max_bytes=10_000, max_triangles=10)
    with pytest.raises(GlbError):
        inspect_glb(good[:-1], max_bytes=10_000, max_triangles=10)
    archive = io.BytesIO()
    with __import__("zipfile").ZipFile(archive, "w") as bundle:
        bundle.writestr("readme.txt", "x")
        bundle.writestr("model/output.glb", good)
    assert extract_glb_from_zip(archive.getvalue(), max_member_bytes=10_000) == good
    with pytest.raises(GlbError):
        extract_glb_from_zip(archive.getvalue(), max_member_bytes=100)
    empty = io.BytesIO()
    with __import__("zipfile").ZipFile(empty, "w") as bundle:
        bundle.writestr("model/output.ply", "x")
    with pytest.raises(GlbError):
        extract_glb_from_zip(empty.getvalue(), max_member_bytes=10_000)


def test_invalid_vendor_glb_never_becomes_asset(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    with make_client(settings, backend=MockVendor(delay=0.0, glb_bytes=b"not a glb")) as client:
        response = client.post("/v1/reconstructions", headers=AUTH, json=payload())
        assert response.status_code == 502
        assert response.json()["error"] == "artifact_out_of_spec"
    assert not any((settings.data_dir / "artifacts").iterdir())


# ---------------------------------------------------------------- vendor errors


def test_mock_vendor_failure_is_502_and_does_not_write_artifact(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    app = create_app(settings, backend=MockVendor(delay=0.0, fail=True))
    with TestClient(app, base_url=PUBLIC_BASE) as client:
        response = client.post("/v1/reconstructions", headers=AUTH, json=payload())
        assert response.status_code == 502
        assert response.json()["error"] == "reconstruction_failed"
        record = app.state.storage.get_request(response.headers["x-request-id"])
        assert record is not None and record.status == "failed"
    assert not any((settings.data_dir / "artifacts").iterdir())
    assert not any((settings.data_dir / "uploads").iterdir())


def test_deadline_returns_504_and_deletes_originals(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        request_deadline_seconds=0.12,
        vendor_poll_interval_seconds=0.01,
        vendor_poll_max_interval_seconds=0.02,
    )
    app = create_app(settings, backend=MockVendor(delay=0.0, never_complete=True))
    with TestClient(app, base_url=PUBLIC_BASE) as client:
        started = time.perf_counter()
        response = client.post("/v1/reconstructions", headers=AUTH, json=payload())
        elapsed = time.perf_counter() - started
        assert response.status_code == 504
        assert response.json()["error"] == "reconstruction_timeout"
        assert elapsed < 1.0
        record = app.state.storage.get_request(response.headers["x-request-id"])
        assert record is not None and record.status == "timeout"
    assert not any((settings.data_dir / "uploads").iterdir())
    assert not any((settings.data_dir / "artifacts").iterdir())


def _generic_settings(tmp_path: Path, **overrides: Any) -> GatewaySettings:
    values: dict[str, Any] = {
        "vendor": "generic",
        "vendor_base_url": "https://vendor.example.com",
        "vendor_api_key": SecretStr("vendor-test-key-123456"),
        "vendor_display_name": "测试厂商",
    }
    values.update(overrides)
    return make_settings(tmp_path, **values)


def test_generic_vendor_retries_maps_fields_and_downloads(tmp_path: Path) -> None:
    glb = build_demo_glb()
    calls: list[tuple[str, str]] = []
    submitted: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, str(request.url)))
        if request.method == "POST" and request.url.host == "vendor.example.com":
            submitted.update(json.loads(request.content))
            submitted["auth"] = request.headers.get("authorization")
            submitted["idempotency"] = request.headers.get("idempotency-key")
            if sum(1 for m, _ in calls if m == "POST") == 1:
                return httpx.Response(429, headers={"Retry-After": "0"}, json={"error": "busy"})
            return httpx.Response(202, json={"task_id": "rc_123", "status": "queued"})
        if request.method == "GET" and request.url.path == "/v1/reconstructions/rc_123":
            if sum(1 for m, u in calls if m == "GET" and u.endswith("rc_123")) == 1:
                return httpx.Response(503, json={"error": "warming"})
            if len(submitted) and not submitted.get("polled_once"):
                submitted["polled_once"] = True
                return httpx.Response(
                    200,
                    json={"task_id": "rc_123", "status": "running", "progress": 0.5},
                )
            return httpx.Response(
                200,
                json={
                    "task_id": "rc_123",
                    "status": "succeeded",
                    "progress": 1.0,
                    "result": {
                        "glb_url": "https://93.184.216.34/model.glb",
                        "point_count": 250000,
                        "confidence": 86,
                        "license": "CC0-1.0",
                    },
                },
            )
        if request.method == "GET" and request.url.host == "93.184.216.34":
            return httpx.Response(200, headers={"content-length": str(len(glb))}, content=glb)
        return httpx.Response(404, json={"error": "not found"})

    transport = httpx.MockTransport(handler)
    settings = _generic_settings(tmp_path)
    app = create_app(settings, transport=transport)
    with TestClient(app, base_url=PUBLIC_BASE) as client:
        response = client.post("/v1/reconstructions", headers=AUTH, json=payload())
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["point_count"] == 250000
        assert body["confidence"] == pytest.approx(0.86)
        assert body["license"] == "User-Provided-1.0"
        assert "测试厂商" in body["attribution"]
        assert body["commercial_use"] is False
        artifact = client.get(relative(body["glb_url"]))
        assert artifact.status_code == 200 and artifact.content == glb

    assert submitted["images"] and len(submitted["images"]) == 3
    assert all(url.startswith(f"{PUBLIC_BASE}/internal/uploads/") for url in submitted["images"])
    assert submitted["auth"] == "Bearer vendor-test-key-123456"
    assert submitted["idempotency"]
    assert submitted["object"] == "furniture"
    assert submitted["output_format"] == "glb"
    assert sum(1 for m, _ in calls if m == "POST") == 2


@pytest.mark.parametrize(
    "glb_url",
    [
        "https://127.0.0.1/model.glb",
        "http://93.184.216.34/model.glb",
        "https://10.0.0.8/model.glb",
        "https://localhost/model.glb",
    ],
)
def test_generic_vendor_rejects_unsafe_artifact_url(tmp_path: Path, glb_url: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(201, json={"task_id": "rc_1", "status": "queued"})
        if request.url.host == "vendor.example.com":
            return httpx.Response(
                200,
                json={
                    "task_id": "rc_1",
                    "status": "succeeded",
                    "result": {"glb_url": glb_url, "point_count": 1},
                },
            )
        raise AssertionError("unsafe URL must never be requested")

    settings = _generic_settings(tmp_path)
    app = create_app(settings, transport=httpx.MockTransport(handler))
    with TestClient(app, base_url=PUBLIC_BASE) as client:
        response = client.post("/v1/reconstructions", headers=AUTH, json=payload())
    assert response.status_code == 502
    assert response.json()["error"] == "invalid_artifact_url"


def test_generic_vendor_missing_glb_is_502(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(201, json={"task_id": "rc_2", "status": "queued"})
        return httpx.Response(
            200,
            json={
                "task_id": "rc_2",
                "status": "succeeded",
                "result": {"splat_url": "https://93.184.216.34/model.spz"},
            },
        )

    settings = _generic_settings(tmp_path)
    app = create_app(settings, transport=httpx.MockTransport(handler))
    with TestClient(app, base_url=PUBLIC_BASE) as client:
        response = client.post("/v1/reconstructions", headers=AUTH, json=payload())
    assert response.status_code == 502
    assert response.json()["error"] == "artifact_not_glb"


def test_generic_vendor_auth_failure_is_safe_502(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "bad vendor key vendor-test-key-123456"})

    settings = _generic_settings(tmp_path)
    app = create_app(settings, transport=httpx.MockTransport(handler))
    with TestClient(app, base_url=PUBLIC_BASE) as client:
        response = client.post("/v1/reconstructions", headers=AUTH, json=payload())
    assert response.status_code == 502
    assert response.json()["error"] == "upstream_configuration_error"
    assert "vendor-test-key" not in response.text


def test_kiri_adapter_uploads_multipart_polls_and_rehosts_glb_from_zip(tmp_path: Path) -> None:
    import zipfile

    glb = build_demo_glb()
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("output/model.glb", glb)
        bundle.writestr("output/textures/0.jpg", b"not-needed-by-gateway")
    state = {"status_calls": 0, "submit_body": b""}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.kiriengine.app":
            assert request.headers.get("authorization") == "Bearer kiri-test-key-abcdef"
        else:
            # The vendor API key must never be forwarded to the artifact CDN.
            assert "authorization" not in request.headers
        if request.method == "POST" and request.url.path.endswith("/3dgs/image"):
            state["submit_body"] = request.content
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "msg": "success",
                    "ok": True,
                    "data": {"serialize": "kiri_serial_001", "calculateType": 3},
                },
            )
        if request.url.path.endswith("/model/getStatus"):
            assert request.url.params["serialize"] == "kiri_serial_001"
            state["status_calls"] += 1
            status = 0 if state["status_calls"] == 1 else 2
            return httpx.Response(
                200, json={"code": 0, "ok": True, "data": {"serialize": "kiri_serial_001", "status": status}}
            )
        if request.url.path.endswith("/model/getModelZip"):
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "ok": True,
                    "data": {
                        "modelUrl": "https://93.184.216.34/kiri/model.zip",
                        "serialize": "kiri_serial_001",
                    },
                },
            )
        if request.url.host == "93.184.216.34":
            return httpx.Response(200, content=archive.getvalue())
        return httpx.Response(404, json={"error": "not found"})

    settings = make_settings(
        tmp_path,
        vendor="kiri",
        vendor_base_url="",
        vendor_api_key=SecretStr("kiri-test-key-abcdef"),
        vendor_display_name="KIRI Engine",
        min_photos=20,
        max_photos=300,
    )
    app = create_app(settings, transport=httpx.MockTransport(handler))
    with TestClient(app, base_url=PUBLIC_BASE) as client:
        response = client.post("/v1/reconstructions", headers=AUTH, json=payload(count=20))
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["point_count"] == 0
        assert body["confidence"] == pytest.approx(0.8)
        assert "KIRI Engine" in body["attribution"]
        assert body["license"] == "User-Provided-1.0"
        artifact = client.get(relative(body["glb_url"]))
        assert artifact.status_code == 200 and artifact.content == glb
    assert state["submit_body"].count(b'name="imagesFiles"') == 20
    assert b'name="isMesh"' in state["submit_body"]
    assert b'name="isMask"' in state["submit_body"]
    assert state["status_calls"] >= 2


def test_kiri_mode_refuses_frozen_three_to_eight_photo_limits(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        vendor="kiri",
        vendor_api_key=SecretStr("kiri-test-key-abcdef"),
    )
    with pytest.raises(ConfigError, match="at least 20"):
        settings.validate_for_startup()


# ----------------------------------------------------- limits / privacy / storage


def test_rate_limit_returns_429_with_retry_after(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        clients=[
            ClientConfig(id="limited", token=SecretStr(TOKEN), rate_limit_per_minute=2, max_concurrent=2)
        ],
    )
    with make_client(settings) as client:
        assert client.post("/v1/reconstructions", headers=AUTH, json=payload()).status_code == 200
        assert client.post("/v1/reconstructions", headers=AUTH, json=payload()).status_code == 200
        limited = client.post("/v1/reconstructions", headers=AUTH, json=payload())
        assert limited.status_code == 429
        assert limited.json()["error"] == "rate_limited"
        assert int(limited.headers["retry-after"]) >= 1


@pytest.mark.asyncio
async def test_tenant_concurrency_limit(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        clients=[
            ClientConfig(id="single", token=SecretStr(TOKEN), rate_limit_per_minute=100, max_concurrent=1)
        ],
    )
    backend = MockVendor(delay=0.12)
    app = create_app(settings, backend=backend)
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url=PUBLIC_BASE) as client:
            first = asyncio.create_task(
                client.post("/v1/reconstructions", headers=AUTH, json=payload())
            )
            await asyncio.sleep(0.03)
            second = await client.post("/v1/reconstructions", headers=AUTH, json=payload())
            first_response = await first
        assert first_response.status_code == 200
        assert second.status_code == 429
        assert second.json()["error"] == "too_many_concurrent"
        assert int(second.headers["retry-after"]) >= 1
    finally:
        app.state.storage.close()


def test_storage_encrypts_photos_and_artifacts_and_signed_upload_serves_jpeg(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    vault = Vault(settings.master_key())
    storage = GatewayStorage(tmp_path / "store", vault)
    normalized = normalize_photo(payload()["photos"][0], settings)[0]
    assert normalized[:3] == b"\xff\xd8\xff"
    upload_id = storage.create_upload("project-side", [normalized, normalized, normalized])
    stored = (tmp_path / "store" / "uploads" / upload_id / "0.bin").read_bytes()
    assert stored.startswith(b"RDG1")
    assert b"\xff\xd8\xff" not in stored[:64]
    assert storage.get_upload_photo(upload_id, 0) == normalized
    assert storage.get_upload_photo(upload_id, 3) is None
    assert storage.get_upload_photo(upload_id, -1) is None

    glb = build_demo_glb()
    record = storage.save_artifact("project-side", "sofa_abcd.glb", glb, 1)
    raw_on_disk = (tmp_path / "store" / "artifacts" / f"{record.id}.bin").read_bytes()
    assert raw_on_disk.startswith(b"RDG1") and b"glTF" not in raw_on_disk[:64]
    assert storage.read_artifact(record) == glb

    storage.delete_upload(upload_id)
    assert storage.get_upload_photo(upload_id, 0) is None
    assert not (tmp_path / "store" / "uploads" / upload_id).exists()
    storage.delete_artifact(record.id)
    assert storage.get_artifact(record.id) is None
    assert not (tmp_path / "store" / "artifacts" / f"{record.id}.bin").exists()
    storage.close()


def test_signed_upload_endpoint_and_expiry(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    app = create_app(settings, backend=MockVendor(delay=0.0))
    storage: GatewayStorage = app.state.storage
    normalized = normalize_photo(payload()["photos"][0], settings)[0]
    upload_id = storage.create_upload("project-side", [normalized, normalized, normalized])
    expires = int(time.time()) + 30
    sig = storage.vault.sign("upload", f"{upload_id}:1", expires)
    with TestClient(app, base_url=PUBLIC_BASE) as client:
        response = client.get(f"/internal/uploads/{upload_id}/1?exp={expires}&sig={sig}")
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/jpeg"
        assert response.content == normalized
        assert client.get(f"/internal/uploads/{upload_id}/1?exp={expires}&sig={'0' * 64}").status_code == 403
        assert client.get(f"/internal/uploads/{upload_id}/9?exp={expires}&sig={sig}").status_code == 403
        storage.delete_upload(upload_id)


def test_photo_normalization_bounds_edge_and_strips_metadata(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    image = Image.new("RGB", (4000, 2500), (20, 140, 200))
    buffer = io.BytesIO()
    exif = Image.Exif()
    exif[0x010F] = "SecretCameraMake"
    image.save(buffer, format="JPEG", exif=exif)
    data_url = "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
    normalized, original_size = normalize_photo(data_url, settings)
    assert original_size > len(normalized)
    with Image.open(io.BytesIO(normalized)) as result:
        assert max(result.size) <= 2048
        assert "exif" not in result.info
        assert result.format == "JPEG"

    png = image_data_url(fmt="PNG", size=(32, 24), color=(10, 20, 30))
    converted, _ = normalize_photo(png, settings)
    assert converted[:3] == b"\xff\xd8\xff"


def test_logs_do_not_contain_token_photo_base64_name_or_signed_url(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    settings = make_settings(tmp_path)
    with (
        caplog.at_level(logging.INFO, logger="residential_design.gateway"),
        make_client(settings) as client,
    ):
        response = client.post("/v1/reconstructions", headers=AUTH, json=payload())
        assert response.status_code == 200
    logs = "\n".join(record.getMessage() for record in caplog.records)
    assert "reconstruction_succeeded" in logs
    assert TOKEN not in logs
    assert "data:image" not in logs
    assert "布艺沙发" not in logs
    assert "sig=" not in logs
    assert response.json()["glb_url"] not in logs


def test_cleanup_removes_expired_records(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    vault = Vault(settings.master_key())
    storage = GatewayStorage(tmp_path / "store", vault)
    upload_id = storage.create_upload("project-side", [b"x", b"y", b"z"], now=1000.0, ttl=10.0)
    record = storage.save_artifact("project-side", "m_1.glb", b"glTF....", 0, now=1000.0, ttl=10)
    assert storage.cleanup(now=1005.0) == {"uploads": 0, "artifacts": 0}
    assert storage.cleanup(now=1011.0) == {"uploads": 1, "artifacts": 1}
    assert storage.get_upload_photo(upload_id, 0, now=1001.0) is None
    assert storage.get_artifact(record.id, now=1001.0) is None

    # Simulate a crash after the DB row was marked deleted but before unlink.
    stale_upload = storage.create_upload("project-side", [b"x", b"y", b"z"])
    storage.delete_upload(stale_upload)
    stale_dir = tmp_path / "store" / "uploads" / stale_upload
    stale_dir.mkdir()
    (stale_dir / "0.bin").write_bytes(b"leftover")
    stale_artifact = storage.save_artifact("project-side", "m_2.glb", b"glTF....", 0)
    storage.delete_artifact(stale_artifact.id)
    stale_file = tmp_path / "store" / "artifacts" / f"{stale_artifact.id}.bin"
    stale_file.write_bytes(b"leftover")
    storage.cleanup(now=1011.0)
    assert not stale_dir.exists()
    assert not stale_file.exists()
    storage.close()


def test_configuration_refuses_mock_and_placeholder_in_production(tmp_path: Path) -> None:
    production = {
        "environment": "production",
        "public_base_url": "https://3dgs-gateway.acme-corp.cn",
        "vendor": "mock",
    }
    with pytest.raises(ConfigError):
        make_settings(tmp_path, **production).validate_for_startup()

    generic = {
        "environment": "production",
        "public_base_url": "https://3dgs-gateway.acme-corp.cn",
        "vendor": "generic",
        "vendor_base_url": "https://api.vendor.example",
        "vendor_api_key": SecretStr("vendor-test-key-123456"),
    }
    with pytest.raises(ConfigError):
        make_settings(tmp_path, **generic).validate_for_startup()

    with pytest.raises(ConfigError):
        make_settings(tmp_path, vendor_license="UNKNOWN").validate_for_startup()
    with pytest.raises(ConfigError):
        make_settings(tmp_path, encryption_key=None).validate_for_startup()


# ------------------------------------------- project plugin end-to-end (T5 local)


@pytest.mark.asyncio
async def test_capture_plugin_end_to_end_through_gateway_with_mock_vendor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from residential_design.config import Settings as ProjectSettings
    from residential_design.plugins.base import PluginContext, PluginRunRequest, PluginStatus
    from residential_design.plugins.builtin import capture_to_asset
    from residential_design.plugins.builtin.capture_to_asset import CaptureToAssetPlugin
    from residential_design.plugins.library import UserAssetLibrary

    gateway_settings = make_settings(tmp_path)
    gateway_app = create_app(gateway_settings, backend=MockVendor(delay=0.0))
    real_async_client = httpx.AsyncClient
    asgi_transport = httpx.ASGITransport(app=gateway_app)

    def factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = asgi_transport
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(capture_to_asset.httpx, "AsyncClient", factory)
    project_settings = ProjectSettings(
        agent_mode="mock",
        deepseek_api_key=None,
        gaussian_provider_url=f"{PUBLIC_BASE}/v1/reconstructions",
        gaussian_provider_token=SecretStr(TOKEN),
    )
    library = UserAssetLibrary(tmp_path / "user_assets.json")
    context = PluginContext(settings=project_settings, library=library)
    try:
        result = await CaptureToAssetPlugin().run(
            PluginRunRequest(payload=payload()), context
        )
        assert result.status == PluginStatus.COMPLETED, result.output
        assert result.output["mode"] == "gaussian-splat"
        assert result.output["saved_to_library"] is True
        assert result.warnings == []
        asset = result.output["asset"]
        assert asset["type"] == "gaussian-splat"
        assert asset["needs_verification"] is True
        assert asset["license"] == "User-Provided-1.0"
        assert asset["commercial_use"] is False
        assert "联调仿真后端（非真实 3DGS 重建）" in asset["attribution"]
        assert asset["spec"]["glb_url"].startswith(f"{PUBLIC_BASE}/v1/artifacts/")
        saved = json.loads((tmp_path / "user_assets.json").read_text(encoding="utf-8"))
        assert saved["assets"][0]["id"] == asset["id"]

        async with real_async_client(transport=asgi_transport, base_url=PUBLIC_BASE) as client:
            download = await client.get(relative(asset["spec"]["glb_url"]))
        assert download.status_code == 200
        assert download.content[:4] == b"glTF"
        assert inspect_glb(download.content, max_bytes=10_000, max_triangles=10).triangles == 1
    finally:
        gateway_app.state.storage.close()


@pytest.mark.asyncio
async def test_capture_plugin_still_rejects_loopback_provider(tmp_path: Path) -> None:
    from residential_design.config import Settings as ProjectSettings
    from residential_design.plugins.base import PluginContext, PluginRunRequest, PluginStatus
    from residential_design.plugins.builtin.capture_to_asset import CaptureToAssetPlugin
    from residential_design.plugins.library import UserAssetLibrary

    project_settings = ProjectSettings(
        agent_mode="mock",
        deepseek_api_key=None,
        gaussian_provider_url="http://127.0.0.1:8080/v1/reconstructions",
        gaussian_provider_token=SecretStr(TOKEN),
    )
    context = PluginContext(
        settings=project_settings, library=UserAssetLibrary(tmp_path / "user_assets.json")
    )
    result = await CaptureToAssetPlugin().run(PluginRunRequest(payload=payload()), context)
    assert result.status == PluginStatus.FAILED
    assert "安全校验" in result.output["message"]
    assert not (tmp_path / "user_assets.json").exists()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "upstream_body",
    [
        {"glb_url": "https://93.184.216.34/x.glb", "license": "UNKNOWN"},
        {"license": "User-Provided-1.0"},
    ],
)
async def test_capture_plugin_rejects_bad_provider_result_without_library_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, upstream_body: dict[str, Any]
) -> None:
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse

    from residential_design.config import Settings as ProjectSettings
    from residential_design.plugins.base import PluginContext, PluginRunRequest, PluginStatus
    from residential_design.plugins.builtin import capture_to_asset
    from residential_design.plugins.builtin.capture_to_asset import CaptureToAssetPlugin
    from residential_design.plugins.library import UserAssetLibrary

    fake_provider = FastAPI()

    @fake_provider.post("/v1/reconstructions")
    async def respond() -> JSONResponse:
        return JSONResponse(upstream_body)

    real_async_client = httpx.AsyncClient
    asgi_transport = httpx.ASGITransport(app=fake_provider)

    def factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = asgi_transport
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(capture_to_asset.httpx, "AsyncClient", factory)
    project_settings = ProjectSettings(
        agent_mode="mock",
        deepseek_api_key=None,
        gaussian_provider_url=f"{PUBLIC_BASE}/v1/reconstructions",
        gaussian_provider_token=SecretStr(TOKEN),
    )
    library_path = tmp_path / "user_assets.json"
    context = PluginContext(
        settings=project_settings, library=UserAssetLibrary(library_path)
    )
    result = await CaptureToAssetPlugin().run(PluginRunRequest(payload=payload()), context)
    assert result.status == PluginStatus.FAILED
    assert not library_path.exists()
