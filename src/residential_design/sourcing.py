"""Brand-driven product sourcing and 3D modelling request registration.

This module is deliberately honest about what it knows:

* the bundled catalogue is a *public search snapshot* (2026-12-22) of real
  products; prices, stock and dimensions can change and nothing in it is an
  authorized 3D asset;
* external search connectors only parse public search-result snippets.  Values
  that cannot be extracted deterministically stay ``None``;
* modelling requests are registrations only.  No real 3D model is generated
  here, and a ``parametric_placeholder`` request never pretends otherwise.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import tempfile
import threading
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PACKAGE_DATA_DIR = Path(__file__).with_name("data")
DEFAULT_CATALOG_PATH = PACKAGE_DATA_DIR / "brand_catalog.json"
DEFAULT_REQUEST_STORE_PATH = Path("data/runtime/sourcing_requests.json")

SNAPSHOT_DATE = "2026-12-22"
SNAPSHOT_NOTICE = (
    "公开检索快照（2026-12-22），价格/库存会变；仅登记公开参考信息，"
    "不是授权素材，商品图与 3D 模型版权归品牌方/原作者。"
)
EXTERNAL_PROVENANCE = "external_search_unverified"
SNAPSHOT_PROVENANCE = "public_search_snapshot"

ModelingMethod = Literal["vendor_gltf", "photogrammetry", "3dgs", "parametric_placeholder"]
ModelingStatus = Literal["queued", "needs_provider", "processing", "ready", "failed"]
SearchProvider = Literal["disabled", "mock", "http"]
SearchAdapter = Literal["auto", "serper", "tavily", "searxng", "generic"]


class SourcingError(RuntimeError):
    """Base class for sourcing failures with safe, user-facing messages."""


class SourcingConfigError(SourcingError):
    """Sourcing provider or catalogue configuration is missing or invalid."""


class SourcingProviderError(SourcingError):
    """An external search provider failed or returned an unusable response."""


class SourcingStoreError(SourcingError):
    """The modelling-request store is unreadable, corrupt or unwritable."""


class ModelingRequestNotFoundError(SourcingError):
    """No persisted modelling request matches the given id."""


class InvalidModelingTransitionError(SourcingError):
    """A modelling request status transition is not allowed by the state machine."""


# queued (vendor_gltf registered) -> processing -> ready | failed
# needs_provider (awaiting provider/model) -> processing | failed
# ready / failed are terminal.
MODELING_STATUS_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "queued": ("processing", "ready", "failed"),
    "needs_provider": ("processing", "failed"),
    "processing": ("ready", "failed"),
    "ready": (),
    "failed": (),
}


# ---------------------------------------------------------------------------
# Secret redaction
# ---------------------------------------------------------------------------

_SECRET_KEY_PATTERN = re.compile(
    r"(?i)(api[_-]?key|access[_-]?token|refresh[_-]?token|auth[_-]?token|token|authorization|"
    r"x-api-key|secret|password)(\s*[=:]\s*|\s+)(?:bearer\s+)?[^\s&\"',;]+"
)
_SECRET_VALUE_PATTERN = re.compile(r"\b(?:tvly|serper|sk|gsk|xai|brv|exa)[-_][A-Za-z0-9_\-]{6,}\b")


def redact_secrets(text: str, secrets: Iterable[str] = ()) -> str:
    """Remove API keys and credential-looking fragments from diagnostic text."""

    out = str(text)
    for secret in secrets:
        if secret and len(secret) >= 3:
            out = out.replace(secret, "***")
    out = _SECRET_KEY_PATTERN.sub(lambda m: f"{m.group(1)}{m.group(2)}***", out)
    return _SECRET_VALUE_PATTERN.sub("***", out)


def _secret_text(value: SecretStr | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, SecretStr):
        return value.get_secret_value().strip()
    return str(value).strip()


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------


class DimensionsMM(BaseModel):
    """Furniture envelope in millimetres; individual axes may be unknown."""

    width: int | None = Field(default=None, gt=0, le=100_000)
    depth: int | None = Field(default=None, gt=0, le=100_000)
    height: int | None = Field(default=None, gt=0, le=100_000)

    def known_axes(self) -> int:
        return sum(value is not None for value in (self.width, self.depth, self.height))

    @property
    def is_complete(self) -> bool:
        return self.known_axes() == 3


class ProductCandidate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(min_length=1, max_length=128)
    brand: str | None = Field(default=None, max_length=120)
    title: str = Field(min_length=1, max_length=500)
    model_code: str | None = Field(default=None, max_length=120)
    sku: str | None = Field(default=None, max_length=120)
    category: str | None = Field(default=None, max_length=80)
    price_cny: float | None = Field(default=None, ge=0)
    price_type: str | None = Field(default=None, max_length=60)
    price_unit: str | None = Field(default=None, max_length=40)
    stock_status: str | None = Field(default="unknown", max_length=60)
    currency: str = "CNY"
    dimensions_mm: DimensionsMM | None = None
    specifications: dict[str, Any] = Field(default_factory=dict)
    material: str | None = Field(default=None, max_length=200)
    color: str | None = Field(default=None, max_length=120)
    style: str | None = Field(default=None, max_length=120)
    room: str | None = Field(default=None, max_length=80)
    source_platform: str | None = Field(default=None, max_length=80)
    source_url: str | None = Field(default=None, max_length=2000)
    image_urls: list[str] = Field(default_factory=list)
    retrieved_at: str | None = Field(default=None, max_length=60)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    verification_status: str | None = Field(default=None, max_length=80)
    evidence_snippet: str | None = Field(default=None, max_length=4000)
    evidence_hash: str | None = Field(default=None, max_length=64)
    authorization_status: str = "user_authorization_required"
    provenance: str = "user_supplied"
    asset_status: str = "not_modeled"
    vendor_gltf_url: str | None = Field(default=None, max_length=2000)
    glb_url: str | None = Field(default=None, max_length=2000)
    notes: list[str] = Field(default_factory=list)


class SourcingQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    brand: str | None = Field(default=None, max_length=100)
    category: str | None = Field(default=None, max_length=100)
    model_code: str | None = Field(default=None, max_length=100)
    room: str | None = Field(default=None, max_length=100)
    style: str | None = Field(default=None, max_length=100)
    keyword: str | None = Field(default=None, max_length=200)
    budget_max_cny: float | None = Field(default=None, gt=0)
    platforms: list[str] = Field(default_factory=list)
    limit: int = Field(default=10, ge=1, le=50)

    @field_validator("brand", "category", "model_code", "room", "style", "keyword", mode="before")
    @classmethod
    def _strip_optional_text(cls, value: Any) -> Any:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator("platforms", mode="before")
    @classmethod
    def _normalize_platforms(cls, value: Any) -> Any:
        if value is None:
            return []
        if isinstance(value, str):
            value = [part for part in re.split(r"[,，\s]+", value) if part]
        if not isinstance(value, (list, tuple, set)):
            return value
        aliases = {
            "淘宝": "taobao",
            "天猫": "tmall",
            "京东": "jd",
            "官网": "official",
            "品牌官网": "official",
            "酷家乐": "kujiale",
            "太平洋家居网": "pchouse",
        }
        normalized: list[str] = []
        for item in value:
            text = str(item).strip().casefold()
            if not text:
                continue
            mapped = aliases.get(text, text)
            if mapped not in normalized:
                normalized.append(mapped)
        return normalized

    @model_validator(mode="after")
    def _require_search_criteria(self) -> SourcingQuery:
        if not any((self.brand, self.category, self.model_code, self.keyword)):
            raise ValueError("至少提供 brand、category、model_code、keyword 之一。")
        return self


class ModelingRequest(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    candidate_id: str = Field(min_length=1, max_length=128)
    status: ModelingStatus = "queued"
    method: ModelingMethod = "parametric_placeholder"
    provider: str | None = None
    created_at: str
    updated_at: str | None = None
    message: str
    submitted: bool = False
    job_id: str | None = None
    provider_configured: bool = False
    candidate_title: str | None = None
    candidate_brand: str | None = None
    candidate_model_code: str | None = None
    source_url: str | None = None
    authorization_status: str | None = None
    asset_status: str = "not_modeled"
    notes: list[str] = Field(default_factory=list)


class ModelingRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_id: str | None = Field(default=None, max_length=128)
    candidate: ProductCandidate | None = None

    @model_validator(mode="after")
    def _exactly_one_source(self) -> ModelingRequestCreate:
        if bool(self.candidate_id) == bool(self.candidate is not None):
            raise ValueError("candidate_id 与 candidate 必须且只能提供一个。")
        return self


class BrandCatalog(BaseModel):
    schema_version: str = "1.0"
    name: str
    snapshot_date: str
    notice: str
    authorization_notice: str = ""
    usage_policy: str = ""
    verification_note: str = ""
    items: list[ProductCandidate] = Field(default_factory=list)

    def by_id(self, candidate_id: str) -> ProductCandidate | None:
        return next((item for item in self.items if item.id == candidate_id), None)


def compute_evidence_hash(
    source_url: str | None,
    title: str | None,
    dimensions_mm: DimensionsMM | Mapping[str, Any] | None,
    snippet: str | None,
) -> str:
    """SHA-256 over canonical source_url + title + dimensions + snippet.

    The hash is a tamper-evidence aid for the recorded public snapshot, not a
    signature and not proof that a merchant page currently shows these values.
    """

    if isinstance(dimensions_mm, DimensionsMM):
        dims: DimensionsMM | None = dimensions_mm
    elif isinstance(dimensions_mm, Mapping):
        dims = DimensionsMM.model_validate(dimensions_mm)
    else:
        dims = None
    dims_repr = json.dumps(
        dims.model_dump() if dims is not None else None,
        sort_keys=True,
        separators=(",", ":"),
    )
    payload = "\n".join(
        [
            (source_url or "").strip(),
            (title or "").strip(),
            dims_repr,
            (snippet or "").strip(),
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Catalogue loading
# ---------------------------------------------------------------------------


def _read_catalog_file(path: Path) -> BrandCatalog:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SourcingConfigError(f"品牌目录不可读: {path}") from exc
    try:
        return BrandCatalog.model_validate_json(raw)
    except ValueError as exc:
        raise SourcingConfigError(f"品牌目录格式无效: {path}") from exc


def load_brand_catalog(path: Path | str | None = None) -> BrandCatalog:
    """Load the seed brand catalogue.

    ``path=None`` reads the bundled snapshot (``brand_catalog.json``).  A copy
    is returned so callers cannot mutate cached state.
    """

    if path is None:
        return _read_catalog_file(DEFAULT_CATALOG_PATH)
    return _read_catalog_file(Path(path))


# ---------------------------------------------------------------------------
# Sourcing settings (env prefix DESIGN_, reads .env like the main Settings)
# ---------------------------------------------------------------------------


class SourcingSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="DESIGN_",
        extra="ignore",
    )

    sourcing_provider: SearchProvider = "disabled"
    sourcing_search_url: str | None = None
    sourcing_api_key: SecretStr | None = None
    sourcing_search_adapter: SearchAdapter = "auto"
    sourcing_search_method: Literal["auto", "GET", "POST"] = "auto"
    sourcing_search_model: str | None = None
    sourcing_timeout_seconds: float = Field(default=10.0, gt=0, le=120)
    sourcing_max_retries: int = Field(default=1, ge=0, le=5)
    sourcing_retry_backoff_seconds: float = Field(default=0.25, ge=0, le=5)
    sourcing_request_store_path: Path = DEFAULT_REQUEST_STORE_PATH
    sourcing_catalog_path: Path | None = None

    gaussian_provider_url: str | None = None
    gaussian_provider_token: SecretStr | None = None
    gaussian_model: str | None = None
    photogrammetry_provider_url: str | None = None
    photogrammetry_provider_token: SecretStr | None = None
    photogrammetry_model: str | None = None


def resolve_sourcing_settings(settings: Any = None) -> SourcingSettings:
    """Normalise a SourcingSettings / main Settings / mapping / None."""

    if isinstance(settings, SourcingSettings):
        resolved = settings
    else:
        resolved = SourcingSettings()
        if settings is not None:
            if isinstance(settings, Mapping):
                data: Mapping[str, Any] = settings
            else:
                data = {
                    name: getattr(settings, name)
                    for name in SourcingSettings.model_fields
                    if hasattr(settings, name)
                }
            updates = {
                name: data[name]
                for name in SourcingSettings.model_fields
                if name in data and data[name] is not None
            }
            if updates:
                resolved = resolved.model_copy(update=updates)
    if resolved.sourcing_api_key is None:
        alias = os.environ.get("DESIGN_SOURCING_SEARCH_API_KEY", "").strip()
        if alias:
            resolved = resolved.model_copy(update={"sourcing_api_key": SecretStr(alias)})
    return resolved


# ---------------------------------------------------------------------------
# Deterministic extraction helpers (no guessing)
# ---------------------------------------------------------------------------

_UNIT_FACTORS: dict[str, float] = {
    "mm": 1.0,
    "毫米": 1.0,
    "cm": 10.0,
    "厘米": 10.0,
    "m": 1000.0,
    "米": 1000.0,
}

_DIM_TRIPLE_RE = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)\s*(mm|cm|m|毫米|厘米|米)?\s*[×xX*✕]\s*"
    r"(\d+(?:\.\d+)?)\s*(mm|cm|m|毫米|厘米|米)?\s*[×xX*✕]\s*"
    r"(\d+(?:\.\d+)?)\s*(mm|cm|m|毫米|厘米|米)?",
    re.IGNORECASE,
)
_LABELED_AXIS_RES: dict[str, re.Pattern[str]] = {
    "width": re.compile(
        r"(?:总?宽|宽度|width|\bW\b)\s*[:：]?\s*(?:约|approx\.?)?\s*(\d+(?:\.\d+)?)\s*"
        r"(mm|cm|m|毫米|厘米|米)?",
        re.IGNORECASE,
    ),
    "depth": re.compile(
        r"(?:总?深|深度|depth|\bD\b)\s*[:：]?\s*(?:约|approx\.?)?\s*(\d+(?:\.\d+)?)\s*"
        r"(mm|cm|m|毫米|厘米|米)?",
        re.IGNORECASE,
    ),
    "height": re.compile(
        r"(?:总?高|高度|height|\bH\b)\s*[:：]?\s*(?:约|approx\.?)?\s*(\d+(?:\.\d+)?)\s*"
        r"(mm|cm|m|毫米|厘米|米)?",
        re.IGNORECASE,
    ),
}

_LABELED_PRICE_RE = re.compile(
    r"(?:到手价|内购价|活动价|售价|现价|本站价|券后价?|价格|报价)\s*[:：]?\s*[¥￥]?\s*"
    r"([0-9][0-9,]*(?:\.[0-9]+)?)"
)
_SYMBOL_PRICE_RE = re.compile(r"[¥￥]\s*([0-9][0-9,]*(?:\.[0-9]+)?)")
_CODE_PRICE_RE = re.compile(r"(?i)\b(?:rmb|cny)\s*[:：]?\s*([0-9][0-9,]*(?:\.[0-9]+)?)")
_YUAN_PRICE_RE = re.compile(r"([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:元|块钱?)")

_MATERIAL_KEYWORDS: tuple[str, ...] = (
    "实木多层",
    "多层实木复合",
    "实木复合",
    "多层实木",
    "强化复合",
    "高密度纤维板",
    "中密度纤维板",
    "强化地板",
    "纯实木",
    "实木",
    "岩板",
    "头层牛皮",
    "真皮",
    "仿皮",
    "科技布",
    "布艺",
    "棉麻",
    "绒布",
    "山毛榉",
    "白蜡木",
    "胡桃木",
    "樱桃木",
    "水曲柳",
    "橡胶木",
    "橡木",
    "栎木",
    "松木",
    "颗粒板",
    "密度板",
    "大理石",
    "洞石",
    "玻璃",
    "金属",
    "藤编",
)

_COLOR_KEYWORDS: tuple[str, ...] = (
    "奶白色",
    "米白色",
    "奶油白",
    "象牙白",
    "胡桃色",
    "原木色",
    "香槟金",
    "米白",
    "奶白",
    "灰蓝",
    "梨白",
    "纯黑",
    "白色",
    "黑色",
    "灰色",
    "原木",
    "胡桃",
    "浅灰",
    "深灰",
    "燕麦",
    "焦糖",
    "棕色",
    "咖啡色",
    "绿色",
    "蓝色",
    "粉色",
    "红色",
    "黄色",
    "橙色",
    "金色",
    "银色",
)

# Canonical brand display -> aliases.  Compound brand first.
_BRAND_ALIASES: dict[str, tuple[str, ...]] = {
    "源氏木语×维莎": ("源氏木语×维莎", "源氏木语x维莎", "源氏木语维莎", "维莎布艺", "维莎"),
    "源氏木语": ("源氏木语", "yeswood", "源氏"),
    "顾家家居": ("顾家家居", "顾家", "kukahome", "kuka"),
    "慕思": ("慕思沙发", "慕思", "derucci"),
    "林氏木业": ("林氏木业", "林氏家居", "linsy"),
    "圣象": ("圣象地板", "圣象", "powerdekor"),
    "大自然家居": ("大自然家居", "大自然", "nature-cn"),
    "德尔地板": ("德尔地板", "德尔", "der.com.cn"),
}

# Canonical category -> aliases.  Flooring uses plank specs, never furniture W/D/H.
_CATEGORY_ALIASES: dict[str, tuple[str, ...]] = {
    "dining_table": ("餐桌", "饭桌", "dining table", "dining_table"),
    "coffee_table": ("茶几", "咖啡桌", "茶台", "coffee table", "coffee_table"),
    "sofa": ("沙发", "三人位", "三人座", "三人沙发", "sofa"),
    "wardrobe": ("衣柜", "衣橱", "wardrobe"),
    "bed": ("实木床", "双人床", "床架", "榻榻米床", "皮床", "布艺床", "大床", "床", "bed"),
    "flooring": ("木地板", "地板", "flooring", "floor"),
}
_CATEGORY_LABELS: dict[str, str] = {
    "dining_table": "餐桌",
    "coffee_table": "茶几",
    "sofa": "沙发",
    "wardrobe": "衣柜",
    "bed": "床",
    "flooring": "地板",
}


def _find_earliest_keyword(text: str, keywords: Iterable[str]) -> str | None:
    low = text.casefold()
    best: tuple[int, int, str] | None = None
    for keyword in keywords:
        index = low.find(keyword.casefold())
        if index < 0:
            continue
        candidate = (index, -len(keyword), keyword)
        if best is None or candidate < best:
            best = candidate
    return best[2] if best else None


def extract_material(text: str) -> str | None:
    if not text:
        return None
    return _find_earliest_keyword(text, _MATERIAL_KEYWORDS)


def extract_color(text: str) -> str | None:
    if not text:
        return None
    return _find_earliest_keyword(text, _COLOR_KEYWORDS)


def extract_price_cny(text: str) -> float | None:
    """Extract a CNY price from free text; returns None when no price is stated."""

    if not text:
        return None
    for pattern in (_LABELED_PRICE_RE, _SYMBOL_PRICE_RE, _CODE_PRICE_RE, _YUAN_PRICE_RE):
        match = pattern.search(text)
        if not match:
            continue
        try:
            value = float(match.group(1).replace(",", ""))
        except ValueError:
            continue
        if 0 < value < 1_000_000_000:
            return value
    return None


def _convert_axis(value: str, unit: str | None, default_unit: str | None) -> int | None:
    factor = _UNIT_FACTORS.get((unit or default_unit or "").casefold())
    if factor is None:
        return None
    try:
        mm = round(float(value) * factor)
    except (TypeError, ValueError, OverflowError):
        return None
    if not 1 <= mm <= 100_000:
        return None
    return int(mm)


def extract_dimensions_mm(text: str) -> DimensionsMM | None:
    """Extract W×D×H in millimetres.

    A unit (mm/cm/m or Chinese unit words) must be present somewhere in the triple; a
    trailing unit applies to the whole triple.  Unit-less triples are returned
    as ``None`` instead of guessing millimetres versus centimetres.
    """

    if not text:
        return None
    match = _DIM_TRIPLE_RE.search(text)
    if match:
        values = [match.group(1), match.group(3), match.group(5)]
        units = [match.group(2), match.group(4), match.group(6)]
        present_units = [unit for unit in units if unit]
        if not present_units:
            return None
        default_unit = present_units[0]
        axes = [_convert_axis(value, unit, default_unit) for value, unit in zip(values, units, strict=True)]
        if any(axis is None for axis in axes):
            return None
        return DimensionsMM(width=axes[0], depth=axes[1], height=axes[2])
    labeled: dict[str, tuple[str, str | None]] = {}
    for axis, pattern in _LABELED_AXIS_RES.items():
        axis_match = pattern.search(text)
        if axis_match:
            labeled[axis] = (axis_match.group(1), axis_match.group(2))
    if len(labeled) == 3:
        present_units = [unit for _, unit in labeled.values() if unit]
        if not present_units:
            return None
        default_unit = present_units[0]
        converted = {
            axis: _convert_axis(value, unit, default_unit)
            for axis, (value, unit) in labeled.items()
        }
        if any(value is None for value in converted.values()):
            return None
        return DimensionsMM(width=converted["width"], depth=converted["depth"], height=converted["height"])
    return None


def extract_model_code(text: str, hint: str | None = None) -> str | None:
    """Return the hinted model code when it occurs verbatim, else an uppercase code-like token."""

    if not text:
        return None
    if hint and hint.strip():
        cleaned = hint.strip()
        return cleaned if cleaned.casefold() in text.casefold() else None
    match = re.search(
        r"(?<![A-Za-z0-9])(?=[A-Z0-9.\-]{4,24}(?![A-Za-z0-9]))"
        r"(?=[A-Z0-9.\-]*[A-Z])(?=[A-Z0-9.\-]*\d)[A-Z][A-Z0-9]*(?:[.\-][A-Z0-9]+)*",
        text,
    )
    return match.group(0) if match else None


def _detect_brand(text: str, query_brand: str | None = None) -> str | None:
    low = text.casefold()
    if "源氏木语" in low and "维莎" in low:
        return "源氏木语×维莎"
    if query_brand:
        for canonical, aliases in _BRAND_ALIASES.items():
            if _brand_matches_text(query_brand, canonical, aliases) and any(
                alias.casefold() in low for alias in aliases
            ):
                return canonical
        if query_brand.strip().casefold() in low:
            return query_brand.strip()
    for canonical, aliases in _BRAND_ALIASES.items():
        if canonical == "源氏木语×维莎":
            continue
        if any(alias.casefold() in low for alias in aliases):
            return canonical
    return None


def _brand_matches_text(query_brand: str, canonical: str, aliases: tuple[str, ...]) -> bool:
    low = query_brand.strip().casefold()
    if not low:
        return False
    if low == canonical.casefold() or low in {alias.casefold() for alias in aliases}:
        return True
    return any(alias.casefold() in low for alias in aliases)


def normalize_brand(value: str | None) -> str | None:
    if not value or not value.strip():
        return None
    low = value.strip().casefold()
    for canonical, aliases in _BRAND_ALIASES.items():
        if low == canonical.casefold() or low in {alias.casefold() for alias in aliases}:
            return canonical
    return value.strip()


def _brand_score(query_brand: str | None, candidate_brand: str | None) -> int:
    if not query_brand or not candidate_brand:
        return 0
    q = query_brand.strip().casefold()
    c = candidate_brand.strip().casefold()
    if not q or not c:
        return 0
    if q == c:
        return 2
    q_canonical = normalize_brand(query_brand)
    c_canonical = normalize_brand(candidate_brand)
    if q_canonical and c_canonical and q_canonical == c_canonical:
        return 2
    for canonical, aliases in _BRAND_ALIASES.items():
        if _brand_matches_text(query_brand, canonical, aliases):
            if c == canonical.casefold() or c in {alias.casefold() for alias in aliases}:
                return 2
            if c_canonical == canonical:
                return 2
            if any(alias.casefold() in c for alias in aliases) or canonical.casefold() in c:
                return 1
            if c in canonical.casefold():
                return 1
            return 0
    if q in c or c in q:
        return 1
    return 0


def normalize_category(value: str | None) -> str | None:
    if not value or not value.strip():
        return None
    low = value.strip().casefold()
    if low in _CATEGORY_ALIASES:
        return low
    for canonical, aliases in _CATEGORY_ALIASES.items():
        if any(alias.casefold() == low for alias in aliases):
            return canonical
    for canonical, aliases in _CATEGORY_ALIASES.items():
        if any(alias.casefold() in low for alias in aliases):
            return canonical
    return low


def _detect_category(text: str) -> str | None:
    low = text.casefold()
    for canonical, aliases in _CATEGORY_ALIASES.items():
        if any(alias.casefold() in low for alias in aliases):
            return canonical
    return None


def _norm_code(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").casefold())


def _norm_title(value: str | None) -> str:
    return re.sub(r"[\W_]+", "", (value or "").casefold(), flags=re.UNICODE)


# ---------------------------------------------------------------------------
# Search connectors
# ---------------------------------------------------------------------------

_RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})
_HOST_PLATFORMS: tuple[tuple[str, str], ...] = (
    ("taobao.com", "taobao"),
    ("tmall.com", "tmall"),
    ("jd.com", "jd"),
    ("yeswood.com", "yeswood_mall"),
    ("kukahome.com.hk", "kuka_official"),
    ("kukahome.com", "kuka_official"),
    ("kujiale.com", "kujiale"),
    ("pchouse.com.cn", "pchouse"),
    ("powerdekor.com.cn", "powerdekor_official"),
    ("nature-cn.cn", "nature_official"),
    ("der.com.cn", "der_official"),
)


def detect_platform(url: str) -> str:
    host = (urlsplit(url).hostname or "").casefold()
    if not host:
        return "web"
    if host.endswith("example.invalid"):
        return "mock"
    for suffix, platform in _HOST_PLATFORMS:
        if host == suffix or host.endswith("." + suffix):
            return platform
    return host[4:] if host.startswith("www.") else host


def _valid_http_url(url: str | None) -> bool:
    if not url or not isinstance(url, str):
        return False
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return False
    return parts.scheme in {"http", "https"} and bool(parts.hostname) and not bool(parts.username)


class RawSearchHit(BaseModel):
    title: str = ""
    link: str = ""
    snippet: str = ""
    source: str | None = None
    price: float | None = None
    image_url: str | None = None


@runtime_checkable
class SearchConnector(Protocol):
    async def search(self, query: SourcingQuery) -> list[ProductCandidate]: ...


def build_search_text(query: SourcingQuery) -> str:
    parts = [
        query.brand,
        query.model_code,
        query.category,
        query.keyword,
        query.style,
        query.room,
    ]
    seen: list[str] = []
    for part in parts:
        if part and part.strip() and part.strip() not in seen:
            seen.append(part.strip())
    return " ".join(seen)


def _coerce_hit_price(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if 0 < float(value) < 1_000_000_000 else None
    if isinstance(value, str):
        direct = extract_price_cny(value if any(sym in value for sym in "¥￥元") else f"¥{value}")
        return direct
    return None


def _hit_from_mapping(raw: Mapping[str, Any]) -> RawSearchHit | None:
    title = raw.get("title") or raw.get("name") or ""
    link = raw.get("link") or raw.get("url") or raw.get("href") or ""
    if not isinstance(title, str) or not isinstance(link, str):
        return None
    link = link.strip()
    if not _valid_http_url(link):
        return None
    title = title.strip() or link
    snippet = (
        raw.get("snippet")
        or raw.get("content")
        or raw.get("description")
        or raw.get("summary")
        or raw.get("text")
        or ""
    )
    source = raw.get("source") or raw.get("engine") or raw.get("publisher")
    image = raw.get("imageUrl") or raw.get("image_url") or raw.get("thumbnail") or raw.get("image")
    return RawSearchHit(
        title=title[:500],
        link=link[:2000],
        snippet=str(snippet)[:4000],
        source=str(source) if isinstance(source, str) and source.strip() else None,
        price=_coerce_hit_price(raw.get("price") or raw.get("price_cny") or raw.get("offer_price")),
        image_url=image.strip() if isinstance(image, str) and _valid_http_url(image) else None,
    )


def parse_search_payload(payload: Any, adapter: str = "generic") -> list[RawSearchHit]:
    """Parse Serper / Tavily / SearXNG / generic JSON shapes into raw hits."""

    items: Any = None
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, Mapping):
        if adapter == "serper":
            keys: tuple[str, ...] = ("organic",)
        elif adapter in {"tavily", "searxng"}:
            keys = ("results",)
        else:
            keys = ("organic", "results", "items", "data", "value")
        for key in keys:
            value = payload.get(key)
            if isinstance(value, list):
                items = value
                break
        if items is None:
            web = payload.get("web")
            if isinstance(web, Mapping) and isinstance(web.get("pages"), list):
                items = web["pages"]
    if items is None:
        raise SourcingProviderError("外部搜索服务响应格式无法识别（缺少结果列表）。")
    hits: list[RawSearchHit] = []
    for raw in items:
        if not isinstance(raw, Mapping):
            continue
        hit = _hit_from_mapping(raw)
        if hit is not None:
            hits.append(hit)
    return hits


def candidate_from_search_hit(
    hit: RawSearchHit,
    query: SourcingQuery,
    *,
    retrieved_at: str | None = None,
) -> ProductCandidate:
    """Turn one unverified search hit into a low-confidence candidate."""

    text = f"{hit.title} {hit.snippet}".strip()
    url = hit.link.strip()
    platform = detect_platform(url)
    brand = _detect_brand(text, query.brand)
    category = _detect_category(text)
    model_code = extract_model_code(text, hint=query.model_code)
    price = hit.price if hit.price is not None else extract_price_cny(text)
    dimensions = extract_dimensions_mm(text)
    plank_specs: dict[str, Any] = {}
    if category == "flooring" and dimensions is not None:
        plank_specs["plank_spec_mm"] = dimensions.model_dump()
        dimensions = None
    material = extract_material(text)
    color = extract_color(text)
    confidence = 0.3
    if price is not None:
        confidence += 0.05
    if dimensions is not None and dimensions.is_complete:
        confidence += 0.05
    if model_code:
        confidence += 0.03
    is_mock = platform == "mock"
    if is_mock:
        confidence = 0.05
    confidence = round(min(confidence, 0.5), 2)
    digest = hashlib.sha1(f"{url}|{hit.title}".encode()).hexdigest()[:12]
    notes = [
        "外部搜索摘要自动抽取，未经商家页面核验；价格/库存/尺寸可能变化，缺失字段保持 null。",
        "external_search_unverified：仅作检索线索，需人工复核并取得授权后方可用于建模/展示。",
    ]
    if is_mock:
        notes.append("Mock 测试数据，非真实商品。")
    if plank_specs:
        notes.append("检测为地板品类：摘要中的三围数字按板材规格记入 specifications.plank_spec_mm，不当作家具宽×深×高。")
    if category == "flooring" and price is not None:
        notes.append("地板可能按平方米计价，摘要未说明计价单位；price_cny 仅作检索线索。")
    if dimensions is None and re.search(r"\d+\s*[×xX*]\s*\d+\s*[×xX*]\s*\d+", text):
        notes.append("摘要含三围数字但缺少可识别单位（mm/cm/m），未猜测换算，dimensions_mm 保持 null。")
    title_text = hit.title.strip()[:500]
    snippet_text = hit.snippet[:4000]
    return ProductCandidate(
        id=f"ext_{digest}",
        brand=brand,
        title=title_text,
        model_code=model_code,
        category=category,
        price_cny=price,
        price_type="search_snippet_price" if price is not None else None,
        stock_status="unknown",
        dimensions_mm=dimensions,
        specifications=plank_specs,
        material=material,
        color=color,
        source_platform=platform,
        source_url=url,
        image_urls=[hit.image_url] if hit.image_url else [],
        retrieved_at=retrieved_at or utc_now_iso(),
        confidence=confidence,
        verification_status="external_unverified",
        evidence_snippet=snippet_text,
        evidence_hash=compute_evidence_hash(url, title_text, dimensions, snippet_text),
        authorization_status="user_authorization_required",
        provenance=EXTERNAL_PROVENANCE,
        asset_status="not_modeled",
        notes=notes,
    )


class HttpSearchConnector:
    """Configurable JSON search connector (Serper / Tavily / SearXNG / generic).

    The connector only talks to the configured search endpoint.  It never
    fetches Taobao/JD/brand pages directly.  API keys are sent in headers and
    are redacted from every error string.
    """

    def __init__(
        self,
        *,
        url: str,
        api_key: SecretStr | str | None = None,
        adapter: str = "auto",
        method: str = "auto",
        model: str | None = None,
        timeout_seconds: float = 10.0,
        max_retries: int = 1,
        retry_backoff_seconds: float = 0.25,
        max_results: int = 10,
        client: httpx.AsyncClient | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.url = (url or "").strip()
        parts = urlsplit(self.url)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise SourcingConfigError("DESIGN_SOURCING_SEARCH_URL 必须是有效的 http(s) 地址。")
        if parts.username or parts.password:
            raise SourcingConfigError("搜索 URL 不允许内嵌凭据，请改用 DESIGN_SOURCING_API_KEY。")
        self._api_key = _secret_text(api_key)
        self._secrets = (self._api_key,) if self._api_key else ()
        self.adapter = adapter
        self.resolved_adapter = self._resolve_adapter(adapter)
        self.method = method.upper() if method != "auto" else "auto"
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(0, int(max_retries))
        self.retry_backoff_seconds = max(0.0, float(retry_backoff_seconds))
        self.max_results = max(1, min(int(max_results), 50))
        self._client = client
        self._transport = transport
        if self.resolved_adapter in {"serper", "tavily"} and not self._api_key:
            raise SourcingConfigError(
                f"{self.resolved_adapter} 适配器需要 DESIGN_SOURCING_API_KEY；未配置密钥时不会发起搜索。"
            )

    def __repr__(self) -> str:
        return (
            f"HttpSearchConnector(url={self.url!r}, adapter={self.resolved_adapter!r}, "
            f"key_configured={bool(self._api_key)})"
        )

    def _resolve_adapter(self, adapter: str) -> str:
        if adapter and adapter != "auto":
            return adapter
        parts = urlsplit(self.url)
        host = (parts.hostname or "").casefold()
        path = parts.path.casefold()
        if "serper" in host:
            return "serper"
        if "tavily" in host:
            return "tavily"
        if "searx" in host or "searx" in path:
            return "searxng"
        return "generic"

    async def search(self, query: SourcingQuery) -> list[ProductCandidate]:
        text = build_search_text(query)
        payload = await self._request(text, query)
        hits = parse_search_payload(payload, self.resolved_adapter)
        now = utc_now_iso()
        return [
            candidate_from_search_hit(hit, query, retrieved_at=now)
            for hit in hits[: max(query.limit, self.max_results)]
        ]

    def _build_request(
        self, text: str, query: SourcingQuery
    ) -> tuple[str, str, dict[str, str], dict[str, Any] | None, dict[str, Any] | None]:
        adapter = self.resolved_adapter
        method = self.method
        if method == "auto":
            method = "POST" if adapter in {"serper", "tavily"} else "GET"
        count = max(1, min(max(query.limit, self.max_results), 50))
        headers = {
            "Accept": "application/json",
            "User-Agent": "residential-design-sourcing/0.4.0",
        }
        params: dict[str, Any] | None = None
        body: dict[str, Any] | None = None
        if adapter == "serper":
            headers["X-API-KEY"] = self._api_key
            payload: dict[str, Any] = {"q": text, "num": count, "gl": "cn", "hl": "zh-cn"}
            if self.model:
                payload["model"] = self.model
            if method == "POST":
                body = payload
            else:
                params = payload
        elif adapter == "tavily":
            headers["Authorization"] = f"Bearer {self._api_key}"
            payload = {
                "query": text,
                "max_results": count,
                "search_depth": "basic",
                "include_answer": False,
                "include_raw_content": False,
            }
            if self.model:
                payload["model"] = self.model
            if method == "POST":
                body = payload
            else:
                params = payload
        elif adapter == "searxng":
            if self._api_key:
                headers["Authorization"] = f"Bearer {self._api_key}"
            payload = {"q": text, "format": "json", "language": "zh-CN"}
            if self.model:
                payload["model"] = self.model
            if method == "POST":
                body = payload
            else:
                params = payload
        else:
            if self._api_key:
                headers["Authorization"] = f"Bearer {self._api_key}"
            payload = {"q": text, "query": text, "limit": count}
            if self.model:
                payload["model"] = self.model
            if method == "POST":
                body = payload
            else:
                params = payload
        return method, self.url, headers, params, body

    async def _request(self, text: str, query: SourcingQuery) -> Any:
        method, url, headers, params, body = self._build_request(text, query)
        client = self._client or httpx.AsyncClient(
            timeout=self.timeout_seconds,
            follow_redirects=False,
            transport=self._transport,
        )
        try:
            for attempt in range(self.max_retries + 1):
                try:
                    if method == "POST":
                        response = await client.post(url, json=body, headers=headers)
                    else:
                        response = await client.get(url, params=params, headers=headers)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    if attempt < self.max_retries:
                        await asyncio.sleep(self.retry_backoff_seconds * (2**attempt))
                        continue
                    message = redact_secrets(f"{type(exc).__name__}: {exc}", self._secrets)
                    raise SourcingProviderError(f"外部搜索服务请求失败：{message}") from exc
                if response.status_code in _RETRYABLE_STATUS and attempt < self.max_retries:
                    await asyncio.sleep(self.retry_backoff_seconds * (2**attempt))
                    continue
                if response.status_code >= 400:
                    raise SourcingProviderError(
                        redact_secrets(f"外部搜索服务返回 HTTP {response.status_code}。", self._secrets)
                    )
                try:
                    return response.json()
                except ValueError as exc:
                    raise SourcingProviderError("外部搜索服务返回了无法解析的 JSON。") from exc
        finally:
            if self._client is None:
                await client.aclose()
        raise SourcingProviderError("外部搜索服务请求失败。")


class MockSourcingConnector:
    """Offline connector for tests and local UI development (never real data)."""

    def __init__(
        self,
        *,
        hits: list[RawSearchHit | Mapping[str, Any]] | None = None,
        candidates: list[ProductCandidate] | None = None,
        error: Exception | None = None,
        retrieved_at: str | None = None,
    ) -> None:
        self._hits = [RawSearchHit.model_validate(hit) for hit in hits] if hits is not None else None
        self._candidates = [c.model_copy(deep=True) for c in candidates] if candidates is not None else None
        self._error = error
        self._retrieved_at = retrieved_at or utc_now_iso()

    async def search(self, query: SourcingQuery) -> list[ProductCandidate]:
        if self._error is not None:
            raise self._error
        if self._candidates is not None:
            return [c.model_copy(deep=True) for c in self._candidates]
        if self._hits is not None:
            return [
                candidate_from_search_hit(hit, query, retrieved_at=self._retrieved_at)
                for hit in self._hits
            ]
        # Deliberately omit the model code so the placeholder never collides
        # with a real seed model during dedupe.
        label = " ".join(part.strip() for part in (query.brand, query.category, query.keyword) if part and part.strip())
        placeholder = RawSearchHit(
            title=f"[MOCK] {label or '示例'} 示例商品（非真实数据）",
            link="https://example.invalid/mock/sourcing-result",
            snippet="MockSourcingConnector 占位结果：不含真实价格、尺寸与库存。",
            source="mock",
        )
        candidate = candidate_from_search_hit(placeholder, query, retrieved_at=self._retrieved_at)
        if query.model_code:
            # Keep it relevant to a model query without colliding with the real model in dedupe.
            candidate.model_code = f"{query.model_code.strip()}-MOCK"
        return [candidate]


def build_search_connector(settings: Any = None) -> SearchConnector | None:
    resolved = resolve_sourcing_settings(settings)
    provider = resolved.sourcing_provider
    if provider == "disabled":
        return None
    if provider == "mock":
        return MockSourcingConnector()
    if provider == "http":
        url = (resolved.sourcing_search_url or "").strip()
        if not url:
            raise SourcingConfigError(
                "DESIGN_SOURCING_PROVIDER=http 时必须配置 DESIGN_SOURCING_SEARCH_URL。"
            )
        return HttpSearchConnector(
            url=url,
            api_key=resolved.sourcing_api_key,
            adapter=resolved.sourcing_search_adapter,
            method=resolved.sourcing_search_method,
            model=resolved.sourcing_search_model,
            timeout_seconds=resolved.sourcing_timeout_seconds,
            max_retries=resolved.sourcing_max_retries,
            retry_backoff_seconds=resolved.sourcing_retry_backoff_seconds,
        )
    raise SourcingConfigError(f"不支持的 DESIGN_SOURCING_PROVIDER: {provider}")


# ---------------------------------------------------------------------------
# Local matching, filtering, merging and ranking
# ---------------------------------------------------------------------------


def _haystack(candidate: ProductCandidate) -> str:
    category = normalize_category(candidate.category)
    category_aliases = " ".join(_CATEGORY_ALIASES.get(category or "", ()))
    specs = json.dumps(candidate.specifications, ensure_ascii=False, sort_keys=True)
    parts = [
        candidate.brand,
        candidate.title,
        candidate.model_code,
        candidate.sku,
        candidate.category,
        category,
        category_aliases,
        candidate.material,
        candidate.color,
        candidate.style,
        candidate.room,
        candidate.source_platform,
        specs,
        " ".join(candidate.notes),
    ]
    return " ".join(part for part in parts if part).casefold()


def candidate_matches_query(candidate: ProductCandidate, query: SourcingQuery) -> bool:
    if query.brand and _brand_score(query.brand, candidate.brand or candidate.title) == 0:
        return False
    if query.category:
        wanted = normalize_category(query.category)
        actual = normalize_category(candidate.category) if candidate.category else _detect_category(candidate.title)
        title_low = f"{candidate.brand or ''} {candidate.title}".casefold()
        if wanted in _CATEGORY_ALIASES:
            aliases = _CATEGORY_ALIASES[wanted]
            if actual != wanted and not any(alias.casefold() in title_low for alias in aliases):
                return False
        elif wanted and wanted not in (actual or "") and wanted not in title_low:
            return False
    if query.model_code:
        q_code = _norm_code(query.model_code)
        c_code = _norm_code(candidate.model_code)
        if not q_code:
            return False
        if q_code not in c_code and q_code not in _norm_code(candidate.title):
            return False
    if query.keyword:
        haystack = _haystack(candidate)
        tokens = [token for token in re.split(r"[\s,，、;；]+", query.keyword.strip()) if token]
        if not all(token.casefold() in haystack for token in tokens):
            return False
    return True


_PLATFORM_ALIASES: dict[str, tuple[str, ...]] = {
    "taobao": ("taobao", "淘宝"),
    "tmall": ("tmall", "天猫"),
    "jd": ("jd", "京东", "jingdong"),
    "kujiale": ("kujiale", "酷家乐"),
    "pchouse": ("pchouse", "太平洋家居网"),
}


def _platform_matches(platform: str | None, wanted: str) -> bool:
    text = (platform or "").casefold()
    want = wanted.strip().casefold()
    if not want:
        return True
    if want in text:
        return True
    if any(alias in text for alias in _PLATFORM_ALIASES.get(want, (want,))):
        return True
    if want in {"official", "官网", "品牌官网"}:
        return text.endswith(("_official", "_mall")) or text in {"official", "official_site", "brand_official"}
    return False


def _passes_constraints(candidate: ProductCandidate, query: SourcingQuery) -> bool:
    if query.budget_max_cny is not None and candidate.price_cny is not None:
        unit = (candidate.price_unit or "").strip()
        if (not unit or unit in {"元/件", "元/套", "件", "套", "CNY"}) and candidate.price_cny > query.budget_max_cny:
            return False
    return not query.platforms or any(
        _platform_matches(candidate.source_platform, wanted) for wanted in query.platforms
    )


def _url_key(url: str | None) -> str:
    if not url:
        return ""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return ""
    if not parts.hostname:
        return ""
    host = parts.hostname.casefold()
    if host.startswith("www."):
        host = host[4:]
    path = parts.path.rstrip("/").casefold() or "/"
    tracking = {"spm", "scm", "pvid", "ns", "ali_refid", "ali_trackid", "abbucket", "mi_id"}
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.casefold().startswith("utm_") and key.casefold() not in tracking
    ]
    query.sort()
    return urlunsplit((parts.scheme.casefold(), host, path, urlencode(query), ""))


def _brand_key(brand: str) -> str:
    canonical = normalize_brand(brand) or brand
    return _norm_title(canonical)


def _same_product(left: ProductCandidate, right: ProductCandidate) -> bool:
    """Dedupe rule that never collapses distinct models sharing one listing page."""

    if left.id == right.id:
        return True
    left_model, right_model = _norm_code(left.model_code), _norm_code(right.model_code)
    models_conflict = bool(left_model and right_model and left_model != right_model)
    if (
        left.brand
        and right.brand
        and _brand_key(left.brand) == _brand_key(right.brand)
        and left_model
        and right_model
        and left_model == right_model
    ):
        return True
    left_url, right_url = _url_key(left.source_url), _url_key(right.source_url)
    if left_url and left_url == right_url and not models_conflict:
        return True
    left_title, right_title = _norm_title(left.title), _norm_title(right.title)
    return bool(len(left_title) >= 8 and left_title == right_title and not models_conflict)


def _fill_missing(target: ProductCandidate, source: ProductCandidate) -> None:
    if target.price_cny is None and source.price_cny is not None:
        target.price_cny = source.price_cny
        if target.price_unit is None:
            target.price_unit = source.price_unit
        if target.price_type is None:
            target.price_type = source.price_type
    if source.dimensions_mm is not None:
        if target.dimensions_mm is None:
            target.dimensions_mm = source.dimensions_mm.model_copy()
        else:
            for axis in ("width", "depth", "height"):
                if getattr(target.dimensions_mm, axis) is None and getattr(source.dimensions_mm, axis) is not None:
                    setattr(target.dimensions_mm, axis, getattr(source.dimensions_mm, axis))
    for field in (
        "brand",
        "model_code",
        "sku",
        "category",
        "material",
        "color",
        "style",
        "room",
        "price_type",
        "verification_status",
        "evidence_snippet",
        "evidence_hash",
        "source_platform",
        "source_url",
        "retrieved_at",
        "vendor_gltf_url",
        "glb_url",
    ):
        if not getattr(target, field) and getattr(source, field):
            setattr(target, field, getattr(source, field))
    if source.image_urls:
        target.image_urls = list(dict.fromkeys([*target.image_urls, *source.image_urls]))
    if source.specifications:
        merged_specs = dict(target.specifications)
        for key, value in source.specifications.items():
            merged_specs.setdefault(key, value)
        target.specifications = merged_specs
    if source.confidence > target.confidence:
        target.confidence = source.confidence
    for note in source.notes:
        if note not in target.notes:
            target.notes.append(note)


def _merge_candidates(
    local: list[ProductCandidate], external: list[ProductCandidate]
) -> list[ProductCandidate]:
    merged: list[ProductCandidate] = []
    for candidate in [*local, *external]:
        existing = next((item for item in merged if _same_product(item, candidate)), None)
        if existing is None:
            merged.append(candidate)
        else:
            _fill_missing(existing, candidate)
    return merged


def _completeness(candidate: ProductCandidate) -> float:
    score = 0.0
    if candidate.price_cny is not None:
        score += 1.0
    if candidate.dimensions_mm is not None:
        score += 0.5 * candidate.dimensions_mm.known_axes()
    if candidate.material:
        score += 0.25
    if candidate.color:
        score += 0.25
    if candidate.image_urls:
        score += 0.25
    if candidate.source_url:
        score += 0.25
    if candidate.model_code:
        score += 0.25
    return score


def _sort_key(candidate: ProductCandidate, query: SourcingQuery) -> tuple[float, ...]:
    q_model = _norm_code(query.model_code) if query.model_code else ""
    c_model = _norm_code(candidate.model_code)
    if q_model and c_model == q_model:
        model_exact = 2
    elif q_model and (q_model in c_model or q_model in _norm_code(candidate.title)):
        model_exact = 1
    else:
        model_exact = 0
    brand = _brand_score(query.brand, candidate.brand or "") if query.brand else 0
    return (
        float(-model_exact),
        float(-brand),
        -candidate.confidence,
        -_completeness(candidate),
        candidate.id,
    )


async def search_candidates(
    query: SourcingQuery | Mapping[str, Any],
    connector: SearchConnector | None = None,
    *,
    catalog: BrandCatalog | Mapping[str, Any] | None = None,
    settings: Any = None,
) -> list[ProductCandidate]:
    """Search the local seed catalogue and optionally an external connector.

    Results are filtered by the structured query, merged (seed first), deduped
    by normalized URL / brand+model / title, ranked and truncated to
    ``query.limit``.  When ``connector`` is omitted, ``DESIGN_SOURCING_PROVIDER``
    decides whether an external connector is built.
    """

    if isinstance(query, Mapping):
        query = SourcingQuery.model_validate(query)
    resolved = resolve_sourcing_settings(settings)
    if catalog is None:
        catalog = load_brand_catalog(resolved.sourcing_catalog_path)
    elif isinstance(catalog, Mapping):
        catalog = BrandCatalog.model_validate(catalog)

    local = [
        item.model_copy(deep=True)
        for item in catalog.items
        if candidate_matches_query(item, query) and _passes_constraints(item, query)
    ]

    active = connector
    if active is None and resolved.sourcing_provider != "disabled":
        active = build_search_connector(resolved)
    external: list[ProductCandidate] = []
    if active is not None:
        raw_results = await active.search(query)
        for item in raw_results:
            candidate = item.model_copy(deep=True)
            if candidate_matches_query(candidate, query) and _passes_constraints(candidate, query):
                external.append(candidate)

    merged = _merge_candidates(local, external)
    merged.sort(key=lambda candidate: _sort_key(candidate, query))
    return merged[: query.limit]


# ---------------------------------------------------------------------------
# Modelling request registration + thread-safe runtime JSON store
# ---------------------------------------------------------------------------

_PATH_LOCKS: dict[str, threading.Lock] = {}
_PATH_LOCKS_GUARD = threading.Lock()


def _lock_for(path: Path) -> threading.Lock:
    key = str(path.resolve())
    with _PATH_LOCKS_GUARD:
        lock = _PATH_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _PATH_LOCKS[key] = lock
        return lock


class ModelingRequestStore:
    """Thread-safe JSON store (process-local lock + atomic replace)."""

    def __init__(self, path: Path | str = DEFAULT_REQUEST_STORE_PATH) -> None:
        self.path = Path(path)
        self._lock = _lock_for(self.path)

    def _empty(self) -> dict[str, Any]:
        return {"schema_version": "1.0", "updated_at": None, "requests": []}

    def _read_unlocked(self) -> dict[str, Any]:
        if not self.path.exists():
            return self._empty()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise SourcingStoreError("建模请求存储不可读或已损坏，未覆盖原文件。") from exc
        if not isinstance(data, dict) or not isinstance(data.get("requests"), list):
            raise SourcingStoreError("建模请求存储格式无效，未覆盖原文件。")
        return data

    def _write_unlocked(self, data: dict[str, Any]) -> None:
        parent = self.path.parent
        temp_name: str | None = None
        try:
            parent.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(dir=parent, prefix=f".{self.path.name}.", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.path)
            temp_name = None
        except OSError as exc:
            raise SourcingStoreError(f"建模请求存储写入失败: {type(exc).__name__}") from exc
        finally:
            if temp_name is not None:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass

    def append(self, request: ModelingRequest) -> ModelingRequest:
        with self._lock:
            data = self._read_unlocked()
            data["requests"].append(request.model_dump(mode="json"))
            data["updated_at"] = utc_now_iso()
            self._write_unlocked(data)
        return request

    def list(
        self,
        *,
        candidate_id: str | None = None,
        status: str | None = None,
        limit: int | None = None,
        newest_first: bool = True,
    ) -> list[ModelingRequest]:
        with self._lock:
            data = self._read_unlocked()
            items: list[ModelingRequest] = []
            for raw in data["requests"]:
                try:
                    items.append(ModelingRequest.model_validate(raw))
                except ValueError as exc:
                    raise SourcingStoreError("建模请求存储包含无效记录。") from exc
        if candidate_id:
            items = [item for item in items if item.candidate_id == candidate_id]
        if status:
            items = [item for item in items if item.status == status]
        if newest_first:
            items.reverse()
        if limit is not None:
            items = items[: max(0, limit)]
        return items

    def get(self, request_id: str) -> ModelingRequest | None:
        return next((item for item in self.list(newest_first=False) if item.id == request_id), None)

    def transition(
        self,
        request_id: str,
        new_status: str,
        *,
        message: str | None = None,
        job_id: str | None = None,
        submitted: bool | None = None,
        provider: str | None = None,
    ) -> ModelingRequest:
        """Apply a validated state-machine transition and persist it atomically.

        Only a worker that actually submitted / finished a real job should call
        this with ``processing`` / ``ready``.  Registration alone never does.
        """

        if new_status not in MODELING_STATUS_TRANSITIONS:
            raise InvalidModelingTransitionError(f"未知的建模请求状态: {new_status}")
        with self._lock:
            data = self._read_unlocked()
            index: int | None = None
            for position, raw in enumerate(data["requests"]):
                if isinstance(raw, Mapping) and raw.get("id") == request_id:
                    index = position
                    break
            if index is None:
                raise ModelingRequestNotFoundError(f"未找到建模请求: {request_id}")
            try:
                current = ModelingRequest.model_validate(data["requests"][index])
            except ValueError as exc:
                raise SourcingStoreError("建模请求存储包含无效记录。") from exc
            allowed = MODELING_STATUS_TRANSITIONS[current.status]
            if new_status not in allowed:
                raise InvalidModelingTransitionError(
                    f"不允许的建模请求状态迁移: {current.status} -> {new_status}"
                )
            now = utc_now_iso()
            updates: dict[str, Any] = {"status": new_status, "updated_at": now}
            if message is not None:
                updates["message"] = message
            elif new_status == "processing":
                updates["message"] = "建模任务处理中（由调用方/worker 标记）；完成后需显式迁移到 ready/failed。"
            elif new_status == "ready":
                updates["message"] = "建模结果已由调用方/导入 worker 校验并登记；此前登记阶段未生成模型。"
            elif new_status == "failed":
                updates["message"] = "建模请求失败（由调用方/worker 标记）。"
            if job_id is not None:
                updates["job_id"] = job_id
            if provider is not None:
                updates["provider"] = provider
            if submitted is not None:
                updates["submitted"] = submitted
            elif new_status == "processing":
                updates["submitted"] = True
            updated = current.model_copy(update=updates)
            data["requests"][index] = updated.model_dump(mode="json")
            data["updated_at"] = now
            self._write_unlocked(data)
            return updated


def _is_gltf_url(url: str | None) -> bool:
    if not _valid_http_url(url):
        return False
    path = urlsplit((url or "").strip()).path.casefold()
    return path.endswith((".gltf", ".glb"))


def _valid_provider_url(url: str | None) -> str:
    text = (url or "").strip()
    if not text:
        return ""
    return text if _valid_http_url(text) else ""


def create_modeling_request(
    candidate: ProductCandidate | Mapping[str, Any],
    settings: Any = None,
    *,
    persist: bool = True,
    store: ModelingRequestStore | None = None,
) -> ModelingRequest:
    """Register a modelling request.  Never claims a real model was generated."""

    if isinstance(candidate, Mapping):
        candidate = ProductCandidate.model_validate(candidate)
    resolved = resolve_sourcing_settings(settings)
    now = utc_now_iso()
    request_id = f"mr_{uuid4().hex[:12]}"
    notes: list[str] = []

    common: dict[str, Any] = {
        "id": request_id,
        "candidate_id": candidate.id,
        "created_at": now,
        "updated_at": now,
        "candidate_title": candidate.title,
        "candidate_brand": candidate.brand,
        "candidate_model_code": candidate.model_code,
        "source_url": candidate.source_url,
        "authorization_status": candidate.authorization_status,
        "asset_status": candidate.asset_status,
    }

    vendor_url = (candidate.vendor_gltf_url or candidate.glb_url or "").strip()
    request: ModelingRequest | None = None
    if vendor_url:
        if _is_gltf_url(vendor_url):
            request = ModelingRequest(
                **common,
                status="queued",
                method="vendor_gltf",
                provider="vendor",
                provider_configured=True,
                submitted=False,
                message="已登记厂商 glTF/GLB 模型地址，等待导入与校验；当前尚未导入资产库，也未生成真实 3D 模型。",
            )
            notes.append("厂商模型导入前需校验文件格式、许可与授权范围，并保留来源记录。")
        else:
            notes.append("候选提供的 vendor_gltf_url/glb_url 不是有效的 http(s) .gltf/.glb 地址，已忽略。")

    if request is None:
        gaussian_raw = (resolved.gaussian_provider_url or "").strip()
        photo_raw = (resolved.photogrammetry_provider_url or "").strip()
        gaussian_url = _valid_provider_url(gaussian_raw)
        photo_url = _valid_provider_url(photo_raw)
        if gaussian_url:
            model_suffix = f"，模型 {resolved.gaussian_model}" if resolved.gaussian_model else ""
            request = ModelingRequest(
                **common,
                status="needs_provider",
                method="3dgs",
                provider="gaussian_provider",
                provider_configured=True,
                submitted=False,
                message=(
                    "已检测到 3DGS 重建 provider 配置（DESIGN_GAUSSIAN_PROVIDER_URL"
                    f"{model_suffix}）；请求已登记待提交，当前未实际提交任务，尚未生成真实 3D 模型。"
                ),
            )
            notes.append("待提交：需由重建 worker 提交候选实拍多视角素材并回写 job_id；本请求未提交、未生成模型。")
        else:
            if gaussian_raw:
                notes.append("DESIGN_GAUSSIAN_PROVIDER_URL 不是有效的 http(s) 地址，已忽略。")
            if photo_url:
                model_suffix = f"，模型 {resolved.photogrammetry_model}" if resolved.photogrammetry_model else ""
                request = ModelingRequest(
                    **common,
                    status="needs_provider",
                    method="photogrammetry",
                    provider="photogrammetry_provider",
                    provider_configured=True,
                    submitted=False,
                    message=(
                        "已检测到摄影测量重建 provider 配置（DESIGN_PHOTOGRAMMETRY_PROVIDER_URL"
                        f"{model_suffix}）；请求已登记待提交，当前未实际提交任务，尚未生成真实 3D 模型。"
                    ),
                )
                notes.append("待提交：需由重建 worker 提交候选实拍多视角素材并回写 job_id；本请求未提交、未生成模型。")
            else:
                if photo_raw:
                    notes.append("DESIGN_PHOTOGRAMMETRY_PROVIDER_URL 不是有效的 http(s) 地址，已忽略。")
                request = ModelingRequest(
                    **common,
                    status="needs_provider",
                    method="parametric_placeholder",
                    provider=None,
                    provider_configured=False,
                    submitted=False,
                    message=(
                        "需厂商模型/摄影测量/3DGS 重建，当前未生成真实3D模型；仅登记待建模请求。"
                        "parametric_placeholder 仅表示可按公开尺寸生成占位外观，不代表真实商品模型。"
                    ),
                )

    if candidate.asset_status == "reference_3d_model_page":
        notes.append("候选 asset_status=reference_3d_model_page 仅表示存在品牌模型库参考页面；未抓取私有模型文件，不能直接入库。")
    notes.append("商品图/3D 模型版权归品牌方或原作者，建模、入库与展示前需取得商家或用户授权。")
    request.notes = notes

    if persist:
        (store or ModelingRequestStore(resolved.sourcing_request_store_path)).append(request)
    return request


def transition_modeling_request(
    request_id: str,
    new_status: str,
    settings: Any = None,
    *,
    store: ModelingRequestStore | None = None,
    message: str | None = None,
    job_id: str | None = None,
    submitted: bool | None = None,
    provider: str | None = None,
) -> ModelingRequest:
    """Transition a persisted modelling request along the documented state machine."""

    resolved = resolve_sourcing_settings(settings)
    target_store = store or ModelingRequestStore(resolved.sourcing_request_store_path)
    return target_store.transition(
        request_id,
        new_status,
        message=message,
        job_id=job_id,
        submitted=submitted,
        provider=provider,
    )


# ---------------------------------------------------------------------------
# Display helpers (used by the builtin plugin summary)
# ---------------------------------------------------------------------------


def format_dimensions_mm(dimensions: DimensionsMM | None) -> str:
    if dimensions is None:
        return "尺寸待确认"
    axes = [str(value) if value is not None else "pending" for value in (dimensions.width, dimensions.depth, dimensions.height)]
    return "×".join(axes) + " mm"


def format_price(candidate: ProductCandidate) -> str:
    if candidate.price_cny is None:
        return "价格待确认"
    unit = f"/{candidate.price_unit}" if candidate.price_unit else ""
    return f"¥{candidate.price_cny:g}{unit}"
