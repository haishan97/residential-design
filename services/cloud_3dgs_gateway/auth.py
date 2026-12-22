from __future__ import annotations

import asyncio
import hashlib
import hmac
import math
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from .config import ClientConfig
from .errors import GatewayError


@dataclass(frozen=True)
class ClientIdentity:
    id: str
    rate_limit_per_minute: int
    max_concurrent: int


class Authenticator:
    """Constant-time Bearer token verification against configured digests."""

    def __init__(self, clients: list[ClientConfig]) -> None:
        self._entries: list[tuple[ClientIdentity, bytes]] = []
        for client in clients:
            self._entries.append(
                (
                    ClientIdentity(
                        id=client.id,
                        rate_limit_per_minute=client.rate_limit_per_minute,
                        max_concurrent=client.max_concurrent,
                    ),
                    client.token_digest(),
                )
            )

    def authenticate(self, authorization: str | None) -> ClientIdentity:
        if not isinstance(authorization, str) or not authorization.startswith("Bearer "):
            raise GatewayError(
                401,
                "unauthorized",
                "缺少或无效的访问令牌。",
                headers={"WWW-Authenticate": "Bearer"},
            )
        token = authorization[7:].strip()
        if not token or len(token) > 4096:
            raise GatewayError(
                401,
                "unauthorized",
                "缺少或无效的访问令牌。",
                headers={"WWW-Authenticate": "Bearer"},
            )
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        matched: ClientIdentity | None = None
        # Scan every entry so timing does not reveal which tenant matched.
        for identity, expected in self._entries:
            if hmac.compare_digest(digest, expected):
                matched = identity
        if matched is None:
            raise GatewayError(
                401,
                "unauthorized",
                "缺少或无效的访问令牌。",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return matched


class RateLimiter:
    """Per-tenant sliding-window request limiter (in-process)."""

    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, identity: ClientIdentity) -> None:
        now = time.monotonic()
        window = 60.0
        with self._lock:
            events = self._events[identity.id]
            while events and events[0] <= now - window:
                events.popleft()
            if len(events) >= identity.rate_limit_per_minute:
                retry = max(1, math.ceil(window - (now - events[0])))
                raise GatewayError(
                    429,
                    "rate_limited",
                    "请求过于频繁，请稍后重试。",
                    retry_after=retry,
                )
            events.append(now)


class SlotLimiter:
    """Non-blocking concurrency slots keyed by tenant and by upstream vendor."""

    def __init__(self) -> None:
        self._active: dict[str, int] = defaultdict(int)
        self._lock = asyncio.Lock()

    async def acquire(self, key: str, limit: int, *, retry_after: int = 5) -> None:
        async with self._lock:
            if self._active[key] >= limit:
                raise GatewayError(
                    429,
                    "too_many_concurrent",
                    "并发重建任务已达上限，请稍后重试。",
                    retry_after=retry_after,
                )
            self._active[key] += 1

    async def release(self, key: str) -> None:
        async with self._lock:
            if self._active.get(key, 0) > 0:
                self._active[key] -= 1
