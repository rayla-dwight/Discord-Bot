import json

import pytest

from bot.utils.config import ConfigError, load_settings, save_runtime_overrides, validate_override_value


def test_load_settings_requires_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DISCORD_BOT_TOKEN", raising=False)
    with pytest.raises(ConfigError):
        load_settings()


def test_load_settings_parses_valid_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "token")
    monkeypatch.setenv("STATUS_CHANNEL_ID", "123")
    monkeypatch.setenv("COMMAND_GUILD_ID", "1435764651072688293")
    monkeypatch.setenv("RESTART_ADMIN_USER_IDS", "1,2")
    monkeypatch.setenv("RESTART_ADMIN_ROLE_IDS", "7,8")
    monkeypatch.setenv("SHUTDOWN_GRACE_SECONDS", "20")
    monkeypatch.setenv("RELATIONSHIP_REQUESTS_CHANNEL_ID", "555")
    monkeypatch.setenv("RELATIONSHIP_UPDATES_CHANNEL_ID", "777")
    monkeypatch.setenv("RELATIONSHIP_DASHBOARD_CHANNEL_ID", "999")

    settings = load_settings()

    assert settings.status_channel_id == 123
    assert settings.command_guild_id == 1435764651072688293
    assert settings.restart_admin_user_ids == {1, 2}
    assert settings.restart_admin_role_ids == {7, 8}
    assert settings.shutdown_grace_seconds == 20
    assert settings.relationship_requests_channel_id == 555
    assert settings.relationship_updates_channel_id == 777
    assert settings.relationship_dashboard_channel_id == 999


def test_load_settings_rejects_invalid_shutdown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "token")
    monkeypatch.setenv("COMMAND_GUILD_ID", "123")
    monkeypatch.setenv("SHUTDOWN_GRACE_SECONDS", "abc")

    with pytest.raises(ConfigError):
        load_settings()


def test_load_settings_rejects_invalid_command_guild_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "token")
    monkeypatch.setenv("COMMAND_GUILD_ID", "not-an-int")

    with pytest.raises(ConfigError):
        load_settings()


def test_load_settings_requires_command_guild_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "token")
    monkeypatch.delenv("COMMAND_GUILD_ID", raising=False)

    with pytest.raises(ConfigError):
        load_settings()


def test_load_settings_applies_runtime_overrides(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    override_file = tmp_path / "runtime_overrides.local.json"
    monkeypatch.setenv("BOT_RUNTIME_OVERRIDES_FILE", str(override_file))
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "token")
    monkeypatch.setenv("COMMAND_GUILD_ID", "123")
    monkeypatch.setenv("SHUTDOWN_GRACE_SECONDS", "15")

    save_runtime_overrides({"SHUTDOWN_GRACE_SECONDS": "30", "LOG_LEVEL": "DEBUG"})

    settings = load_settings()

    assert settings.shutdown_grace_seconds == 30
    assert settings.log_level == "DEBUG"


def test_load_settings_rejects_invalid_override_file(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    override_file = tmp_path / "runtime_overrides.local.json"
    override_file.write_text(json.dumps(["bad"]), encoding="utf-8")
    monkeypatch.setenv("BOT_RUNTIME_OVERRIDES_FILE", str(override_file))
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "token")
    monkeypatch.setenv("COMMAND_GUILD_ID", "123")

    with pytest.raises(ConfigError):
        load_settings()


def test_validate_override_value_exposes_reason_code_for_invalid_int() -> None:
    with pytest.raises(ConfigError) as exc:
        validate_override_value("STATUS_CHANNEL_ID", "abc")
    assert exc.value.reason_code == "INVALID_INT_VALUE"


def test_validate_override_value_rejects_empty_relationship_db_path() -> None:
    with pytest.raises(ConfigError) as exc:
        validate_override_value("RELATIONSHIPS_DB_PATH", "")
    assert exc.value.reason_code == "EMPTY_DB_PATH"


def test_validate_override_value_rejects_invalid_relationship_requests_channel_id() -> None:
    with pytest.raises(ConfigError) as exc:
        validate_override_value("RELATIONSHIP_REQUESTS_CHANNEL_ID", "abc")
    assert exc.value.reason_code == "INVALID_INT_VALUE"


def test_validate_override_value_rejects_invalid_relationship_updates_channel_id() -> None:
    with pytest.raises(ConfigError) as exc:
        validate_override_value("RELATIONSHIP_UPDATES_CHANNEL_ID", "abc")
    assert exc.value.reason_code == "INVALID_INT_VALUE"


def test_validate_override_value_rejects_invalid_relationship_dashboard_channel_id() -> None:
    with pytest.raises(ConfigError) as exc:
        validate_override_value("RELATIONSHIP_DASHBOARD_CHANNEL_ID", "abc")
    assert exc.value.reason_code == "INVALID_INT_VALUE"


def test_validate_override_value_accepts_relationship_dashboard_text() -> None:
    validate_override_value(
        "RELATIONSHIP_DASHBOARD_TEXT",
        "Custom dashboard instructions for members.",
    )
