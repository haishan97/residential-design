from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__
from .auth import Authenticator, RateLimiter, SlotLimiter
from .config import GatewaySettings
from .crypto import Vault
from .errors import GatewayError
from .service import GatewayService
from .storage import GatewayStorage
from .vendors import VendorBackend, build_backend

_LOGGER = logging.getLogger("residential_design.gateway")


async def _cleanup_loop(storage: GatewayStorage, interval: float) -> None:
    while True:
        await asyncio.sleep(interval)
        try:
            await run_in_threadpool(storage.cleanup)
        except Exception as exc:
            _LOGGER.error(
                json.dumps(
                    {"event": "cleanup_failed", "exception_type": type(exc).__name__},
                    separators=(",", ":"),
                )
            )


async def _read_limited_body(request: Request, limit: int) -> bytes:
    declared = request.headers.get("content-length")
    if declared is not None:
        try:
            length = int(declared)
        except ValueError as exc:
            raise GatewayError(400, "invalid_request", "Content-Length 非法。") from exc
        if length < 0:
            raise GatewayError(400, "invalid_request", "Content-Length 非法。")
        if length > limit:
            raise GatewayError(
                413,
                "payload_too_large",
                "请求体过大，请压缩照片后重试（网关上限 48 MiB）。",
            )
    buffer = bytearray()
    async for chunk in request.stream():
        if len(buffer) + len(chunk) > limit:
            raise GatewayError(
                413,
                "payload_too_large",
                "请求体过大，请压缩照片后重试（网关上限 48 MiB）。",
            )
        buffer.extend(chunk)
    return bytes(buffer)


def create_app(
    settings: GatewaySettings | None = None,
    *,
    backend: VendorBackend | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    settings = settings or GatewaySettings()
    settings.validate_for_startup()
    vault = Vault(settings.master_key())
    storage = GatewayStorage(settings.data_dir, vault)
    backend = backend or build_backend(settings)
    authenticator = Authenticator(settings.clients)
    rate_limiter = RateLimiter()
    slots = SlotLimiter()
    service = GatewayService(
        settings,
        backend,
        storage,
        rate_limiter=rate_limiter,
        slots=slots,
        transport=transport,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        cleanup_task = asyncio.create_task(
            _cleanup_loop(storage, settings.cleanup_interval_seconds)
        )
        try:
            yield
        finally:
            cleanup_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await cleanup_task
            storage.close()

    app = FastAPI(
        title="Residential Design Cloud 3DGS Gateway",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.storage = storage
    app.state.service = service
    app.state.backend = backend

    @app.middleware("http")
    async def request_context(request: Request, call_next: Any) -> Response:
        request_id = uuid4().hex
        request.state.request_id = request_id
        response: Response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    def _request_id(request: Request) -> str:
        return getattr(request.state, "request_id", uuid4().hex)

    @app.exception_handler(GatewayError)
    async def gateway_error_handler(request: Request, exc: GatewayError) -> JSONResponse:
        headers = dict(exc.headers)
        if exc.retry_after is not None:
            headers["Retry-After"] = str(exc.retry_after)
        headers["X-Request-ID"] = _request_id(request)
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.body(_request_id(request)),
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, _: RequestValidationError) -> JSONResponse:
        error = GatewayError(400, "invalid_request", "请求参数格式非法。")
        return JSONResponse(
            status_code=400,
            content=error.body(_request_id(request)),
            headers={"X-Request-ID": _request_id(request)},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = "not_found" if exc.status_code == 404 else "http_error"
        message = "资源不存在。" if exc.status_code == 404 else "请求无法处理。"
        error = GatewayError(exc.status_code, code, message)
        return JSONResponse(
            status_code=exc.status_code,
            content=error.body(_request_id(request)),
            headers={"X-Request-ID": _request_id(request)},
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        _LOGGER.error(
            json.dumps(
                {
                    "event": "unhandled_error",
                    "request_id": _request_id(request),
                    "exception_type": type(exc).__name__,
                },
                separators=(",", ":"),
            )
        )
        error = GatewayError(500, "internal_error", "网关内部错误，请稍后重试。")
        return JSONResponse(
            status_code=500,
            content=error.body(_request_id(request)),
            headers={"X-Request-ID": _request_id(request)},
        )

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/v1/reconstructions")
    async def create_reconstruction(request: Request) -> JSONResponse:
        request_id = _request_id(request)
        identity = authenticator.authenticate(request.headers.get("authorization"))
        rate_limiter.check(identity)
        content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().casefold()
        if content_type != "application/json":
            raise GatewayError(415, "unsupported_media_type", "Content-Type 必须是 application/json。")
        body = await _read_limited_body(request, settings.max_request_bytes)
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise GatewayError(400, "invalid_json", "请求体不是合法的 JSON。") from exc
        if not isinstance(payload, dict):
            raise GatewayError(400, "invalid_request", "请求体必须是 JSON 对象。")
        result = await service.reconstruct(payload, identity, request_id)
        return JSONResponse(content=result, headers={"X-Request-ID": request_id})

    @app.delete("/v1/reconstructions/{request_id}")
    async def delete_reconstruction(request: Request, request_id: str) -> dict[str, Any]:
        identity = authenticator.authenticate(request.headers.get("authorization"))
        rate_limiter.check(identity)
        deleted = await run_in_threadpool(storage.delete_request, identity.id, request_id)
        if not deleted:
            raise GatewayError(404, "request_not_found", "重建请求不存在。")
        _LOGGER.info(
            json.dumps(
                {
                    "event": "reconstruction_deleted",
                    "request_id": request_id,
                    "tenant": identity.id,
                    "status": 200,
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )
        return {"deleted": True, "request_id": request_id}

    @app.get("/v1/artifacts/{artifact_id}/{filename}")
    async def download_artifact(
        request: Request,
        artifact_id: str,
        filename: str,
        exp: str | None = None,
        sig: str | None = None,
    ) -> Response:
        if not vault.verify("artifact", artifact_id, exp, sig):
            raise GatewayError(403, "invalid_signature", "下载链接无效或已过期。")
        record = await run_in_threadpool(storage.get_artifact, artifact_id)
        if record is None or record.filename != filename:
            raise GatewayError(404, "artifact_not_found", "产物不存在或已过期。")
        data = await run_in_threadpool(storage.read_artifact, record)
        if data is None:
            raise GatewayError(500, "artifact_unavailable", "产物暂时不可用，请稍后重试。")
        return Response(
            content=data,
            media_type="model/gltf-binary",
            headers={
                "Content-Disposition": f'attachment; filename="{record.filename}"',
                "ETag": f'"{record.sha256}"',
                "Cache-Control": "no-store",
            },
        )

    @app.get("/internal/uploads/{upload_id}/{index}")
    async def fetch_upload(
        request: Request,
        upload_id: str,
        index: int,
        exp: str | None = None,
        sig: str | None = None,
    ) -> Response:
        if not vault.verify("upload", f"{upload_id}:{index}", exp, sig):
            raise GatewayError(403, "invalid_signature", "上传链接无效或已过期。")
        data = await run_in_threadpool(storage.get_upload_photo, upload_id, index)
        if data is None:
            raise GatewayError(404, "upload_not_found", "照片不存在或已删除。")
        return Response(
            content=data,
            media_type="image/jpeg",
            headers={"Cache-Control": "no-store", "Content-Disposition": "inline"},
        )

    return app
