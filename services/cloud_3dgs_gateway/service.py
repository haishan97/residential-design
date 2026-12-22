from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import time
import unicodedata
import uuid
from typing import Any

import httpx
from starlette.concurrency import run_in_threadpool

from .auth import ClientIdentity, RateLimiter, SlotLimiter
from .config import GatewaySettings
from .errors import GatewayError
from .glb import GlbError, inspect_glb
from .images import PhotoError, normalize_photos
from .storage import GatewayStorage
from .vendors import VendorBackend, VendorError


def _dimension(payload: dict[str, Any], key: str, default: int) -> int:
    if key not in payload or payload[key] is None:
        return default
    value = payload[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise GatewayError(400, "invalid_dimensions", f"{key} 必须是 10–10000 的整数毫米值。")
    if not 10 <= value <= 10000:
        raise GatewayError(400, "invalid_dimensions", f"{key} 必须是 10–10000 的整数毫米值。")
    return value


def _name(payload: dict[str, Any]) -> str:
    value = payload.get("name")
    if value is None or value == "":
        return "拍摄家具"
    if not isinstance(value, str) or len(value) > 200:
        raise GatewayError(400, "invalid_name", "name 必须是不超过 200 个字符的文本。")
    cleaned = "".join(char for char in value if char.isprintable()).strip()
    return cleaned[:200] or "拍摄家具"


def _point_count(result: dict[str, Any]) -> int:
    value = result.get("point_count", 0)
    if isinstance(value, bool):
        return 0
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 0
    return max(0, min(number, 1_000_000_000_000))


def _confidence(result: dict[str, Any]) -> float:
    value = result.get("confidence")
    if value is None or isinstance(value, bool):
        return 0.8
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.8
    if not math.isfinite(number) or number < 0:
        return 0.8
    if number > 100:
        return 0.8
    if number > 1:
        number /= 100.0
    return max(0.0, min(1.0, number))


def _artifact_filename(name: str, artifact_id: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_text.lower()).strip("_")[:32].strip("_")
    return f"{slug or 'model'}_{artifact_id[:4]}.glb"


class GatewayService:
    def __init__(
        self,
        settings: GatewaySettings,
        backend: VendorBackend,
        storage: GatewayStorage,
        *,
        rate_limiter: RateLimiter | None = None,
        slots: SlotLimiter | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.backend = backend
        self.storage = storage
        self.rate_limiter = rate_limiter or RateLimiter()
        self.slots = slots or SlotLimiter()
        self.transport = transport
        self._logger = logging.getLogger("residential_design.gateway")

    def _log(self, level: int, **fields: Any) -> None:
        self._logger.log(level, json.dumps(fields, ensure_ascii=False, separators=(",", ":")))

    def _client(self) -> httpx.AsyncClient:
        timeout = httpx.Timeout(
            self.settings.vendor_timeout_seconds,
            connect=min(5.0, self.settings.vendor_timeout_seconds),
        )
        return httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=False,
            transport=self.transport,
            headers={"User-Agent": "ResidentialDesign-3DGS-Gateway/1.0"},
        )

    def _map_vendor_error(self, exc: VendorError) -> GatewayError:
        if exc.code in {"vendor_busy", "vendor_unavailable", "vendor_timeout"}:
            return GatewayError(
                503,
                "reconstruction_unavailable",
                "重建服务暂时繁忙，请稍后重试。",
                retry_after=max(1, min(exc.retry_after or 5, 300)),
            )
        if exc.code == "vendor_auth_failed":
            return GatewayError(502, "upstream_configuration_error", "重建服务暂不可用，请联系技术部。")
        if exc.code == "vendor_missing_glb":
            return GatewayError(502, "artifact_not_glb", "厂商未返回可用的 GLB 产物。")
        if exc.code == "vendor_artifact_too_large":
            return GatewayError(502, "artifact_out_of_spec", "重建产物超过大小限制，未予入库。")
        if exc.code == "vendor_unsafe_url":
            return GatewayError(502, "invalid_artifact_url", "厂商返回的产物地址未通过安全校验。")
        return GatewayError(502, "reconstruction_failed", "厂商重建失败或返回异常，请稍后重试。")

    def _finish_failure(
        self, request_id: str, created: bool, code: str, elapsed_ms: int, *, status: str = "failed"
    ) -> None:
        if not created:
            return
        try:
            self.storage.finish_request(
                request_id, status, error_code=code, elapsed_ms=elapsed_ms
            )
        except Exception:
            self._log(logging.ERROR, event="request_record_update_failed", request_id=request_id)

    async def reconstruct(
        self, payload: dict[str, Any], identity: ClientIdentity, request_id: str
    ) -> dict[str, Any]:
        settings = self.settings
        started = time.perf_counter()
        tenant_key = f"tenant:{identity.id}"
        vendor_key = "vendor"
        await self.slots.acquire(tenant_key, identity.max_concurrent)
        vendor_slot = False
        upload_id: str | None = None
        request_created = False
        photo_count = 0
        try:
            await self.slots.acquire(vendor_key, settings.vendor_max_concurrent)
            vendor_slot = True

            raw_photos = payload.get("photos")
            if not isinstance(raw_photos, list):
                raise GatewayError(400, "invalid_photos", "photos 必须是 3–8 张环绕照片的数组。")
            photo_count = len(raw_photos)
            if not settings.min_photos <= photo_count <= settings.max_photos:
                raise GatewayError(
                    400,
                    "invalid_photos",
                    f"photos 必须包含 {settings.min_photos}–{settings.max_photos} 张环绕照片。",
                )
            if photo_count < self.backend.min_photos:
                raise GatewayError(
                    400,
                    "insufficient_photos",
                    f"当前所选重建厂商至少需要 {self.backend.min_photos} 张环绕照片，"
                    f"本次仅收到 {photo_count} 张。",
                )
            if photo_count > self.backend.max_photos:
                raise GatewayError(
                    400,
                    "too_many_photos",
                    f"当前所选重建厂商最多接受 {self.backend.max_photos} 张照片。",
                )
            _dimension(payload, "width_mm", 1200)
            _dimension(payload, "depth_mm", 600)
            _dimension(payload, "height_mm", 750)
            name = _name(payload)
            try:
                normalized = await run_in_threadpool(normalize_photos, raw_photos, settings)
            except PhotoError as exc:
                raise GatewayError(400, "invalid_photos", str(exc)) from exc

            upload_id = await run_in_threadpool(
                self.storage.create_upload,
                identity.id,
                normalized,
                now=time.time(),
                ttl=float(settings.upload_retention_seconds),
            )
            self.storage.create_request(request_id, identity.id, upload_id, photo_count)
            request_created = True

            upload_expires = int(time.time()) + settings.upload_url_ttl_seconds
            image_urls = []
            for index in range(len(normalized)):
                signature = self.storage.vault.sign(
                    "upload", f"{upload_id}:{index}", upload_expires
                )
                image_urls.append(
                    f"{settings.public_base}/internal/uploads/{upload_id}/{index}"
                    f"?exp={upload_expires}&sig={signature}"
                )

            loop = asyncio.get_running_loop()
            deadline = loop.time() + settings.request_deadline_seconds
            async with self._client() as client:
                try:
                    async with asyncio.timeout_at(deadline):
                        task = await self.backend.submit(
                            client,
                            photos=normalized,
                            image_urls=image_urls,
                            request_id=request_id,
                        )
                except TimeoutError as exc:
                    raise GatewayError(
                        504, "reconstruction_timeout", "重建未在同步时限内完成，请稍后重试。"
                    ) from exc
                if task.task_id:
                    self.storage.attach_vendor_task(request_id, task.task_id)

                interval = settings.vendor_poll_interval_seconds
                while task.status in {"queued", "running"}:
                    remaining = deadline - loop.time()
                    if remaining <= 0:
                        raise GatewayError(
                            504, "reconstruction_timeout", "重建未在同步时限内完成，请稍后重试。"
                        )
                    await asyncio.sleep(min(interval, remaining))
                    if loop.time() >= deadline:
                        raise GatewayError(
                            504, "reconstruction_timeout", "重建未在同步时限内完成，请稍后重试。"
                        )
                    try:
                        async with asyncio.timeout_at(deadline):
                            task = await self.backend.poll(client, task.task_id)
                    except TimeoutError as exc:
                        raise GatewayError(
                            504, "reconstruction_timeout", "重建未在同步时限内完成，请稍后重试。"
                        ) from exc
                    interval = min(interval * 1.5, settings.vendor_poll_max_interval_seconds)

                if task.status == "failed":
                    raise GatewayError(
                        502, "reconstruction_failed", "厂商重建失败，请检查照片质量后重试。"
                    )
                if task.status != "succeeded":
                    raise GatewayError(502, "reconstruction_failed", "厂商返回了未知的任务状态。")

                try:
                    async with asyncio.timeout_at(deadline):
                        raw_glb = await self.backend.download(
                            client, task, max_bytes=settings.max_glb_bytes
                        )
                except TimeoutError as exc:
                    raise GatewayError(
                        504, "reconstruction_timeout", "重建未在同步时限内完成，请稍后重试。"
                    ) from exc

            try:
                info = await run_in_threadpool(
                    inspect_glb,
                    raw_glb,
                    max_bytes=settings.max_glb_bytes,
                    max_triangles=settings.max_glb_triangles,
                )
            except GlbError as exc:
                raise GatewayError(
                    502, "artifact_out_of_spec", "厂商返回的产物不符合 GLB 规格，未予入库。"
                ) from exc

            artifact_id = uuid.uuid4().hex
            filename = _artifact_filename(name, artifact_id)
            record = await run_in_threadpool(
                self.storage.save_artifact,
                identity.id,
                filename,
                raw_glb,
                info.triangles,
                now=time.time(),
                ttl=settings.artifact_ttl_seconds,
            )
            signed_exp = int(record.expires_at)
            signed_url = (
                f"{settings.public_base}/v1/artifacts/{record.id}/{record.filename}"
                f"?exp={signed_exp}&sig={self.storage.vault.sign('artifact', record.id, signed_exp)}"
            )
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            self.storage.finish_request(
                request_id,
                "succeeded",
                artifact_id=record.id,
                artifact_bytes=record.size_bytes,
                elapsed_ms=elapsed_ms,
            )
            response = {
                "glb_url": signed_url,
                "license": settings.vendor_license,
                "point_count": _point_count(task.result),
                "confidence": _confidence(task.result),
                "attribution": f"用户拍摄照片；云端 3DGS 重建（{self.backend.display_name}）",
                "commercial_use": bool(settings.allow_commercial_use),
                "redistributable": bool(settings.allow_redistribution),
            }
            self._log(
                logging.INFO,
                event="reconstruction_succeeded",
                request_id=request_id,
                tenant=identity.id,
                status=200,
                elapsed_ms=elapsed_ms,
                photo_count=photo_count,
                artifact_bytes=record.size_bytes,
                triangles=info.triangles,
                vendor_task_id=task.task_id or None,
            )
            return response
        except GatewayError as exc:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            status = "timeout" if exc.status_code == 504 else "failed"
            self._finish_failure(request_id, request_created, exc.code, elapsed_ms, status=status)
            self._log(
                logging.WARNING,
                event="reconstruction_failed",
                request_id=request_id,
                tenant=identity.id,
                status=exc.status_code,
                error=exc.code,
                elapsed_ms=elapsed_ms,
                photo_count=photo_count,
            )
            raise
        except VendorError as exc:
            mapped = self._map_vendor_error(exc)
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            self._finish_failure(request_id, request_created, mapped.code, elapsed_ms)
            self._log(
                logging.WARNING,
                event="reconstruction_vendor_failed",
                request_id=request_id,
                tenant=identity.id,
                status=mapped.status_code,
                error=mapped.code,
                vendor_error=exc.code,
                elapsed_ms=elapsed_ms,
                photo_count=photo_count,
            )
            raise mapped from exc
        except Exception as exc:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            self._finish_failure(request_id, request_created, "internal_error", elapsed_ms)
            self._log(
                logging.ERROR,
                event="reconstruction_internal_error",
                request_id=request_id,
                tenant=identity.id,
                status=500,
                error="internal_error",
                exception_type=type(exc).__name__,
                elapsed_ms=elapsed_ms,
            )
            raise GatewayError(500, "internal_error", "网关内部错误，请稍后重试。") from exc
        finally:
            if upload_id is not None:
                try:
                    await run_in_threadpool(self.storage.delete_upload, upload_id)
                except Exception:
                    self._log(
                        logging.ERROR, event="upload_delete_failed", request_id=request_id
                    )
            if vendor_slot:
                await self.slots.release(vendor_key)
            await self.slots.release(tenant_key)
