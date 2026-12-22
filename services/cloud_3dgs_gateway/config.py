from __future__ import annotations

import base64
import binascii
import hashlib
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .errors import ConfigError

ALLOWED_LICENSES = frozenset(
    {"CC0-1.0", "CC-BY-4.0", "Project-Internal-Demo-1.0", "User-Provided-1.0"}
)
_PLACEHOLDER_HOSTS = frozenset({"example.com", "example.org", "example.net", "localhost"})
_PLACEHOLDER_SUFFIXES = (".example", ".invalid", ".test", ".local")


class ClientConfig(BaseModel):
    """One inbound API consumer (the project side is one tenant)."""

    id: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    token: SecretStr | None = None
    token_sha256: str | None = None
    rate_limit_per_minute: int = Field(default=30, ge=1, le=100_000)
    max_concurrent: int = Field(default=2, ge=1, le=64)

    @field_validator("token_sha256")
    @classmethod
    def _check_sha256(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower()
        if len(normalized) != 64:
            raise ValueError("token_sha256 must be 64 hexadecimal characters")
        try:
            bytes.fromhex(normalized)
        except ValueError as exc:
            raise ValueError("token_sha256 must be hexadecimal") from exc
        return normalized

    def token_digest(self) -> bytes:
        if self.token is not None and self.token.get_secret_value().strip():
            return hashlib.sha256(self.token.get_secret_value().strip().encode("utf-8")).digest()
        if self.token_sha256:
            return bytes.fromhex(self.token_sha256)
        raise ConfigError(f"client {self.id!r} has neither token nor token_sha256")


class GatewaySettings(BaseSettings):
    """Runtime configuration, read from ``GATEWAY_*`` environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="GATEWAY_", extra="ignore", case_sensitive=False
    )

    environment: Literal["production", "development", "test"] = "production"
    data_dir: Path = Path("data/runtime/3dgs_gateway")
    public_base_url: str = "https://3dgs-gateway.invalid"
    encryption_key: SecretStr | None = None
    clients: list[ClientConfig] = Field(default_factory=list)

    # Upstream vendor selection: generic (suggested three-stage contract),
    # kiri (KIRI Engine 3DGS pilot adapter) or mock (local contract
    # verification only; rejected in production).
    vendor: Literal["generic", "kiri", "mock"] = "generic"
    vendor_base_url: str = ""
    vendor_api_key: SecretStr | None = None
    vendor_display_name: str = "云端 3DGS 重建服务"
    vendor_license: str = "User-Provided-1.0"
    allow_commercial_use: bool = False
    allow_redistribution: bool = False
    vendor_timeout_seconds: float = Field(default=20.0, gt=0, le=110)
    vendor_max_retries: int = Field(default=2, ge=0, le=5)
    vendor_retry_backoff_seconds: float = Field(default=0.5, ge=0, le=10)
    vendor_poll_interval_seconds: float = Field(default=1.0, gt=0, le=30)
    vendor_poll_max_interval_seconds: float = Field(default=4.0, gt=0, le=60)
    vendor_submit_path: str = "/v1/reconstructions"
    vendor_status_path: str = "/v1/reconstructions/{task_id}"
    vendor_max_concurrent: int = Field(default=2, ge=1, le=64)
    vendor_download_max_bytes: int = Field(default=134_217_728, ge=1_048_576, le=536_870_912)

    # Contract limits (project side: 3–8 photos, >=32 MB request body, <120 s).
    request_deadline_seconds: float = Field(default=112.0, gt=0.05, le=118)
    min_photos: int = Field(default=3, ge=1, le=300)
    max_photos: int = Field(default=8, ge=1, le=300)
    max_request_bytes: int = Field(default=50_331_648, ge=1024)  # 48 MiB
    max_photo_bytes: int = Field(default=12_582_912, ge=1024)  # 12 MiB decoded
    max_total_photo_bytes: int = Field(default=33_554_432, ge=1024)  # 32 MiB decoded
    max_image_pixels: int = Field(default=40_000_000, ge=10_000)
    normalized_max_edge: int = Field(default=2048, ge=256, le=8192)
    normalized_jpeg_quality: int = Field(default=88, ge=40, le=100)

    max_glb_bytes: int = Field(default=67_108_864, ge=1024)  # 64 MiB
    max_glb_triangles: int = Field(default=500_000, ge=1)
    artifact_ttl_seconds: int = Field(default=2_592_000, ge=60)  # 30 days
    upload_url_ttl_seconds: int = Field(default=900, ge=30, le=3600)
    upload_retention_seconds: int = Field(default=604_800, ge=60)  # crash-sweeper max 7 d
    cleanup_interval_seconds: float = Field(default=3600.0, ge=0.05)

    # Local mock-vendor behaviour (never used in production).
    mock_vendor_delay_seconds: float = Field(default=0.05, ge=0, le=10)

    def master_key(self) -> bytes:
        if self.encryption_key is None:
            raise ConfigError("GATEWAY_ENCRYPTION_KEY is required")
        raw = self.encryption_key.get_secret_value().strip()
        try:
            key = base64.b64decode(raw, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ConfigError("GATEWAY_ENCRYPTION_KEY must be base64") from exc
        if len(key) != 32:
            raise ConfigError("GATEWAY_ENCRYPTION_KEY must decode to exactly 32 bytes")
        return key

    def validate_for_startup(self) -> None:
        self.master_key()
        if not self.clients:
            raise ConfigError("GATEWAY_CLIENTS must configure at least one client")
        ids: set[str] = set()
        digests: set[bytes] = set()
        for client in self.clients:
            if client.id in ids:
                raise ConfigError("duplicate gateway client id")
            ids.add(client.id)
            digest = client.token_digest()
            if digest in digests:
                raise ConfigError("duplicate gateway client token")
            digests.add(digest)
            if len(client.token_digest()) != 32:
                raise ConfigError("gateway client token digest must be SHA-256")
            if (
                client.token is not None
                and client.token_sha256
                and client.token_digest() != bytes.fromhex(client.token_sha256)
            ):
                raise ConfigError("client token does not match token_sha256")
        if not self.min_photos <= self.max_photos:
            raise ConfigError("GATEWAY_MIN_PHOTOS must not exceed GATEWAY_MAX_PHOTOS")
        if self.vendor_poll_max_interval_seconds < self.vendor_poll_interval_seconds:
            raise ConfigError("GATEWAY_VENDOR_POLL_MAX_INTERVAL_SECONDS is smaller than poll interval")
        if self.vendor_license not in ALLOWED_LICENSES:
            raise ConfigError("GATEWAY_VENDOR_LICENSE is not in the allowed license set")
        if self.allow_redistribution and not self.allow_commercial_use:
            raise ConfigError("redistribution cannot be enabled without commercial use")

        base = self.public_base_url.rstrip("/")
        parts = urlsplit(base)
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
            raise ConfigError("GATEWAY_PUBLIC_BASE_URL must be a plain https origin")
        if parts.query or parts.fragment:
            raise ConfigError("GATEWAY_PUBLIC_BASE_URL must not contain a query or fragment")

        if self.environment == "production":
            host = parts.hostname.casefold()
            if host in _PLACEHOLDER_HOSTS or host.endswith(_PLACEHOLDER_SUFFIXES):
                raise ConfigError("GATEWAY_PUBLIC_BASE_URL is still a placeholder")
            if self.vendor == "mock":
                raise ConfigError("the mock vendor is forbidden in production")
            if self.vendor in {"generic", "kiri"}:
                vendor_url = self.vendor_base_url.rstrip("/")
                if self.vendor == "kiri" and not vendor_url:
                    vendor_url = "https://api.kiriengine.app/api/v1/open"
                vparts = urlsplit(vendor_url)
                vhost = (vparts.hostname or "").casefold()
                if (
                    vparts.scheme != "https"
                    or not vhost
                    or vparts.username
                    or vparts.password
                    or vhost in _PLACEHOLDER_HOSTS
                    or vhost.endswith(_PLACEHOLDER_SUFFIXES)
                ):
                    raise ConfigError("GATEWAY_VENDOR_BASE_URL must be a real https vendor URL")
                if self.vendor_api_key is None or not self.vendor_api_key.get_secret_value().strip():
                    raise ConfigError("GATEWAY_VENDOR_API_KEY is required")
        if self.vendor == "kiri":
            if self.min_photos < 20:
                raise ConfigError(
                    "KIRI 3DGS requires at least 20 photos: set GATEWAY_MIN_PHOTOS=20 "
                    "(the frozen 3–8 photo contract cannot use this vendor)"
                )
            if self.max_photos < self.min_photos or self.max_photos > 300:
                raise ConfigError("KIRI 3DGS accepts 20–300 photos: set GATEWAY_MAX_PHOTOS<=300")
            if self.vendor_api_key is None or not self.vendor_api_key.get_secret_value().strip():
                raise ConfigError("GATEWAY_VENDOR_API_KEY is required for KIRI")
        if self.vendor in {"generic", "kiri"} and self.vendor_base_url:
            vparts = urlsplit(self.vendor_base_url)
            if vparts.scheme != "https" or not vparts.hostname:
                raise ConfigError("GATEWAY_VENDOR_BASE_URL must be https")
        if self.vendor_submit_path and not self.vendor_submit_path.startswith("/"):
            raise ConfigError("GATEWAY_VENDOR_SUBMIT_PATH must start with /")
        if self.vendor_status_path and not self.vendor_status_path.startswith("/"):
            raise ConfigError("GATEWAY_VENDOR_STATUS_PATH must start with /")

    @property
    def public_base(self) -> str:
        return self.public_base_url.rstrip("/")
