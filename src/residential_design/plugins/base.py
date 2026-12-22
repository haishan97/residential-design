from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from ..config import Settings
    from .library import UserAssetLibrary


class Capability(StrEnum):
    CAPTURE_TO_ASSET = "capture_to_asset"
    PLAN_FROM_DESCRIPTION = "plan_from_description"
    PLAN_FROM_IMAGE = "plan_from_image"
    PRODUCT_TO_MODEL = "product_to_model"
    ASSET_PROVIDER = "asset_provider"
    BRAND_SOURCING = "brand_sourcing"


class PluginStatus(StrEnum):
    COMPLETED = "completed"
    NEEDS_INPUT = "needs_input"
    NEEDS_PROVIDER = "needs_provider"
    FAILED = "failed"


class QuestionOption(BaseModel):
    value: str
    label: str


class PluginQuestion(BaseModel):
    id: str
    prompt: str
    kind: str = "choice"  # choice | text | number
    options: list[QuestionOption] = Field(default_factory=list)
    required: bool = True
    hint: str | None = None


class PluginManifest(BaseModel):
    id: str
    name: str
    version: str = "0.1.0"
    description: str
    capabilities: list[Capability]
    provider_required: bool = False
    provider_hint: str | None = None
    license: str = "Project-Internal-1.0"
    config: dict[str, Any] = Field(default_factory=dict)


class PluginRunRequest(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict)
    project_id: str | None = None
    provider: str | None = None
    model: str | None = None


class PluginRunResult(BaseModel):
    plugin_id: str
    status: PluginStatus
    output: dict[str, Any] = Field(default_factory=dict)
    questions: list[PluginQuestion] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    provider: str | None = None
    license: str | None = None
    elapsed_ms: int | None = None


@dataclass
class PluginContext:
    settings: Settings
    library: UserAssetLibrary


@runtime_checkable
class Plugin(Protocol):
    manifest: PluginManifest

    async def run(
        self, request: PluginRunRequest, context: PluginContext
    ) -> PluginRunResult: ...
