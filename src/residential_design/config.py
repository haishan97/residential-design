from __future__ import annotations

import json
import sqlite3
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


WireAPI = Literal["responses", "chat_completions", "anthropic_messages"]
ProviderMode = Literal["ccswitch", "environment", "mock"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="DESIGN_",
        extra="ignore",
    )

    app_name: str = "Residential Design API"
    app_version: str = "0.1.0"
    provider_mode: ProviderMode = "ccswitch"
    model_base_url: str | None = None
    model_api_key: SecretStr | None = None
    model_wire_api: WireAPI | None = None
    intent_model: str = "gpt-5.6-sol"
    intent_provider: str = "ccswitch:ahei"
    intent_fallback_provider: str = "zcode:ahei"
    intent_fallback_model: str = "glm-5.3"
    vision_primary_model: str = "kimi-k3"
    vision_primary_provider: str = "zcode:ahei"
    vision_secondary_model: str = "deepseek-v4-flash-vision-exp"
    vision_secondary_provider: str = "zcode:ahei-ds"
    vision_secondary_text_fallback_model: str = "deepseek-v4-pro"
    model_timeout_seconds: float = 90.0
    model_max_retries: int = 2
    intent_primary_timeout_seconds: float = 90.0
    intent_primary_max_retries: int = 1
    intent_fallback_timeout_seconds: float = 45.0
    intent_fallback_max_retries: int = 0
    model_verify_tls: bool = True
    database_path: Path = Path("data/runtime/residential-design.db")
    asset_root: Path | None = None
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


@dataclass(frozen=True)
class ProviderConnection:
    source: str
    base_url: str
    api_key: SecretStr
    wire_api: WireAPI
    configured_model: str | None = None
    available_models: tuple[str, ...] = ()

    @property
    def redacted_base_url(self) -> str:
        return self.base_url.rstrip("/")


class ProviderConfigurationError(RuntimeError):
    pass


def _normalize_wire_api(value: str | None) -> WireAPI:
    normalized = (value or "responses").strip().lower().replace("-", "_")
    if normalized in {"chat", "chat_completions", "chat_completion"}:
        return "chat_completions"
    if normalized == "responses":
        return "responses"
    if normalized in {"anthropic", "anthropic_messages", "messages"}:
        return "anthropic_messages"
    raise ProviderConfigurationError(f"Unsupported wire API: {value}")


def _connection_from_codex_config(
    *, config: dict, raw_key: str, source: str
) -> ProviderConnection:
    provider_name = config.get("model_provider")
    providers = config.get("model_providers", {})
    provider = providers.get(provider_name, {}) if provider_name else {}
    base_url = provider.get("base_url")
    if not isinstance(base_url, str) or not base_url.strip():
        raise ProviderConfigurationError(
            f"Active Codex provider '{provider_name}' has no base_url"
        )
    return ProviderConnection(
        source=source,
        base_url=base_url.rstrip("/"),
        api_key=SecretStr(raw_key),
        wire_api=_normalize_wire_api(provider.get("wire_api")),
        configured_model=config.get("model"),
    )


def _read_ccswitch_database_connection(home: Path) -> ProviderConnection:
    database_path = home / ".cc-switch" / "cc-switch.db"
    if not database_path.is_file():
        raise ProviderConfigurationError(f"ccSwitch database not found: {database_path}")
    try:
        connection = sqlite3.connect(
            f"file:{database_path.as_posix()}?mode=ro", uri=True
        )
        try:
            row = connection.execute(
                "SELECT id, name, settings_config FROM providers "
                "WHERE app_type = 'codex' AND is_current = 1 "
                "ORDER BY updated_at DESC LIMIT 1"
            ).fetchone()
        except sqlite3.OperationalError:
            # Older ccSwitch schemas do not expose updated_at on providers.
            row = connection.execute(
                "SELECT id, name, settings_config FROM providers "
                "WHERE app_type = 'codex' AND is_current = 1 LIMIT 1"
            ).fetchone()
        finally:
            connection.close()
    except sqlite3.Error as exc:
        raise ProviderConfigurationError(f"Cannot read ccSwitch database: {exc}") from exc
    if row is None:
        raise ProviderConfigurationError("ccSwitch has no current Codex provider")

    provider_id, provider_name, settings_json = row
    try:
        payload = json.loads(settings_json)
        raw_key = payload.get("auth", {}).get("OPENAI_API_KEY")
        raw_config = payload.get("config")
        if not isinstance(raw_key, str) or not raw_key:
            raise ProviderConfigurationError(
                f"ccSwitch provider '{provider_name}' has no OPENAI_API_KEY"
            )
        if not isinstance(raw_config, str) or not raw_config:
            raise ProviderConfigurationError(
                f"ccSwitch provider '{provider_name}' has no Codex config"
            )
        config = tomllib.loads(raw_config)
    except (json.JSONDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ProviderConfigurationError(
            f"ccSwitch provider '{provider_name}' contains invalid configuration"
        ) from exc
    return _connection_from_codex_config(
        config=config,
        raw_key=raw_key,
        source=f"ccswitch:database:codex:{provider_id}",
    )


def _read_ccswitch_ahei_connection(home: Path) -> ProviderConnection:
    connection = _read_ccswitch_database_connection(home)
    if "ahei" not in connection.base_url.lower():
        raise ProviderConfigurationError(
            "The current ccSwitch Codex provider is not an ahei endpoint"
        )
    return connection


def _read_zcode_connection(home: Path, provider_name: str) -> ProviderConnection:
    config_path = home / ".zcode" / "v2" / "config.json"
    if not config_path.is_file():
        raise ProviderConfigurationError(f"ZCode config not found: {config_path}")
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ProviderConfigurationError("ZCode config contains invalid JSON") from exc
    matches = [
        (provider_id, provider)
        for provider_id, provider in config.get("provider", {}).items()
        if provider.get("name", "").casefold() == provider_name.casefold()
    ]
    if len(matches) != 1:
        raise ProviderConfigurationError(
            f"Expected one ZCode provider named '{provider_name}', found {len(matches)}"
        )
    provider_id, provider = matches[0]
    options = provider.get("options", {})
    base_url = options.get("baseURL")
    api_key = options.get("apiKey")
    kind = provider.get("kind")
    if kind != "anthropic":
        raise ProviderConfigurationError(
            f"ZCode provider '{provider_name}' uses unsupported kind '{kind}'"
        )
    if not isinstance(base_url, str) or not base_url:
        raise ProviderConfigurationError(
            f"ZCode provider '{provider_name}' has no baseURL"
        )
    if not isinstance(api_key, str) or not api_key:
        raise ProviderConfigurationError(
            f"ZCode provider '{provider_name}' has no API key"
        )
    return ProviderConnection(
        source=f"zcode:{provider_name}:{provider_id}",
        base_url=base_url.rstrip("/"),
        api_key=SecretStr(api_key),
        wire_api="anthropic_messages",
        available_models=tuple(provider.get("models", {}).keys()),
    )


def resolve_named_connection(
    reference: str, *, home: Path | None = None
) -> ProviderConnection:
    resolved_home = home or Path.home()
    if reference == "ccswitch:ahei":
        return _read_ccswitch_ahei_connection(resolved_home)
    if reference.startswith("zcode:"):
        return _read_zcode_connection(resolved_home, reference.split(":", 1)[1])
    raise ProviderConfigurationError(f"Unknown provider reference: {reference}")


def _read_codex_disk_connection(home: Path) -> ProviderConnection:
    config_path = home / ".codex" / "config.toml"
    auth_path = home / ".codex" / "auth.json"
    if not config_path.is_file():
        raise ProviderConfigurationError(f"ccSwitch Codex config not found: {config_path}")
    if not auth_path.is_file():
        raise ProviderConfigurationError(f"ccSwitch Codex auth not found: {auth_path}")

    with config_path.open("rb") as handle:
        config = tomllib.load(handle)

    auth = json.loads(auth_path.read_text(encoding="utf-8"))
    raw_key = auth.get("OPENAI_API_KEY")
    if not isinstance(raw_key, str) or not raw_key:
        raise ProviderConfigurationError("OPENAI_API_KEY is missing from Codex auth")

    return _connection_from_codex_config(
        config=config,
        raw_key=raw_key,
        source=f"ccswitch:fallback:codex-disk:{config.get('model_provider')}",
    )


def resolve_provider_connection(
    settings: Settings, *, home: Path | None = None
) -> ProviderConnection | None:
    if settings.provider_mode == "mock":
        return None

    if settings.provider_mode == "environment":
        if not settings.model_base_url or not settings.model_api_key:
            raise ProviderConfigurationError(
                "Environment mode requires DESIGN_MODEL_BASE_URL and "
                "DESIGN_MODEL_API_KEY"
            )
        return ProviderConnection(
            source="environment",
            base_url=settings.model_base_url.rstrip("/"),
            api_key=settings.model_api_key,
            wire_api=_normalize_wire_api(settings.model_wire_api),
        )

    resolved_home = home or Path.home()
    try:
        connection = _read_ccswitch_database_connection(resolved_home)
    except ProviderConfigurationError as database_error:
        try:
            connection = _read_codex_disk_connection(resolved_home)
        except ProviderConfigurationError as disk_error:
            raise ProviderConfigurationError(
                f"ccSwitch database unavailable ({database_error}); "
                f"Codex disk fallback unavailable ({disk_error})"
            ) from disk_error
    # Explicit project values override ccSwitch while retaining missing values.
    return ProviderConnection(
        source=connection.source,
        base_url=(settings.model_base_url or connection.base_url).rstrip("/"),
        api_key=settings.model_api_key or connection.api_key,
        wire_api=_normalize_wire_api(settings.model_wire_api or connection.wire_api),
        configured_model=connection.configured_model,
    )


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


def load_settings() -> Settings:
    settings = Settings()
    problems: list[str] = []
    if _is_placeholder(settings.model_api_key and settings.model_api_key.get_secret_value()):
        problems.append(
            "DESIGN_MODEL_API_KEY 使用了占位符值；请配置真实密钥或移除该变量。"
        )
    if _is_placeholder(settings.api_token and settings.api_token.get_secret_value()):
        problems.append(
            "DESIGN_API_TOKEN 使用了占位符值；请配置真实令牌或移除该变量。"
        )
    if problems:
        raise ProviderConfigurationError("; ".join(problems))
    return settings


def resolve_role_model(
    requested_model: str, connection: ProviderConnection | None
) -> str:
    if requested_model != "ccswitch-current":
        return requested_model
    if connection and connection.configured_model:
        return connection.configured_model
    if connection is None:
        return "mock-intent"
    raise ProviderConfigurationError(
        "DESIGN_INTENT_MODEL=ccswitch-current but the active provider has no model"
    )
