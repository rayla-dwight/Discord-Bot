from __future__ import annotations

import json

import pytest

from bot.utils.config import (
    ConfigError,
    _get_overrides_path,
    _parse_csv_int_set,
    get_effective_config_values,
    is_test_mode,
    load_runtime_overrides,
    save_runtime_overrides,
    settings_to_overrides,
    validate_override_value,
)


def test_is_test_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODEX", "TRUE")
    assert is_test_mode()
    monkeypatch.setenv("CODEX", "false")
    assert not is_test_mode()


def test_parse_csv_int_set_handles_empty_and_invalid() -> None:
    assert _parse_csv_int_set(None) == set()
    assert _parse_csv_int_set("1,2, 2") == {1, 2}
    with pytest.raises(ConfigError):
        _parse_csv_int_set("1,abc")


def test_get_overrides_path_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BOT_RUNTIME_OVERRIDES_FILE", raising=False)
    assert _get_overrides_path().name == "runtime_overrides.local.json"


def test_runtime_overrides_load_save(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    path = tmp_path / "x.json"
    monkeypatch.setenv("BOT_RUNTIME_OVERRIDES_FILE", str(path))
    save_runtime_overrides({"LOG_LEVEL": "DEBUG", "UNKNOWN": "x"})

    data = load_runtime_overrides()
    assert data == {"LOG_LEVEL": "DEBUG"}


def test_load_runtime_overrides_raises_on_invalid_type(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    path = tmp_path / "x.json"
    path.write_text(json.dumps({"LOG_LEVEL": 1}), encoding="utf-8")
    monkeypatch.setenv("BOT_RUNTIME_OVERRIDES_FILE", str(path))
    with pytest.raises(ConfigError):
        load_runtime_overrides()


def test_get_effective_config_values_prefers_file(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    path = tmp_path / "x.json"
    monkeypatch.setenv("BOT_RUNTIME_OVERRIDES_FILE", str(path))
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    save_runtime_overrides({"LOG_LEVEL": "DEBUG"})
    assert get_effective_config_values()["LOG_LEVEL"] == "DEBUG"


def test_validate_override_value() -> None:
    validate_override_value("LOG_LEVEL", "INFO")
    validate_override_value("STATUS_CHANNEL_ID", "1")
    validate_override_value("RESTART_ADMIN_USER_IDS", "1,2")
    with pytest.raises(ConfigError):
        validate_override_value("BAD", "1")


def test_settings_to_overrides() -> None:
    from bot.utils.config import Settings

    payload = settings_to_overrides(
        Settings(
            discord_bot_token="abc",
            status_channel_id=None,
            command_guild_id=2,
            restart_admin_user_ids={3, 1},
            restart_admin_role_ids={5},
            log_level="DEBUG",
            shutdown_grace_seconds=10,
        )
    )
    assert payload["DISCORD_BOT_TOKEN"] == "abc"
    assert payload["STATUS_CHANNEL_ID"] == ""
    assert payload["RESTART_ADMIN_USER_IDS"] == "1,3"
