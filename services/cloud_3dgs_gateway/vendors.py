from __future__ import annotations

import asyncio
import ipaddress
import json
import socket
import struct
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import quote, urljoin, urlsplit

import httpx

from .config import GatewaySettings
from .errors import ConfigError
from .glb import GlbError, extract_glb_from_zip


class VendorError(Exception):
    """Upstream failure. Messages are internal; codes are mapped to safe HTTP errors."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.retry_after = retry_after


@dataclass
class VendorTask:
    task_id: str
    status: str = "queued"  # queued | running | succeeded | failed
    progress: float = 0.0
    result: dict[str, Any] = field(default_factory=dict)


class VendorBackend(Protocol):
    display_name: str
    min_photos: int
    max_photos: int

    async def submit(
        self,
        client: httpx.AsyncClient,
        *,
        photos: list[bytes],
        image_urls: list[str],
        request_id: str,
    ) -> VendorTask: ...

    async def poll(self, client: httpx.AsyncClient, task_id: str) -> VendorTask: ...

    async def download(
        self, client: httpx.AsyncClient, task: VendorTask, *, max_bytes: int
    ) -> bytes: ...


def _reject_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> None:
    if (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_multicast
        or address.is_unspecified
    ):
        raise VendorError("vendor_unsafe_url", f"address is not public: {address}")


def validate_public_https_url(url: str) -> str:
    """SSRF guard for vendor-supplied artifact URLs."""

    try:
        parsed = urlsplit(url)
    except ValueError as exc:
        raise VendorError("vendor_unsafe_url", "malformed URL") from exc
    if parsed.scheme != "https":
        raise VendorError("vendor_unsafe_url", "only https is accepted for artifacts")
    if not parsed.hostname or parsed.username or parsed.password:
        raise VendorError("vendor_unsafe_url", "URL must have a public host and no credentials")
    hostname = parsed.hostname.rstrip(".").casefold()
    if hostname in {"localhost", "localhost.localdomain"} or hostname.endswith(".local"):
        raise VendorError("vendor_unsafe_url", "localhost is not allowed")
    try:
        literal: ipaddress.IPv4Address | ipaddress.IPv6Address | None = ipaddress.ip_address(
            hostname
        )
    except ValueError:
        literal = None
    if literal is not None:
        _reject_address(literal)
        return url
    port = parsed.port or 443
    try:
        addresses = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise VendorError("vendor_unsafe_url", f"cannot resolve host: {hostname}") from exc
    if not addresses:
        raise VendorError("vendor_unsafe_url", f"cannot resolve host: {hostname}")
    for info in addresses:
        _reject_address(ipaddress.ip_address(info[4][0]))
    return url


async def download_public(
    client: httpx.AsyncClient, url: str, *, max_bytes: int, max_redirects: int = 3
) -> bytes:
    """Download a public HTTPS artifact with per-hop SSRF validation and a byte cap."""

    current = url
    for _ in range(max_redirects + 1):
        validate_public_https_url(current)
        try:
            async with client.stream("GET", current, follow_redirects=False) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location")
                    if not location:
                        raise VendorError("vendor_bad_response", "redirect without location")
                    current = urljoin(current, location)
                    continue
                if response.status_code != 200:
                    raise VendorError(
                        "vendor_download_failed",
                        f"artifact download returned {response.status_code}",
                        retryable=response.status_code == 429 or response.status_code >= 500,
                    )
                declared = response.headers.get("content-length")
                if declared is not None:
                    try:
                        if int(declared) > max_bytes:
                            raise VendorError("vendor_artifact_too_large", "artifact too large")
                    except ValueError:
                        pass
                buffer = bytearray()
                async for chunk in response.aiter_bytes():
                    buffer.extend(chunk)
                    if len(buffer) > max_bytes:
                        raise VendorError("vendor_artifact_too_large", "artifact too large")
                return bytes(buffer)
        except httpx.TimeoutException as exc:
            raise VendorError("vendor_timeout", "artifact download timed out", retryable=True) from exc
        except httpx.TransportError as exc:
            raise VendorError("vendor_unavailable", "artifact download failed", retryable=True) from exc
    raise VendorError("vendor_bad_response", "too many redirects")


def _retry_after_seconds(response: httpx.Response) -> int | None:
    raw = response.headers.get("retry-after")
    if raw is None:
        return None
    try:
        return max(0, int(float(raw.strip())))
    except ValueError:
        return None


class GenericHttpVendor:
    """Adapter for the suggested submit / poll / download vendor contract."""

    min_photos = 3
    max_photos = 8

    def __init__(self, settings: GatewaySettings) -> None:
        if not settings.vendor_base_url:
            raise ConfigError("GATEWAY_VENDOR_BASE_URL is required for the generic vendor")
        self.base_url = settings.vendor_base_url.rstrip("/")
        self.api_key = settings.vendor_api_key.get_secret_value() if settings.vendor_api_key else ""
        self.submit_path = settings.vendor_submit_path
        self.status_path = settings.vendor_status_path
        self.display_name = settings.vendor_display_name
        self.max_retries = settings.vendor_max_retries
        self.backoff = settings.vendor_retry_backoff_seconds

    def _headers(self, request_id: str | None = None) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if request_id:
            headers["Idempotency-Key"] = request_id
        return headers

    async def _request(self, client: httpx.AsyncClient, method: str, url: str, **kwargs: Any) -> httpx.Response:
        attempt = 0
        while True:
            error: VendorError | None = None
            retry_after: int | None = None
            try:
                response = await client.request(method, url, **kwargs)
            except httpx.TimeoutException as exc:
                error = VendorError("vendor_timeout", "vendor request timed out", retryable=True)
                error.__cause__ = exc
            except httpx.TransportError as exc:
                error = VendorError("vendor_unavailable", "vendor transport failed", retryable=True)
                error.__cause__ = exc
            else:
                status = response.status_code
                if status == 429 or status >= 500:
                    retry_after = _retry_after_seconds(response)
                    error = VendorError(
                        "vendor_busy" if status == 429 else "vendor_unavailable",
                        f"vendor returned {status}",
                        retryable=True,
                        retry_after=retry_after,
                    )
                elif status in {401, 403}:
                    raise VendorError("vendor_auth_failed", f"vendor rejected credentials ({status})")
                elif status >= 400:
                    raise VendorError("vendor_rejected", f"vendor rejected request ({status})")
                else:
                    return response
            if attempt >= self.max_retries:
                if error is not None:
                    raise error
                raise VendorError("vendor_unavailable", "vendor request failed")
            delay = self.backoff * (2**attempt)
            if retry_after is not None:
                delay = max(delay, float(retry_after))
            await asyncio.sleep(min(delay, 10.0))
            attempt += 1

    @staticmethod
    def _parse_task(data: Any, *, default_status: str = "queued") -> VendorTask:
        if not isinstance(data, dict):
            raise VendorError("vendor_bad_response", "vendor response is not an object")
        task_id = data.get("task_id") or data.get("id") or data.get("job_id")
        raw_status = data.get("status", default_status)
        status_text = str(raw_status or "").strip().casefold()
        mapping = {
            "queued": "queued",
            "pending": "queued",
            "waiting": "queued",
            "running": "running",
            "processing": "running",
            "in_progress": "running",
            "succeeded": "succeeded",
            "success": "succeeded",
            "completed": "succeeded",
            "complete": "succeeded",
            "done": "succeeded",
            "failed": "failed",
            "error": "failed",
            "canceled": "failed",
            "cancelled": "failed",
        }
        status = mapping.get(status_text)
        if status is None:
            raise VendorError("vendor_bad_response", "unknown vendor task status")
        if not isinstance(task_id, str) or not task_id.strip():
            if status != "succeeded":
                raise VendorError("vendor_bad_response", "vendor response has no task id")
            task_id = ""
        try:
            progress = float(data.get("progress") or 0.0)
        except (TypeError, ValueError):
            progress = 0.0
        progress = max(0.0, min(1.0, progress))
        result = data.get("result")
        return VendorTask(
            task_id=task_id.strip(),
            status=status,
            progress=progress,
            result=result if isinstance(result, dict) else {},
        )

    @staticmethod
    def _json(response: httpx.Response) -> Any:
        try:
            return response.json()
        except ValueError as exc:
            raise VendorError("vendor_bad_response", "vendor returned non-JSON") from exc

    async def submit(
        self,
        client: httpx.AsyncClient,
        *,
        photos: list[bytes],
        image_urls: list[str],
        request_id: str,
    ) -> VendorTask:
        payload = {
            "images": image_urls,
            "object": "furniture",
            "output_format": "glb",
            "texture": True,
            "external_id": request_id,
        }
        response = await self._request(
            client,
            "POST",
            self.base_url + self.submit_path,
            headers={**self._headers(request_id), "Content-Type": "application/json"},
            json=payload,
        )
        return self._parse_task(self._json(response))

    async def poll(self, client: httpx.AsyncClient, task_id: str) -> VendorTask:
        path = self.status_path.replace("{task_id}", quote(task_id, safe=""))
        response = await self._request(
            client, "GET", self.base_url + path, headers=self._headers()
        )
        return self._parse_task(self._json(response), default_status="")

    async def download(
        self, client: httpx.AsyncClient, task: VendorTask, *, max_bytes: int
    ) -> bytes:
        glb_url = task.result.get("glb_url")
        if not isinstance(glb_url, str) or not glb_url:
            raise VendorError("vendor_missing_glb", "vendor result has no glb_url")
        last_error: VendorError | None = None
        for attempt in range(self.max_retries + 1):
            try:
                return await download_public(client, glb_url, max_bytes=max_bytes)
            except VendorError as exc:
                last_error = exc
                if not exc.retryable or attempt >= self.max_retries:
                    raise
                await asyncio.sleep(min(self.backoff * (2**attempt), 10.0))
        raise last_error or VendorError("vendor_download_failed", "artifact download failed")


def build_demo_glb() -> bytes:
    """A minimal valid glTF 2.0 binary triangle for contract tests only."""

    positions = struct.pack("<9f", -0.5, 0.0, 0.0, 0.5, 0.0, 0.0, 0.0, 0.5, 0.5)
    indices = struct.pack("<3H", 0, 1, 2) + b"\x00\x00"
    binary = positions + indices
    document = {
        "asset": {
            "version": "2.0",
            "generator": "Residential Design gateway mock vendor (contract test only)",
        },
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [
            {
                "name": "contract_test_triangle",
                "primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "mode": 4}],
            }
        ],
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(positions), "target": 34962},
            {"buffer": 0, "byteOffset": len(positions), "byteLength": 6, "target": 34963},
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": 3,
                "type": "VEC3",
                "min": [-0.5, 0.0, 0.0],
                "max": [0.5, 0.5, 0.5],
            },
            {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
        ],
    }
    json_bytes = json.dumps(document, separators=(",", ":")).encode("utf-8")
    json_bytes += b" " * ((4 - len(json_bytes) % 4) % 4)
    total = 12 + 8 + len(json_bytes) + 8 + len(binary)
    return (
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<II", len(json_bytes), 0x4E4F534A)
        + json_bytes
        + struct.pack("<II", len(binary), 0x004E4942)
        + binary
    )


class MockVendor:
    """In-process fake vendor for contract tests and local UI wiring.

    It returns a synthetic triangle, not a reconstructed Gaussian splat. The
    production configuration rejects this backend.
    """

    min_photos = 3
    max_photos = 8

    def __init__(
        self,
        *,
        delay: float = 0.05,
        polls_until_done: int = 1,
        never_complete: bool = False,
        fail: bool = False,
        glb_bytes: bytes | None = None,
    ) -> None:
        self.display_name = "联调仿真后端（非真实 3DGS 重建）"
        self.delay = delay
        self.polls_until_done = max(1, polls_until_done)
        self.never_complete = never_complete
        self.fail = fail
        self.glb_bytes = glb_bytes if glb_bytes is not None else build_demo_glb()
        self._polls: dict[str, int] = {}
        self.submissions: list[dict[str, Any]] = []

    async def submit(
        self,
        client: httpx.AsyncClient,
        *,
        photos: list[bytes],
        image_urls: list[str],
        request_id: str,
    ) -> VendorTask:
        if self.delay:
            await asyncio.sleep(self.delay)
        self.submissions.append(
            {"request_id": request_id, "photos": len(photos), "image_urls": list(image_urls)}
        )
        task_id = f"mock_{request_id}"
        self._polls[task_id] = 0
        return VendorTask(task_id=task_id, status="queued", progress=0.0)

    async def poll(self, client: httpx.AsyncClient, task_id: str) -> VendorTask:
        if self.delay:
            await asyncio.sleep(self.delay)
        count = self._polls.get(task_id, 0) + 1
        self._polls[task_id] = count
        if self.never_complete:
            return VendorTask(task_id=task_id, status="running", progress=0.5)
        if self.fail:
            return VendorTask(task_id=task_id, status="failed", progress=0.2)
        if count < self.polls_until_done:
            return VendorTask(
                task_id=task_id, status="running", progress=min(0.9, count / self.polls_until_done)
            )
        return VendorTask(
            task_id=task_id,
            status="succeeded",
            progress=1.0,
            result={"point_count": 3, "confidence": 0.0, "glb_bytes": self.glb_bytes},
        )

    async def download(
        self, client: httpx.AsyncClient, task: VendorTask, *, max_bytes: int
    ) -> bytes:
        data = task.result.get("glb_bytes")
        if not isinstance(data, bytes):
            raise VendorError("vendor_missing_glb", "mock result has no bytes")
        return data[: max_bytes + 1]


class KiriVendor(GenericHttpVendor):
    """KIRI Engine 3DGS Scan adapter (pilot; needs a live smoke test with a real key).

    Official docs: https://docs.kiriengine.app/3dgs-scan/image-upload/
    KIRI requires 20–300 images, which is incompatible with the frozen project
    contract of 3–8 photos. The gateway refuses to start in KIRI mode unless
    the photo limits are widened accordingly.
    """

    min_photos = 20
    max_photos = 300
    DEFAULT_BASE = "https://api.kiriengine.app/api/v1/open"

    def __init__(self, settings: GatewaySettings) -> None:
        self.base_url = (settings.vendor_base_url or self.DEFAULT_BASE).rstrip("/")
        self.api_key = settings.vendor_api_key.get_secret_value() if settings.vendor_api_key else ""
        if not self.api_key:
            raise ConfigError("GATEWAY_VENDOR_API_KEY is required for KIRI")
        self.display_name = settings.vendor_display_name
        self.max_retries = settings.vendor_max_retries
        self.backoff = settings.vendor_retry_backoff_seconds
        self.archive_max_bytes = settings.vendor_download_max_bytes

    @staticmethod
    def _kiri_json(response: httpx.Response) -> dict[str, Any]:
        try:
            payload = response.json()
        except ValueError as exc:
            raise VendorError("vendor_bad_response", "KIRI returned non-JSON") from exc
        if not isinstance(payload, dict) or payload.get("ok") is not True or payload.get("code") != 0:
            raise VendorError("vendor_bad_response", "KIRI response was not ok")
        data = payload.get("data")
        if not isinstance(data, dict):
            raise VendorError("vendor_bad_response", "KIRI response has no data")
        return data

    async def submit(
        self,
        client: httpx.AsyncClient,
        *,
        photos: list[bytes],
        image_urls: list[str],
        request_id: str,
    ) -> VendorTask:
        files = [
            ("imagesFiles", (f"{index:03d}.jpg", photo, "image/jpeg"))
            for index, photo in enumerate(photos)
        ]
        response = await self._request(
            client,
            "POST",
            self.base_url + "/3dgs/image",
            headers={**self._headers(request_id), "Accept": "application/json"},
            data={"isMesh": "1", "isMask": "0", "fileFormat": "glb"},
            files=files,
        )
        data = self._kiri_json(response)
        serialize = data.get("serialize")
        if not isinstance(serialize, str) or not serialize:
            raise VendorError("vendor_bad_response", "KIRI response has no serialize id")
        return VendorTask(task_id=serialize, status="queued", progress=0.0)

    async def poll(self, client: httpx.AsyncClient, task_id: str) -> VendorTask:
        response = await self._request(
            client,
            "GET",
            self.base_url + "/model/getStatus",
            params={"serialize": task_id},
            headers=self._headers(),
        )
        data = self._kiri_json(response)
        raw = data.get("status")
        mapping = {-1: "queued", 3: "queued", 0: "running", 2: "succeeded", 1: "failed", 4: "failed"}
        if isinstance(raw, bool) or not isinstance(raw, int) or raw not in mapping:
            raise VendorError("vendor_bad_response", "KIRI returned an unknown status")
        status = mapping[raw]
        progress = 1.0 if status == "succeeded" else 0.0
        return VendorTask(task_id=task_id, status=status, progress=progress, result={})

    async def download(
        self, client: httpx.AsyncClient, task: VendorTask, *, max_bytes: int
    ) -> bytes:
        last_error: VendorError | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = await self._request(
                    client,
                    "GET",
                    self.base_url + "/model/getModelZip",
                    params={"serialize": task.task_id},
                    headers=self._headers(),
                )
                data = self._kiri_json(response)
                model_url = data.get("modelUrl")
                if not isinstance(model_url, str) or not model_url:
                    raise VendorError("vendor_missing_glb", "KIRI returned no modelUrl")
                archive = await download_public(
                    client, model_url, max_bytes=self.archive_max_bytes
                )
                if archive[:4] == b"glTF":
                    return archive[: max_bytes + 1]
                try:
                    return extract_glb_from_zip(archive, max_member_bytes=max_bytes)
                except GlbError as exc:
                    raise VendorError("vendor_missing_glb", str(exc)) from exc
            except VendorError as exc:
                last_error = exc
                if not exc.retryable or attempt >= self.max_retries:
                    raise
                await asyncio.sleep(min(self.backoff * (2**attempt), 10.0))
        raise last_error or VendorError("vendor_download_failed", "KIRI download failed")


def build_backend(settings: GatewaySettings) -> VendorBackend:
    if settings.vendor == "mock":
        return MockVendor(delay=settings.mock_vendor_delay_seconds)
    if settings.vendor == "kiri":
        return KiriVendor(settings)
    return GenericHttpVendor(settings)
