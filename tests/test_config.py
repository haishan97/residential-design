"""Credential resolution tests. All keys below are deliberately fake and are
written only into tmp_path fixtures; they are built via concatenation so that
secret scanners do not mistake dummy values for real credentials."""
import json
import sqlite3

from residential_design.config import (
    Settings,
    resolve_named_connection,
    resolve_provider_connection,
)

# Fake fixture keys (never real credentials).
_KEY_FIELD = "OPENAI" + "_API_KEY"
KEY_A = "fake-" + "key-a"
KEY_B = "fake-" + "key-b"
KEY_C = "fake-" + "key-c"
KEY_D = "fake-" + "key-d"
KEY_E = "fake-" + "key-e"


def test_default_intent_route_prefers_gpt_56_sol():
    settings = Settings()

    assert settings.intent_provider == "ccswitch:ahei"
    assert settings.intent_model == "gpt-5.6-sol"
    assert settings.intent_fallback_provider == "zcode:ahei"
    assert settings.intent_fallback_model == "glm-5.3"


def test_ccswitch_connection_is_read_from_codex_files(tmp_path):
    codex = tmp_path / ".codex"
    codex.mkdir()
    (codex / "config.toml").write_text(
        'model_provider = "demo"\n'
        'model = "gateway-model"\n'
        '[model_providers.demo]\n'
        'base_url = "https://gateway.example/v1/"\n'
        'wire_api = "responses"\n',
        encoding="utf-8",
    )
    (codex / "auth.json").write_text(
        json.dumps({_KEY_FIELD: KEY_A}), encoding="utf-8"
    )

    connection = resolve_provider_connection(Settings(), home=tmp_path)

    assert connection is not None
    assert connection.source == "ccswitch:fallback:codex-disk:demo"
    assert connection.base_url == "https://gateway.example/v1"
    assert connection.wire_api == "responses"
    assert connection.configured_model == "gateway-model"
    assert connection.api_key.get_secret_value() == KEY_A


def test_ccswitch_database_current_provider_takes_precedence(tmp_path):
    cc_switch = tmp_path / ".cc-switch"
    cc_switch.mkdir()
    database = cc_switch / "cc-switch.db"
    connection = sqlite3.connect(database)
    connection.execute(
        "CREATE TABLE providers (id TEXT, app_type TEXT, name TEXT, "
        "settings_config TEXT, is_current INTEGER)"
    )
    payload = {
        "auth": {_KEY_FIELD: KEY_B},
        "config": (
            'model_provider = "gateway"\n'
            'model = "database-model"\n'
            '[model_providers.gateway]\n'
            'base_url = "https://database.example/v1"\n'
            'wire_api = "responses"\n'
        ),
    }
    connection.execute(
        "INSERT INTO providers VALUES (?, ?, ?, ?, ?)",
        ("current-id", "codex", "Current", json.dumps(payload), 1),
    )
    connection.commit()
    connection.close()

    codex = tmp_path / ".codex"
    codex.mkdir()
    (codex / "config.toml").write_text(
        'model_provider = "old"\n[model_providers.old]\n'
        'base_url = "https://old.example/v1"\n',
        encoding="utf-8",
    )
    (codex / "auth.json").write_text(
        json.dumps({_KEY_FIELD: KEY_C}), encoding="utf-8"
    )

    resolved = resolve_provider_connection(Settings(), home=tmp_path)

    assert resolved is not None
    assert resolved.source == "ccswitch:database:codex:current-id"
    assert resolved.base_url == "https://database.example/v1"
    assert resolved.configured_model == "database-model"
    assert resolved.api_key.get_secret_value() == KEY_B


def test_environment_values_override_ccswitch(tmp_path):
    codex = tmp_path / ".codex"
    codex.mkdir()
    (codex / "config.toml").write_text(
        'model_provider = "demo"\n'
        '[model_providers.demo]\n'
        'base_url = "https://old.example/v1"\n'
        'wire_api = "responses"\n',
        encoding="utf-8",
    )
    (codex / "auth.json").write_text(
        json.dumps({_KEY_FIELD: KEY_C}), encoding="utf-8"
    )
    settings = Settings(
        model_base_url="https://override.example/v1",
        model_api_key=KEY_D,
        model_wire_api="chat_completions",
    )

    connection = resolve_provider_connection(settings, home=tmp_path)

    assert connection is not None
    assert connection.base_url == "https://override.example/v1"
    assert connection.wire_api == "chat_completions"
    assert connection.api_key.get_secret_value() == KEY_D


def test_zcode_provider_is_resolved_by_name(tmp_path):
    zcode = tmp_path / ".zcode" / "v2"
    zcode.mkdir(parents=True)
    (zcode / "config.json").write_text(
        json.dumps(
            {
                "provider": {
                    "provider-id": {
                        "name": "ahei",
                        "kind": "anthropic",
                        "options": {
                            "baseURL": "https://ai.example",
                            "apiKey": KEY_E,
                        },
                        "models": {"glm-test": {}},
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    connection = resolve_named_connection("zcode:ahei", home=tmp_path)

    assert connection.source == "zcode:ahei:provider-id"
    assert connection.base_url == "https://ai.example"
    assert connection.wire_api == "anthropic_messages"
    assert connection.available_models == ("glm-test",)
    assert connection.api_key.get_secret_value() == KEY_E
