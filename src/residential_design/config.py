from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


AgentMode = Literal["external", "mock", "deepseek", "qwen"]
VisionAgentMode = Literal["disabled", "external", "openai_compatible", "mock"]


class AgentConfigurationError(RuntimeError):
    """External semantic agent configuration is missing or invalid."""


class Settings(BaseSettings):
    """Runtime settings.

    The project no longer owns any built-in model API client, wire protocol or
    provider key.  All language understanding is delegated to an external
    agent published on an external agent platform.  ``mock`` keeps the
    deterministic offline double used by tests and local UI development.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="DESIGN_",
        extra="ignore",
    )

    app_name: str = "Residential Design API"
    app_version: str = "0.4.0"

    # "external": call the published external agent through the platform OpenAPI.
    # "mock": deterministic offline double, never a real semantic service.
    agent_mode: AgentMode = "external"

    # External semantic agent (HiAgent-compatible OpenAPI), configured by the operator.
    semantic_agent_base_url: str = "https://agent-platform.example.com/api/proxy/api/v1"
    semantic_agent_app_id: str | None = None
    semantic_agent_api_key: SecretStr | None = None
    semantic_agent_user_id: str = "residential-design-backend"
    semantic_agent_label: str = "住宅设计语义服务智能体"
    semantic_agent_timeout_seconds: float = 180.0
    semantic_agent_max_retries: int = 1
    # The bundled text agent does not inspect images.  Enable only after
    # switching the published agent to a vision-capable model that honours the
    # image tasks in the agent prompt.
    semantic_agent_vision_enabled: bool = False
    semantic_agent_verify_tls: bool = True

    # Agent runtime policy (DESIGN_AGENT_*).  Budgets, memory tier sizes and
    # tool switches the operator can tune without code changes; see
    # ``residential_design.agent.policy``.
    agent_max_ops_per_turn: int = Field(default=8, ge=1, le=32)
    agent_max_repair_rounds: int = Field(default=1, ge=0, le=3)
    agent_hot_turns: int = Field(default=4, ge=1, le=20)
    agent_warm_turns: int = Field(default=12, ge=0, le=100)
    agent_digest_items: int = Field(default=40, ge=4, le=500)
    agent_snapshot_max_assets: int = Field(default=80, ge=10, le=400)
    agent_collision_clearance_mm: int = Field(default=40, ge=0, le=500)
    agent_add_nudge_limit_mm: int = Field(default=600, ge=0, le=3_000)
    # Comma-separated tool kinds the agent may not use, e.g. "remove_asset".
    agent_disabled_tools: str = ""
    # Master switch for the destructive tool, independent of the list above.
    agent_allow_remove: bool = True
    # Design review around every agent turn (pre-turn health check, post-turn
    # coupling diff) and how many kernel rounds may be spent repairing problems
    # the turn itself introduced.
    agent_review_enabled: bool = True
    agent_coupling_repair_rounds: int = Field(default=1, ge=0, le=2)

    # ------------------------------------------------------------------
    # Independent external vision agent (v0.4.0).
    #
    # The published external text agent does not read
    # images, so vision is a *separate* external agent with its own mode,
    # endpoint, APPID and key.  The default "disabled" sends nothing anywhere
    # and needs no credentials.
    #   disabled          – no vision capability; never touches the network
    #   external            – separately published multimodal agent on the
    #                       external agent platform (own APPID/Key, own base URL)
    #   openai_compatible – generic external multimodal connector; the operator
    #                       must supply base URL + model (no built-in default)
    #   mock              – deterministic offline double for tests only
    vision_agent_mode: VisionAgentMode = "disabled"
    vision_agent_base_url: str | None = None
    vision_agent_api_key: SecretStr | None = None
    vision_agent_model: str | None = None
    vision_agent_app_id: str | None = None
    vision_agent_user_id: str = "residential-design-backend"
    vision_agent_label: str = "住宅设计视觉智能体"
    vision_agent_timeout_seconds: float = Field(default=60.0, gt=0, le=600)
    vision_agent_max_retries: int = Field(default=1, ge=0, le=5)
    # Decoded image bytes accepted from the caller (data URL or fetched URL).
    vision_agent_max_image_bytes: int = Field(
        default=4_194_304, ge=1024, le=32_000_000
    )
    vision_agent_verify_tls: bool = True
    # SSRF guard: remote image URLs are refused unless explicitly enabled; when
    # enabled only public http/https addresses are fetched (no redirects).
    vision_agent_allow_image_urls: bool = False

    database_path: Path = Path("data/runtime/residential-design.db")
    asset_root: Path | None = None
    user_asset_path: Path = Path("data/runtime/user_assets.json")
    user_config_path: Path = Path("data/runtime/user_config.json")
    update_manifest_path: Path = Path("dist/update_manifest.json")
    gaussian_provider_url: str | None = None
    gaussian_provider_token: SecretStr | None = None
    # DeepSeek vision -> structured procedural furniture spec -> Blender GLB.
    # This is an *approximate* parametric model (size/colour/shape), not a
    # Gaussian-splat or photogrammetry reconstruction. Disabled until a key is
    # configured; the legacy 3DGS provider / placeholder path stays intact.
    deepseek_api_key: SecretStr | None = None
    deepseek_base_url: str = "https://api.deepseek.com/v1"
    deepseek_model: str = "deepseek-flash"
    deepseek_timeout_seconds: float = Field(default=90.0, gt=0, le=300)
    deepseek_max_tokens: int = Field(default=8192, ge=512, le=65536)
    deepseek_thinking: Literal["disabled", "low", "high", "max"] = "disabled"
    deepseek_max_images: int = Field(default=5, ge=1, le=8)
    deepseek_image_detail: Literal["low", "high", "auto"] = "high"
    deepseek_verify_tls: bool = True
    # Alternative OpenAI-compatible kernel (e.g. the Qwen comparison runs).
    # Same wire protocol as DeepSeek; the DeepSeek-specific `thinking`
    # parameter is not sent to other providers.  Timeout / max tokens reuse
    # the deepseek_* settings.
    qwen_api_key: SecretStr | None = None
    qwen_base_url: str = "https://agi.tongji.edu.cn/v1"
    qwen_model: str = "Qwen4-35B-A3B"
    # Campus/VPN gateways often resolve to private addresses; the kernel's
    # SSRF guard refuses them unless the operator explicitly acknowledges it.
    qwen_allow_private_endpoint: bool = False
    procedural_model_root: Path | None = None
    procedural_render_timeout_seconds: float = Field(default=90.0, gt=0, le=300)
    blender_executable: Path | None = None
    blender_render_timeout_seconds: float = 120.0
    # Optional bearer token guarding state-changing endpoints (POST/PUT/DELETE).
    # Unset keeps the loopback single-user behaviour; set it before exposing
    # the service beyond 127.0.0.1.
    api_token: SecretStr | None = None
    # Comma-separated CORS allow-list (e.g. "https://design.example.com").
    # Empty means same-origin only, which is correct for the bundled workbench.
    cors_origins: str = ""
    # TTL (days) for orphaned files in the uploads staging directory; a
    # background sweep at startup removes anything older than this.
    upload_ttl_days: int = 7


# Well-known placeholder secret values that must never be used in a real
# deployment. Rejecting them at startup prevents accidentally shipping an
# unprotected or misconfigured service.
_PLACEHOLDER_SECRETS = frozenset(
    {
        "replace-me",
        "replace_me",
        "changeme",
        "change-me",
        "secret",
        "password",
        "test",
        "dummy",
        "example",
        "sk-test",
        "your-api-key",
        "your_api_key",
    }
)


def _is_placeholder(value: str | None) -> bool:
    if value is None:
        return False
    normalized = value.strip().casefold()
    if not normalized:
        return False
    if normalized in _PLACEHOLDER_SECRETS:
        return True
    return normalized.startswith("replace-me") or normalized.startswith("replace_me")


def require_agent_credentials(settings: Settings) -> tuple[str, str, str, str]:
    """Return (base_url, app_id, api_key, user_id) or raise a clear error."""
    if not settings.semantic_agent_base_url or not settings.semantic_agent_base_url.strip():
        raise AgentConfigurationError("DESIGN_SEMANTIC_AGENT_BASE_URL 未配置。")
    app_id = (settings.semantic_agent_app_id or "").strip()
    if not app_id:
        raise AgentConfigurationError(
            "DESIGN_SEMANTIC_AGENT_APP_ID 未配置；请填写已发布智能体的 APPID。"
        )
    api_key = settings.semantic_agent_api_key.get_secret_value() if settings.semantic_agent_api_key else ""
    if not api_key.strip():
        raise AgentConfigurationError(
            "DESIGN_SEMANTIC_AGENT_API_KEY 未配置；请在平台「发布 → API 密钥」创建后写入 .env。"
        )
    user_id = (settings.semantic_agent_user_id or "").strip() or "residential-design-backend"
    return (
        settings.semantic_agent_base_url.strip().rstrip("/"),
        app_id,
        api_key.strip(),
        user_id,
    )


def load_settings() -> Settings:
    settings = Settings()
    problems: list[str] = []
    api_key = (
        settings.semantic_agent_api_key.get_secret_value()
        if settings.semantic_agent_api_key
        else None
    )
    if settings.agent_mode == "external" and _is_placeholder(api_key):
        problems.append(
            "DESIGN_SEMANTIC_AGENT_API_KEY 使用了占位符值；请配置真实密钥或移除该变量。"
        )
    vision_key = (
        settings.vision_agent_api_key.get_secret_value()
        if settings.vision_agent_api_key
        else None
    )
    if settings.vision_agent_mode in {"external", "openai_compatible"} and _is_placeholder(
        vision_key
    ):
        problems.append(
            "DESIGN_VISION_AGENT_API_KEY 使用了占位符值；请配置真实密钥或移除该变量。"
        )
    if _is_placeholder(settings.api_token and settings.api_token.get_secret_value()):
        problems.append(
            "DESIGN_API_TOKEN 使用了占位符值；请配置真实令牌或移除该变量。"
        )
    if problems:
        raise AgentConfigurationError("; ".join(problems))
    return settings
