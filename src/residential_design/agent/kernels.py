"""DeepSeek kernel: a direct OpenAI-compatible reasoning kernel.

The HiAgent adapter talks to a published platform agent; this one talks
straight to DeepSeek's chat-completions endpoint in JSON mode, reusing the
``DESIGN_DEEPSEEK_*`` settings the procedural-modelling path already owns.
It implements the same stateless-kernel contract as every other
:class:`~residential_design.agents.SemanticAgent`, so the runtime, memory and
tools are untouched: the kernel only proposes typed operations and prose.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import socket
import urllib.parse
from typing import Any

import httpx
from pydantic import ValidationError

from ..agents import (
    AgentError,
    SemanticAgent,
    _parse_json_object,
    _record_usage,
    deterministic_object_intents,
)
from ..config import Settings
from ..models import IntentResult
from .ops import OP_CONTRACT_VERSION, OpPlan

_SYSTEM_EXTRACT = (
    "你是住宅设计工作台的需求解析内核。把用户的自然语言需求解析为 JSON，字段必须严格符合给定的"
    " IntentResult JSON Schema；只输出 JSON 对象，不要解释。数值单位：毫米。"
)
_SYSTEM_PLAN = (
    "You are the planning kernel of a residential design workbench. "
    "Translate the user's request into typed operations on the scene. Rules: "
    "address existing pieces by asset_id from the scene snapshot whenever possible; "
    "one op per change; respect the norms block; if the request is ambiguous or lacks a "
    "target, propose no op and explain in `note`; if the request is a question or chat, "
    "return an empty ops list. "
    "When the user asks for a piece the catalog cannot serve (the norms block calls this "
    "out — e.g. 洗衣机, 冰箱), propose `model_asset` (category=appliance, a Chinese label, "
    "the room, optional size) instead of returning empty ops; the engine authors the "
    "parametric piece, places it near the plumbing and streams a progress bar. "
    "Output one JSON object matching the schema: "
    '{"ops": [...], "note": "<one short sentence>"}.'
)
_SYSTEM_REPAIR = (
    "You are the planning kernel of a residential design workbench. Some operations "
    "were rejected by the deterministic engine, or a change introduced a new design "
    "problem. Propose replacement operations that fix the causes listed. Keep every "
    "applied operation as is. Output one JSON object matching the schema: "
    '{"ops": [...], "note": "<one short sentence>"}.'
)
_SYSTEM_REPLY = (
    "You are a professional interior designer reporting what just changed in a "
    "residential design workbench. The operation results are ground truth: never claim "
    "a rejected operation was applied. When design issues are listed, explain the "
    "important ones and give concrete, standard-based advice. Answer in the user's "
    "language, concise, no invented coordinates."
)


def _validated_public_gateway(base_url: str, *, allow_private: bool = False) -> str:
    """Only http(s); the host must be public unless the operator acknowledged
    a private endpoint (campus/VPN gateways resolve to private addresses)."""
    parsed = urllib.parse.urlparse(base_url)
    host = parsed.hostname or ""
    if parsed.scheme not in {"http", "https"} or not host:
        raise AgentError(f"模型网关地址无效：{base_url!r}（仅允许 http/https）")
    if not allow_private:
        try:
            infos = socket.getaddrinfo(host, None)
        except OSError as exc:
            raise AgentError(f"无法解析模型网关地址 {host}：{exc}") from exc
        for info in infos:
            address = ipaddress.ip_address(info[4][0])
            if address.is_loopback or address.is_private or address.is_link_local or not address.is_global:
                raise AgentError(
                    f"模型网关 {host} 解析到非公网地址（{address}），已拒绝；"
                    "确认这是你自己的内网/校园网端点时，设置 DESIGN_QWEN_ALLOW_PRIVATE_ENDPOINT=true"
                )
    return base_url.rstrip("/")


class DeepSeekKernel(SemanticAgent):
    """Stateless kernel over an OpenAI-compatible chat endpoint.

    Built for DeepSeek and reused for other OpenAI-compatible gateways (the
    Qwen comparison runs): provider-specific parameters are gated — DeepSeek
    gets its `thinking` switch, other providers get plain chat completions.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        provider: str = "deepseek",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if provider == "qwen":
            key = settings.qwen_api_key.get_secret_value().strip() if settings.qwen_api_key else ""
            if not key:
                raise AgentError("未配置 DESIGN_QWEN_API_KEY，无法使用 Qwen 内核。")
            self._base_url = _validated_public_gateway(
                settings.qwen_base_url, allow_private=settings.qwen_allow_private_endpoint
            )
            self._model = settings.qwen_model
        else:
            key = settings.deepseek_api_key.get_secret_value().strip() if settings.deepseek_api_key else ""
            if not key:
                raise AgentError("未配置 DESIGN_DEEPSEEK_API_KEY，无法使用 DeepSeek 内核。")
            self._base_url = settings.deepseek_base_url.rstrip("/")
            self._model = settings.deepseek_model
        self.provider = provider
        self.settings = settings
        self._key = key
        self.transport = transport

    @property
    def source(self) -> str:
        return f"{self.provider}:{self._model}"

    @property
    def label(self) -> str:
        return self.provider

    async def probe(self) -> str:
        await self.extract("健康检查：这是一条没有住宅设计需求的探针消息。")
        return "ok"

    async def extract(self, text: str) -> IntentResult:
        raw = await self._chat_json(
            system=_SYSTEM_EXTRACT,
            user=json.dumps(
                {"schema": IntentResult.model_json_schema(), "text": text}, ensure_ascii=False
            ),
        )
        try:
            result = IntentResult.model_validate(raw)
        except ValidationError:
            # Smaller reasoning models rarely match the full IntentResult
            # schema.  Degrade to the deterministic parse of the raw text
            # (merged below) instead of failing the whole turn.
            result = IntentResult()
        # Same merge rule as the platform adapter: keep concrete parameters the
        # deterministic parser found in the raw text.
        known: dict[tuple[str, str], Any] = {}
        for item in result.object_intents:
            known.setdefault((item.category, str(item.parameters.get("action", "add"))), item)
        for item in deterministic_object_intents(text):
            key = (item.category, str(item.parameters.get("action", "add")))
            existing = known.get(key)
            if existing is None:
                result.object_intents.append(item)
                known[key] = item
            else:
                for parameter_key, parameter_value in item.parameters.items():
                    existing.parameters.setdefault(parameter_key, parameter_value)
        return result

    async def plan_operations(self, envelope: dict[str, Any]) -> dict[str, Any]:
        payload = {"contract_version": OP_CONTRACT_VERSION, "task": "plan_operations",
                   "schema": OpPlan.model_json_schema(), "input": envelope}
        return await self._chat_json(system=_SYSTEM_PLAN, user=json.dumps(payload, ensure_ascii=False))

    async def repair_operations(self, envelope: dict[str, Any]) -> dict[str, Any]:
        payload = {"contract_version": OP_CONTRACT_VERSION, "task": "repair_operations",
                   "schema": OpPlan.model_json_schema(), "input": envelope}
        return await self._chat_json(system=_SYSTEM_REPAIR, user=json.dumps(payload, ensure_ascii=False))

    async def compose_reply(self, user_text: str, context: dict[str, object]) -> str:
        answer = await self._chat(system=_SYSTEM_REPLY, user=json.dumps(
            {"user_text": user_text, "context": context}, ensure_ascii=False), json_mode=False)
        return answer.strip()

    # ------------------------------------------------------------------ internals

    async def _chat_json(self, *, system: str, user: str) -> dict[str, Any]:
        answer = await self._chat(system=system, user=user, json_mode=True)
        try:
            return _parse_json_object(answer)
        except AgentError:
            # Some models emit two concatenated objects (answer plus a stray
            # fragment) or wrap the payload in prose.  Take the first object
            # that parses cleanly, wherever it starts.
            decoder = json.JSONDecoder()
            stripped = answer.strip()
            for index, character in enumerate(stripped):
                if character != "{":
                    continue
                try:
                    value, _end = decoder.raw_decode(stripped[index:])
                except ValueError:
                    continue
                if isinstance(value, dict):
                    return value
            raise

    async def _chat(self, *, system: str, user: str, json_mode: bool) -> str:
        settings = self.settings
        body: dict[str, Any] = {
            "model": self._model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": settings.deepseek_max_tokens,
            "stream": False,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if self.provider == "deepseek":
            # DeepSeek-specific switches; other gateways may reject unknown fields.
            if settings.deepseek_thinking == "disabled":
                body["thinking"] = {"type": "disabled"}
            else:
                body["reasoning_effort"] = settings.deepseek_thinking
        url = self._base_url + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(
                    timeout=settings.deepseek_timeout_seconds,
                    transport=self.transport,
                    verify=settings.deepseek_verify_tls,
                    follow_redirects=False,
                ) as client:
                    response = await client.post(url, headers=headers, json=body)
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt == 2:
                    raise AgentError(f"DeepSeek request failed ({type(exc).__name__})") from exc
                await asyncio.sleep(0.6 * (attempt + 1))
                continue
            if response.status_code in {429, 500, 502, 503, 504} and attempt < 2:
                await asyncio.sleep(0.8 * (attempt + 1))
                continue
            if response.is_error:
                raise AgentError(f"DeepSeek returned HTTP {response.status_code}: {response.text[:200]}")
            data = response.json()
            choices = data.get("choices") or []
            content = (choices[0].get("message") or {}).get("content") if choices else None
            if not isinstance(content, str) or not content.strip():
                raise AgentError("DeepSeek response did not contain a text answer")
            _record_usage(self.source, self.label)
            return content
        raise AgentError(f"DeepSeek request failed ({type(last_error).__name__ if last_error else 'unknown'})")
