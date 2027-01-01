"""External semantic-agent adapters.

The project no longer ships a built-in model API client (no OpenAI/Anthropic
wire protocols, no ccSwitch/ZCode credential discovery, no user-managed API
keys).  Natural-language understanding is delegated to an external agent
published on an external agent platform and called through its
published OpenAPI.

Two implementations exist:

* ``ExternalAgentClient`` – real external agent over HTTP (HiAgent-compatible
  ``create_conversation`` + ``chat_query_v2`` blocking calls).
* ``MockSemanticAgent`` – deterministic offline double for tests only.

The external agent is used as a *stateless reasoning kernel*.  It proposes
semantic candidates, typed operations and prose; it holds no memory of its
own.  Conversation memory, the plan/run/observe loop, geometry, validation,
versioning and every write to the project store live in the deterministic
Python engine (``residential_design.agent``).
"""
from __future__ import annotations

import asyncio
import contextvars
import json
import logging
import random
import re
from abc import ABC, abstractmethod
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, Field, ValidationError

from .agent.ops import OpPlan, intents_to_ops, op_to_dict
from .cad_ingest import heuristic_semantic_result
from .config import AgentConfigurationError, Settings, require_agent_credentials
from .models import (
    CadLayerMapping,
    CadSemanticResult,
    FurnitureExtraction,
    IntentResult,
    ObjectIntent,
    ProjectContext,
)


T = TypeVar("T", bound=BaseModel)

logger = logging.getLogger(__name__)

CONTRACT_VERSION = "1.0"

# Per-call provenance and telemetry.  Concurrent requests never observe each
# other's source/model/usage through shared mutable state.
_used_source: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "agent_used_source", default=None
)
_used_model: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "agent_used_model", default=None
)
_used_telemetry: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "agent_used_telemetry", default=None
)

# Long-lived HTTP clients registered here are closed on application shutdown.
_OPEN_CLIENTS: set[httpx.AsyncClient] = set()

# Upstream bodies are small JSON documents; refuse to buffer anything bigger.
MAX_AGENT_RESPONSE_BYTES = 20 * 1024 * 1024

RETRYABLE_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})


class AgentError(RuntimeError):
    """The external agent request failed or returned an invalid contract."""


class AgentRequestError(AgentError):
    """A non-retryable external agent failure (bad key, bad request, bad contract)."""


def current_agent_usage(
    default_source: str | None, default_model: str | None
) -> tuple[str | None, str | None]:
    return _used_source.get() or default_source, _used_model.get() or default_model


def current_agent_telemetry() -> dict[str, Any]:
    return dict(_used_telemetry.get() or {})


async def aclose_agent_clients() -> None:
    for client in list(_OPEN_CLIENTS):
        await client.aclose()
    _OPEN_CLIENTS.clear()


class _CadLayerAnalysis(BaseModel):
    drawing_summary: str
    layer_mappings: list[CadLayerMapping] = Field(default_factory=list)
    detected_room_names: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class _CadCandidateSelection(BaseModel):
    recommended_candidate_id: str
    confidence: float
    reason: str
    warnings: list[str] = Field(default_factory=list)


class SemanticAgent(ABC):
    """Contract every external semantic agent adapter must satisfy."""

    @abstractmethod
    async def extract(self, text: str) -> IntentResult:
        raise NotImplementedError

    @abstractmethod
    async def probe(self) -> str:
        raise NotImplementedError

    async def analyze_cad(
        self, manifest: dict[str, object], image_data_urls: list[str]
    ) -> CadSemanticResult:
        return heuristic_semantic_result(manifest)

    async def analyze_furniture_image(
        self, image_data_url: str, *, width_mm: int, depth_mm: int, height_mm: int
    ) -> FurnitureExtraction:
        return heuristic_furniture_extraction(width_mm, depth_mm, height_mm)

    async def compose_reply(self, user_text: str, context: dict[str, object]) -> str:
        changes = context.get("changes") or "本轮没有可安全落地的确定参数"
        return f"我已结合你的问题检查当前项目。{changes}。需要精确坐标的部分仍由规则引擎生成并校验。"

    # ---- agent-runtime kernel interface -----------------------------------
    # The runtime treats the kernel as a stateless proposer: it returns a raw
    # plan (a JSON object with ``ops``) for a bounded context envelope.  The
    # runtime validates, runs and remembers; the kernel never sees more than
    # the compacted envelope and never executes anything itself.

    async def plan_operations(self, envelope: dict[str, Any]) -> dict[str, Any]:
        """Propose operations for one user turn.

        Default: route through :meth:`extract` and bridge onto the op
        protocol, so any existing adapter plans without new code.  External
        adapters override this with a dedicated task.
        """
        ops = intents_to_ops(await self.extract(str(envelope.get("user_text", ""))))
        return {"ops": [op_to_dict(op) for op in ops], "note": ""}

    async def repair_operations(self, envelope: dict[str, Any]) -> dict[str, Any]:
        """Propose replacements for rejected operations.  Default: none."""
        return {"ops": [], "note": ""}


def _reply_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {"reply": {"type": "string", "minLength": 1}},
        "required": ["reply"],
        "additionalProperties": False,
    }


class ExternalAgentClient(SemanticAgent):
    """Client for an agent published on https://agent-platform.example.com.

    Protocol (HiAgent-compatible OpenAPI):

    * ``POST {base}/create_conversation`` with ``Apikey`` header and
      ``{"UserID": ...}`` -> ``Conversation.AppConversationID``.
    * ``POST {base}/chat_query_v2`` with ``ResponseMode=blocking``,
      ``AppConversationID``, ``UserID`` and ``Query`` -> ``answer``.

    Every task uses a fresh conversation, so platform-side history can never
    leak into a call and the kernel stays stateless.  Conversation memory is
    owned by the Python runtime (``residential_design.agent.memory``), which
    decides exactly what the kernel sees.  The agent receives one JSON task
    envelope: ``{contract_version, task, schema, input}``.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        base_url: str | None = None,
        app_id: str | None = None,
        api_key: str | None = None,
        user_id: str | None = None,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
        vision_enabled: bool | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Any = asyncio.sleep,
    ) -> None:
        resolved_base, resolved_app, resolved_key, resolved_user = require_agent_credentials(
            settings
        )
        self.settings = settings
        self.base_url = (base_url or resolved_base).rstrip("/")
        self.app_id = app_id or resolved_app
        self.api_key = api_key or resolved_key
        self.user_id = user_id or resolved_user
        self.label = settings.semantic_agent_label
        self.timeout_seconds = timeout_seconds or settings.semantic_agent_timeout_seconds
        self.max_retries = (
            max_retries if max_retries is not None else settings.semantic_agent_max_retries
        )
        self.vision_enabled = (
            vision_enabled
            if vision_enabled is not None
            else settings.semantic_agent_vision_enabled
        )
        self.transport = transport
        self._sleep = sleep
        self._client_instance: httpx.AsyncClient | None = None

    @property
    def source(self) -> str:
        return f"external-agent:{self.app_id}"

    # ------------------------------------------------------------------ public API
    async def extract(self, text: str) -> IntentResult:
        raw = await self._call_json(
            task="extract_intent",
            schema=IntentResult.model_json_schema(),
            input_data={"text": text},
        )
        if "error" in raw and len(raw) <= 2:
            raise AgentError(f"External agent rejected the intent envelope: {raw.get('error')}")
        try:
            result = IntentResult.model_validate(raw)
        except ValidationError as exc:
            raise AgentError(f"External agent output violated IntentResult schema: {exc}") from exc
        deterministic = deterministic_object_intents(text)
        known: dict[tuple[str, str], ObjectIntent] = {}
        for item in result.object_intents:
            known.setdefault((item.category, str(item.parameters.get("action", "add"))), item)
        for item in deterministic:
            key = (item.category, str(item.parameters.get("action", "add")))
            existing = known.get(key)
            if existing is None:
                result.object_intents.append(item)
                known[key] = item
            else:
                # The deterministic parser found concrete parameters from the
                # raw user text (dx_mm, rotation_deg, ...) that the agent
                # omitted; merge them instead of discarding the whole intent.
                for parameter_key, parameter_value in item.parameters.items():
                    existing.parameters.setdefault(parameter_key, parameter_value)
        return result

    async def compose_reply(self, user_text: str, context: dict[str, object]) -> str:
        answer, _body = await self._call_answer(
            task="compose_reply",
            schema=_reply_schema(),
            input_data={"user_text": user_text, "context": context},
        )
        try:
            raw = _parse_json_object(answer)
        except AgentError:
            # Prose is the deliverable for this task.  If the model wrapped it
            # in a slightly malformed JSON object, recover the reply string;
            # if it answered with plain text, accept it instead of discarding
            # a valid architect reply.
            stripped = answer.strip()
            if stripped.startswith("{"):
                match = re.search(r'"reply"\s*:\s*"((?:\\.|[^"\\])*)"', stripped, re.S)
                if match:
                    try:
                        recovered = json.loads(f'"{match.group(1)}"').strip()
                    except json.JSONDecodeError:
                        recovered = (
                            match.group(1)
                            .replace("\\n", "\n")
                            .replace("\\r", "\r")
                            .replace("\\t", "\t")
                            .replace('\\"', '"')
                            .replace("\\\\", "\\")
                            .strip()
                        )
                    if recovered:
                        return recovered
                raise
            if not stripped:
                raise
            return stripped
        reply = raw.get("reply")
        if not isinstance(reply, str) or not reply.strip():
            raise AgentError("External agent reply payload has no non-empty 'reply' string")
        return reply.strip()

    async def probe(self) -> str:
        """Round-trip a minimal extraction through the published agent."""
        await self.extract("健康检查：这是一条没有住宅设计需求的探针消息。")
        return "ok"

    async def plan_operations(self, envelope: dict[str, Any]) -> dict[str, Any]:
        """Ask the kernel for an operation plan; returned raw so one malformed
        op becomes a reported rejection instead of a failed turn."""
        return await self._call_json(
            task="plan_operations",
            schema=OpPlan.model_json_schema(),
            input_data=envelope,
        )

    async def repair_operations(self, envelope: dict[str, Any]) -> dict[str, Any]:
        return await self._call_json(
            task="repair_operations",
            schema=OpPlan.model_json_schema(),
            input_data=envelope,
        )

    async def analyze_furniture_image(
        self, image_data_url: str, *, width_mm: int, depth_mm: int, height_mm: int
    ) -> FurnitureExtraction:
        if not self.vision_enabled:
            return heuristic_furniture_extraction(width_mm, depth_mm, height_mm)
        raw = await self._call_json(
            task="analyze_furniture_image",
            schema=FurnitureExtraction.model_json_schema(),
            input_data={
                "image_data_url": image_data_url,
                "given_dimensions_mm": {
                    "width_mm": width_mm,
                    "depth_mm": depth_mm,
                    "height_mm": height_mm,
                },
            },
        )
        if raw.get("unavailable"):
            raise AgentError("External agent reported vision_unavailable")
        try:
            return FurnitureExtraction.model_validate(raw)
        except ValidationError as exc:
            raise AgentError(
                f"External agent output violated FurnitureExtraction schema: {exc}"
            ) from exc

    async def analyze_cad(
        self, manifest: dict[str, object], image_data_urls: list[str]
    ) -> CadSemanticResult:
        heuristic = heuristic_semantic_result(manifest)
        compact_manifest = _compact_cad_manifest(manifest)
        warnings: list[str] = []

        layer_task = self._analyze_cad_layers(compact_manifest)
        if self.vision_enabled and image_data_urls:
            candidate_task = self._select_cad_candidate(compact_manifest, image_data_urls[:1])
        else:
            candidate_task = None
        layer_outcome: object
        candidate_outcome: object
        if candidate_task is None:
            layer_outcome = await _capture(layer_task)
            candidate_outcome = AgentError("vision disabled for external agent")
        else:
            layer_outcome, candidate_outcome = await asyncio.gather(
                _capture(layer_task), _capture(candidate_task)
            )

        if isinstance(layer_outcome, _CadLayerAnalysis):
            layer_analysis = layer_outcome
        else:
            layer_analysis = _CadLayerAnalysis(
                drawing_summary=heuristic.drawing_summary,
                layer_mappings=heuristic.layer_mappings,
                detected_room_names=heuristic.detected_room_names,
                warnings=[],
            )
            warnings.append(
                "外接智能体图层语义请求失败，已保留确定性关键字映射："
                f"{_error_label(layer_outcome)}"
            )

        if isinstance(candidate_outcome, _CadCandidateSelection):
            selection = candidate_outcome
        else:
            selection = _CadCandidateSelection(
                recommended_candidate_id=heuristic.recommended_candidate_id,
                confidence=heuristic.confidence,
                reason="外接智能体未启用视觉或视觉请求不可用，按确定性候选排序给出临时默认值。",
                warnings=[],
            )
            warnings.append(
                "候选图像请求不可用，当前推荐仅为临时默认值，必须人工确认："
                f"{_error_label(candidate_outcome)}"
            )

        result = CadSemanticResult(
            recommended_candidate_id=selection.recommended_candidate_id,
            confidence=max(0.0, min(1.0, selection.confidence)),
            drawing_summary=layer_analysis.drawing_summary,
            layer_mappings=layer_analysis.layer_mappings,
            detected_room_names=layer_analysis.detected_room_names,
            warnings=[
                *layer_analysis.warnings,
                *selection.warnings,
                f"外接智能体候选理由：{selection.reason}",
                *warnings,
                "外接智能体只做语义候选判断；坐标、实体、范围和哈希均来自 ODA/ezdxf。",
            ],
        )
        candidate_ids = {
            str(candidate.get("id"))
            for candidate in manifest.get("candidates", [])
            if isinstance(candidate, dict)
        }
        layer_names = {
            str(layer.get("name"))
            for layer in manifest.get("layers", [])
            if isinstance(layer, dict)
        }
        if result.recommended_candidate_id not in candidate_ids:
            result = result.model_copy(
                update={
                    "recommended_candidate_id": heuristic.recommended_candidate_id,
                    "confidence": heuristic.confidence,
                    "warnings": [
                        *result.warnings,
                        "外接智能体返回了候选清单外的视口，已改用确定性临时默认值。",
                    ],
                }
            )
        invalid_layers = sorted(
            {
                mapping.layer_name
                for mapping in result.layer_mappings
                if mapping.layer_name not in layer_names
            }
        )
        if invalid_layers:
            valid_mappings = [
                mapping
                for mapping in result.layer_mappings
                if mapping.layer_name in layer_names
            ]
            result = result.model_copy(
                update={
                    "layer_mappings": valid_mappings,
                    "warnings": [
                        *result.warnings,
                        f"外接智能体返回了 {len(invalid_layers)} 个清单外图层，已确定性丢弃。",
                    ],
                }
            )
        return result

    # ------------------------------------------------------------------ internals
    async def _analyze_cad_layers(self, manifest: dict[str, object]) -> _CadLayerAnalysis:
        raw = await self._call_json(
            task="analyze_cad_layers",
            schema=_CadLayerAnalysis.model_json_schema(),
            input_data={"manifest": manifest},
        )
        if raw.get("unavailable"):
            raise AgentError("External agent reported vision_unavailable")
        try:
            return _CadLayerAnalysis.model_validate(raw)
        except ValidationError as exc:
            raise AgentError(f"External agent CAD layer output violated schema: {exc}") from exc

    async def _select_cad_candidate(
        self, manifest: dict[str, object], image_data_urls: list[str]
    ) -> _CadCandidateSelection:
        if not image_data_urls:
            raise AgentError("CAD candidate contact sheet is missing")
        raw = await self._call_json(
            task="select_cad_candidate",
            schema=_CadCandidateSelection.model_json_schema(),
            input_data={
                "candidates": manifest.get("candidates", []),
                "image_data_url": image_data_urls[0],
            },
        )
        if raw.get("unavailable"):
            raise AgentError("External agent reported vision_unavailable")
        try:
            return _CadCandidateSelection.model_validate(raw)
        except ValidationError as exc:
            raise AgentError(
                f"External agent CAD candidate output violated schema: {exc}"
            ) from exc

    async def _call_json(
        self, *, task: str, schema: dict[str, Any], input_data: dict[str, Any]
    ) -> dict[str, Any]:
        answer, _body = await self._call_answer(
            task=task, schema=schema, input_data=input_data
        )
        return _parse_json_object(answer)

    async def _call_answer(
        self, *, task: str, schema: dict[str, Any], input_data: dict[str, Any]
    ) -> tuple[str, dict[str, Any]]:
        envelope = {
            "contract_version": CONTRACT_VERSION,
            "task": task,
            "schema": schema,
            "input": input_data,
        }
        query = json.dumps(envelope, ensure_ascii=False, separators=(",", ":"))
        body = await self._chat(query)
        answer = body.get("answer")
        if not isinstance(answer, str) or not answer.strip():
            raise AgentError("External agent response did not contain a text answer")
        _record_usage(self.source, self._model_label(body))
        _record_telemetry(task, body)
        return answer, body

    def _model_label(self, body: dict[str, Any]) -> str:
        version = body.get("app_version")
        return f"{self.label}@{version}" if version else self.label

    async def _chat(self, query: str) -> dict[str, Any]:
        conversation_id = await self._create_conversation()
        return await self._post_with_retry(
            f"{self.base_url}/chat_query_v2",
            {
                "ResponseMode": "blocking",
                "AppConversationID": conversation_id,
                "UserID": self.user_id,
                "Query": query,
            },
        )

    async def _create_conversation(self) -> str:
        body = await self._post_with_retry(
            f"{self.base_url}/create_conversation", {"UserID": self.user_id}
        )
        conversation = body.get("Conversation")
        if not isinstance(conversation, dict) or not conversation.get("AppConversationID"):
            raise AgentError(
                "External agent create_conversation returned no AppConversationID: "
                f"{_short_body(body)}"
            )
        return str(conversation["AppConversationID"])

    async def _post_with_retry(self, endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
        headers = {
            "Apikey": self.api_key,
            "Content-Type": "application/json",
        }
        timeout = httpx.Timeout(
            connect=10.0,
            read=self.timeout_seconds,
            write=self.timeout_seconds,
            pool=self.timeout_seconds,
        )
        client = self._http_client(timeout)
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            retry_after: float | None = None
            try:
                response = await client.post(endpoint, headers=headers, json=payload)
                if response.status_code in RETRYABLE_STATUS_CODES:
                    retry_after = _parse_retry_after(response.headers.get("retry-after"))
                    last_error = AgentError(
                        f"External agent returned HTTP {response.status_code}: "
                        f"{response.text[:500]}"
                    )
                elif response.is_error:
                    # 401/403/400/... will not succeed on retry: fail immediately.
                    raise AgentRequestError(
                        f"External agent returned HTTP {response.status_code}: "
                        f"{response.text[:500]}"
                    )
                elif len(response.content) > MAX_AGENT_RESPONSE_BYTES:
                    last_error = AgentError("External agent response exceeded the size limit")
                else:
                    body = response.json()
                    if not isinstance(body, dict):
                        last_error = AgentError("External agent returned a non-object JSON body")
                    else:
                        return body
            except (httpx.HTTPError, json.JSONDecodeError) as exc:
                last_error = exc
            if attempt >= self.max_retries:
                break
            delay = min(2**attempt, 4) + random.uniform(0, 0.5)
            if retry_after is not None:
                delay = max(delay, min(retry_after, 10.0))
            await self._sleep(delay)
        error_name = type(last_error).__name__ if last_error else "UnknownError"
        error_text = str(last_error) or repr(last_error)
        raise AgentError(f"External agent request failed ({error_name}): {error_text}") from last_error

    def _http_client(self, timeout: httpx.Timeout) -> httpx.AsyncClient:
        if self._client_instance is None:
            if not self.settings.semantic_agent_verify_tls:
                logger.warning(
                    "DESIGN_SEMANTIC_AGENT_VERIFY_TLS=false：已对外部智能体禁用 TLS 校验，"
                    "API 密钥可能被中间人截获；仅允许在隔离测试环境使用。"
                )
            self._client_instance = httpx.AsyncClient(
                timeout=timeout,
                verify=self.settings.semantic_agent_verify_tls,
                transport=self.transport,
                limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
            )
            _OPEN_CLIENTS.add(self._client_instance)
        return self._client_instance


async def _capture(awaitable: Any) -> object:
    try:
        return await awaitable
    except Exception as exc:  # surfaced as a warning by caller
        return exc


def _record_usage(source: str, model: str) -> None:
    _used_source.set(source)
    _used_model.set(model)


def _record_telemetry(task: str, body: dict[str, Any]) -> None:
    _used_telemetry.set(
        {
            "task": task,
            "total_tokens": body.get("total_tokens"),
            "input_tokens": body.get("input_tokens"),
            "output_tokens": body.get("output_tokens"),
            "latency_seconds": body.get("latency"),
            "app_version": body.get("app_version"),
            "task_id": body.get("task_id"),
        }
    )


def _parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None


def _short_body(body: dict[str, Any]) -> str:
    return json.dumps(body, ensure_ascii=False)[:300]


def _error_label(outcome: object) -> str:
    if isinstance(outcome, BaseException):
        return type(outcome).__name__
    return "invalid response"


# "向左移动200(毫米)": a move word makes the unit optional (mm is implied).
# "左边200mm": without a move word the unit is required, so "左侧3人沙发" is
# not misread as a 3 mm displacement.
_DISTANCE_RE = re.compile(
    r"(?:(左|右|上|下|北|南|前|后)\s*(?:移动|挪动|移|挪)\s*(\d+(?:\.\d+)?)\s*(毫米|mm|厘米|cm|米|m)?"
    r"|(左|右|上|下|北|南|前|后)\s*(\d+(?:\.\d+)?)\s*(毫米|mm|厘米|cm|米|m))",
    re.I,
)


_OBJECT_ALIASES = (
    ("入户防盗门", "entry_door"),
    ("入户门", "entry_door"),
    ("大门", "entry_door"),
    ("防盗门", "entry_door"),
    ("扫地机器人", "robot_vacuum_dock"),
    ("冰箱", "refrigerator"),
    ("沙发", "sofa"),
    ("衣柜", "cabinet"),
    ("柜子", "cabinet"),
    ("柜体", "cabinet"),
    ("台灯", "table_lamp"),
    ("床", "bed"),
    ("餐桌", "table"),
    ("茶几", "table"),
    ("空调", "ac"),
    ("柜机", "ac"),
    ("电视柜", "tv_cabinet"),
    ("电视", "tv"),
)


def deterministic_object_intents(text: str) -> list[ObjectIntent]:
    """Extract scene-changing commands that must not depend on agent wording."""
    intents: list[ObjectIntent] = []
    move_words = ("移动", "移到", "移至", "挪到", "挪动", "挪", "移", "放到", "放在", "旋转", "转到")
    add_words = ("增加", "添加", "新增", "加上", "放一个", "放一盏", "要一个")
    remove_words = ("删除", "删掉", "移除", "去掉", "移走")
    seen_categories: set[str] = set()
    for keyword, category in _OBJECT_ALIASES:
        if keyword not in text or category in seen_categories:
            continue
        seen_categories.add(category)
        parameters: dict[str, int | float | str | bool] = {}
        keyword_at = text.find(keyword)
        separators = "，,。；;\n"
        clause_start = max((text.rfind(separator, 0, keyword_at) for separator in separators), default=-1) + 1
        clause_ends = [text.find(separator, keyword_at) for separator in separators]
        clause_end = min((position for position in clause_ends if position >= 0), default=len(text))
        clause = text[clause_start:clause_end]
        clause_keyword_at = clause.find(keyword)
        move_distance = min(
            (abs(clause.find(word) - clause_keyword_at) for word in move_words if word in clause),
            default=10_000,
        )
        add_distance = min(
            (abs(clause.find(word) - clause_keyword_at) for word in add_words if word in clause),
            default=10_000,
        )
        is_move = move_distance < add_distance and category != "entry_door"
        parameters["action"] = "remove" if any(word in clause for word in remove_words) else ("move" if is_move else "add")

        lowered_clause = clause.casefold()
        coordinate_x = re.search(r"(?<!\d)(?:x|横坐标)\s*[=:：]?\s*(-?\d+(?:\.\d+)?)\s*(毫米|mm|米|m)?", lowered_clause, re.I)
        coordinate_y = re.search(r"(?<!\d)(?:y|纵坐标)\s*[=:：]?\s*(-?\d+(?:\.\d+)?)\s*(毫米|mm|米|m)?", lowered_clause, re.I)
        for axis, match in (("x_mm", coordinate_x), ("y_mm", coordinate_y)):
            if match:
                value = float(match.group(1))
                parameters[axis] = round(value * 1000 if match.group(2) in {"米", "m"} else value)

        distance = _DISTANCE_RE.search(lowered_clause)
        if distance:
            amount = float(distance.group(2) or distance.group(5))
            unit = distance.group(3) or distance.group(6) or "毫米"
            amount_mm = round(amount * (1000 if unit in {"米", "m"} else 10 if unit in {"厘米", "cm"} else 1))
            direction = distance.group(1) or distance.group(4)
            if direction in {"左"}:
                parameters["dx_mm"] = -amount_mm
            elif direction in {"右"}:
                parameters["dx_mm"] = amount_mm
            elif direction in {"上", "北", "后"}:
                parameters["dy_mm"] = amount_mm
            else:
                parameters["dy_mm"] = -amount_mm

        rotation = re.search(r"(?:旋转|转到|转)\s*(-?\d+(?:\.\d+)?)\s*(?:度|°)", clause)
        if rotation:
            parameters["rotation_deg"] = round(float(rotation.group(1)))
        for placement in ("靠窗", "靠墙", "居中", "左侧", "右侧"):
            if placement in clause:
                parameters["placement"] = placement
                break
        room = next((name for name in ("客厅", "主卧", "次卧", "卧室", "餐厅", "书房", "厨房") if name in clause), None)
        if room:
            parameters["room_name"] = room

        size = re.search(
            r"(?:W|宽)?\s*(\d{3,4})\s*[x×*]\s*(?:D|深)?\s*(\d{3,4})"
            r"(?:\s*[x×*]\s*(?:H|高)?\s*(\d{3,4}))?",
            clause,
            re.I,
        )
        if size and category != "entry_door":
            parameters["width_mm"] = int(size.group(1))
            parameters["depth_mm"] = int(size.group(2))
            if size.group(3):
                parameters["height_mm"] = int(size.group(3))
            width = int(size.group(1))
            if category == "sofa":
                parameters["catalog_id"] = (
                    "sofa_case_modular_2800" if width >= 2_500
                    else "sofa_case_compact_1960"
                )
            elif category == "table" and "餐桌" in clause and width >= 2_300:
                parameters["catalog_id"] = "dining_table_case_8"
            elif category == "bed":
                parameters["catalog_id"] = (
                    "bed_case_master_2300" if width >= 2_200
                    else "bed_case_guest_2120" if width >= 2_060
                    else "bed_case_guest_2000" if width >= 1_900
                    else "bed_case_guest_1800"
                )
        elif category == "sofa" and "三人" in clause:
            parameters["catalog_id"] = "sofa_3seat_modern"

        if category == "entry_door":
            entry_size = re.search(r"(\d{3,4})\s*[x×*]\s*(\d{3,4})", clause, re.I)
            parameters.update({"is_entry": True, "width_mm": int(entry_size.group(1)) if entry_size else 1100, "height_mm": int(entry_size.group(2)) if entry_size else 2200})
        elif not is_move and not any(word in text for word in add_words) and not any(
            word in clause for word in remove_words
        ):
            parameters.pop("action", None)
        intents.append(ObjectIntent(category=category, room_name=room, parameters=parameters, source_text=keyword))
    return intents


class MockSemanticAgent(SemanticAgent):
    """Predictable offline double for API development and tests."""

    async def extract(self, text: str) -> IntentResult:
        context = ProjectContext()
        area = re.search(r"(\d+(?:\.\d+)?)\s*(?:平|平方米|m2|㎡)", text, re.I)
        height = re.search(r"层高\D{0,5}(\d+(?:\.\d+)?)\s*(米|m|毫米|mm)", text, re.I)
        bathrooms = re.search(r"([一二两三四五六七八九十\d]+)\s*个?卫生间", text)
        if area:
            value = float(area.group(1))
            context.area_min_m2 = value
            context.area_max_m2 = value
        if height:
            value = float(height.group(1))
            context.floor_height_mm = int(value if height.group(2) in {"毫米", "mm"} else value * 1000)
        if "开放式厨房" in text or "开放厨房" in text:
            context.kitchen_type = "open"
        elif "封闭式厨房" in text or "封闭厨房" in text:
            context.kitchen_type = "closed"
        if "旧房" in text or "老房" in text:
            context.building_condition = "renovation"
        elif "新房" in text:
            context.building_condition = "new"
        if bathrooms:
            context.bathroom_count = _chinese_count(bathrooms.group(1))

        objects = deterministic_object_intents(text)
        return IntentResult(project_context=context, object_intents=objects)

    async def probe(self) -> str:
        return "ok"

    async def analyze_cad(
        self, manifest: dict[str, object], image_data_urls: list[str]
    ) -> CadSemanticResult:
        return heuristic_semantic_result(manifest)

    async def compose_reply(self, user_text: str, context: dict[str, object]) -> str:
        operations = context.get("operations")
        if isinstance(operations, list):
            # Agent-runtime context shape: the deterministic result block above
            # this prose already lists every operation, so the mock only adds
            # the verification statement and scene totals.
            applied = [item for item in operations if isinstance(item, dict) and item.get("status") == "applied"]
            rejected = [item for item in operations if isinstance(item, dict) and item.get("status") == "rejected"]
            counts = context.get("scene_counts")
            totals = counts if isinstance(counts, dict) else {}
            if not operations:
                # The deterministic block already states that nothing changed.
                return ""
            parts: list[str] = []
            if applied:
                parts.append(f"{len(applied)} 项变更已通过碰撞与规范校验并写入方案；")
            if rejected:
                parts.append(f"{len(rejected)} 项未执行，可按提示调整位置或用 asset_id 指定目标；")
            parts.append(
                f"场景现有 {totals.get('assets', 0)} 件家具、{totals.get('rooms', 0)} 个房间、"
                f"{totals.get('mep_points', 0)} 个水电点位。"
            )
            return "".join(parts)
        changes = str(context.get("changes") or "未提取到需要修改的确定参数")
        scene = context.get("scene", {})
        if isinstance(scene, dict):
            return (
                f"我已结合你的问题检查项目。{changes}。需要精确坐标的部分仍由规则引擎生成并校验。"
            )
        return f"我已结合你的问题检查项目。{changes}。"


def build_semantic_agent(settings: Settings) -> SemanticAgent:
    if settings.agent_mode == "mock":
        return MockSemanticAgent()
    if settings.agent_mode == "external":
        require_agent_credentials(settings)
        return ExternalAgentClient(settings)
    if settings.agent_mode in {"deepseek", "qwen"}:
        # Imported lazily: the kernel module imports this module for the base
        # class and the shared helpers.  "qwen" reuses the same OpenAI-
        # compatible kernel with the Qwen gateway settings.
        from .agent.kernels import DeepSeekKernel

        return DeepSeekKernel(settings, provider=settings.agent_mode)
    raise AgentConfigurationError(f"Unsupported agent mode: {settings.agent_mode}")


def _compact_cad_manifest(manifest: dict[str, object]) -> dict[str, object]:
    source = manifest.get("source", {})
    compact_source = {}
    if isinstance(source, dict):
        compact_source = {
            key: source[key]
            for key in ("filename", "dxf_version", "audit_errors")
            if key in source
        }

    layers = [
        layer for layer in manifest.get("layers", []) if isinstance(layer, dict)
    ]
    semantic_tokens = (
        "wall", "door", "window", "dim", "furn", "fixture", "toilet",
        "column", "beam", "struct", "text", "anno", "墙", "门", "窗",
        "尺寸", "标注", "家具", "洁具", "柱", "梁", "结构", "文字",
    )
    selected_layers: list[dict[str, object]] = []
    selected_names: set[str] = set()
    for layer in layers:
        name = str(layer.get("name", ""))
        folded = name.casefold()
        if any(token in folded for token in semantic_tokens):
            selected_layers.append(layer)
            selected_names.add(name)
        if len(selected_layers) >= 56:
            break
    for layer in layers:
        name = str(layer.get("name", ""))
        if name not in selected_names:
            selected_layers.append(layer)
            selected_names.add(name)
        if len(selected_layers) >= 56:
            break

    raw_texts = [
        str(value).strip()
        for value in manifest.get("text_samples", [])
        if str(value).strip()
    ]
    drawing_tokens = (
        "平面", "布置", "客厅", "餐厅", "卧室", "书房", "厨房", "卫生间",
        "阳台", "立面", "节点", "大样", "plan", "layout", "elevation",
    )
    priority_texts = [
        value for value in raw_texts if any(token in value.casefold() for token in drawing_tokens)
    ]
    remaining_texts = [value for value in raw_texts if value not in priority_texts]
    compact_texts = list(dict.fromkeys(priority_texts + remaining_texts))[:72]

    return {
        "source": compact_source,
        "candidates": manifest.get("candidates", []),
        "layers": selected_layers,
        "blocks": manifest.get("blocks", [])[:48],
        "text_samples": [value[:120] for value in compact_texts],
    }


def _parse_json_object(text: str) -> dict[str, Any]:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped, flags=re.I)
        stripped = re.sub(r"\s*```$", "", stripped)
    try:
        value = json.loads(stripped)
    except json.JSONDecodeError:
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start < 0 or end <= start:
            raise AgentError("External agent output did not contain a JSON object") from None
        try:
            value = json.loads(stripped[start : end + 1])
        except json.JSONDecodeError as exc:
            raise AgentError(f"External agent returned invalid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise AgentError("External agent output JSON must be an object")
    return value


def heuristic_furniture_extraction(
    width_mm: int, depth_mm: int, height_mm: int
) -> FurnitureExtraction:
    """Deterministic fallback when no external vision result is available."""
    if width_mm >= 1400 and height_mm <= 1000:
        category = "sofa"
    elif height_mm >= 1100 and width_mm <= 1200:
        category = "cabinet"
    elif height_mm <= 520 and width_mm >= 700:
        category = "table"
    elif width_mm <= 900:
        category = "chair"
    else:
        category = "table"
    return FurnitureExtraction(
        category=category,
        style_label="客户参考图款式",
        primary_color_hex="#8f8f8b",
        secondary_color_hex="#5d3826",
        upholstery="fabric",
        cushion_count=3,
        arm_style="square",
        leg_style="wood",
        notes="确定性启发式：外接智能体未提供视觉结果，按客户给定尺寸推断的保守默认参数，颜色以实际到货为准。",
    )


def _chinese_count(value: str) -> int:
    if value.isdigit():
        return int(value)
    mapping = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5}
    return mapping.get(value, 1)
