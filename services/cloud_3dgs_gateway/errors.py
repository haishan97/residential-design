from __future__ import annotations

from typing import Any


class ConfigError(ValueError):
    """Gateway configuration is incomplete or unsafe for the selected mode."""


class GatewayError(Exception):
    """A safe, client-facing gateway failure.

    ``message`` is returned to the caller and must never contain tokens,
    raw photos, base64 payloads, user names or upstream response bodies.
    """

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        retry_after: int | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.retry_after = retry_after
        self.headers = dict(headers or {})

    def body(self, request_id: str) -> dict[str, Any]:
        return {"error": self.code, "message": self.message, "request_id": request_id}
