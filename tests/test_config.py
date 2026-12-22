"""External-agent configuration tests.

No real credentials are used here: fake keys are built by concatenation and
written only into temporary fixtures.
"""
from __future__ import annotations

import pytest

from residential_design.config import (
    AgentConfigurationError,
    Settings,
    load_settings,
    require_agent_credentials,
)
from residential_design.agents import build_semantic_agent

FAKE_KEY = "fake-" + "external-agent-key"


def test_default_mode_is_external_semantic_agent_without_embedded_model_route():
    settings = Settings(_env_file=None)

    assert settings.agent_mode == "external"
    assert settings.semantic_agent_base_url == "https://agent-platform.example.com/api/proxy/api/v1"
    assert settings.semantic_agent_label == "住宅设计语义服务智能体"
    assert settings.semantic_agent_vision_enabled is False
    assert not hasattr(settings, "intent_provider")
    assert not hasattr(settings, "model_api_key")
    assert not hasattr(settings, "vision_primary_provider")


def test_require_agent_credentials_returns_complete_tuple():
    settings = Settings(
        _env_file=None,
        semantic_agent_base_url="https://agent.example/api/proxy/api/v1/",
        semantic_agent_app_id="app-demo-001",
        semantic_agent_api_key=FAKE_KEY,
        semantic_agent_user_id="backend-user",
    )

    assert require_agent_credentials(settings) == (
        "https://agent.example/api/proxy/api/v1",
        "app-demo-001",
        FAKE_KEY,
        "backend-user",
    )


def test_require_agent_credentials_reports_missing_app_id():
    settings = Settings(_env_file=None, semantic_agent_api_key=FAKE_KEY)

    with pytest.raises(AgentConfigurationError, match="APP_ID"):
        require_agent_credentials(settings)


def test_require_agent_credentials_reports_missing_key():
    settings = Settings(_env_file=None, semantic_agent_app_id="app-demo-001")

    with pytest.raises(AgentConfigurationError, match="API_KEY"):
        require_agent_credentials(settings)


def test_mock_mode_loads_without_any_credentials(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DESIGN_AGENT_MODE", "mock")
    for name in (
        "DESIGN_SEMANTIC_AGENT_APP_ID",
        "DESIGN_SEMANTIC_AGENT_API_KEY",
        "DESIGN_SEMANTIC_AGENT_BASE_URL",
    ):
        monkeypatch.delenv(name, raising=False)

    settings = load_settings()

    assert settings.agent_mode == "mock"


def test_external_mode_without_credentials_starts_but_agent_reports_configuration_error(
    monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DESIGN_AGENT_MODE", "external")
    for name in ("DESIGN_SEMANTIC_AGENT_APP_ID", "DESIGN_SEMANTIC_AGENT_API_KEY"):
        monkeypatch.delenv(name, raising=False)

    settings = load_settings()
    assert settings.agent_mode == "external"
    with pytest.raises(AgentConfigurationError, match="APP_ID"):
        build_semantic_agent(settings)


def test_placeholder_agent_key_is_rejected(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DESIGN_AGENT_MODE", "external")
    monkeypatch.setenv("DESIGN_SEMANTIC_AGENT_APP_ID", "app-demo-001")
    monkeypatch.setenv("DESIGN_SEMANTIC_AGENT_API_KEY", "replace-me")

    with pytest.raises(AgentConfigurationError, match="占位符"):
        load_settings()
