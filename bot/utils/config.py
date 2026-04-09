from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

OVERRIDEABLE_ENV_VARS = {
    "DISCORD_BOT_TOKEN",
    "STATUS_CHANNEL_ID",
    "COMMAND_GUILD_ID",
    "RESTART_ADMIN_USER_IDS",
    "RESTART_ADMIN_ROLE_IDS",
    "LOG_LEVEL",
    "SHUTDOWN_GRACE_SECONDS",
    "RELATIONSHIPS_DB_PATH",
    "RELATIONSHIP_REQUESTS_CHANNEL_ID",
    "RELATIONSHIP_UPDATES_CHANNEL_ID",
    "RELATIONSHIP_DASHBOARD_CHANNEL_ID",
    "RELATIONSHIP_DASHBOARD_MESSAGE_ID",
    "RELATIONSHIP_DASHBOARD_TEXT",
    "RELATIONSHIP_ANNOUNCEMENT_TEMPLATE_PET",
    "RELATIONSHIP_ANNOUNCEMENT_TEMPLATE_PARTNER",
    "RELATIONSHIP_ANNOUNCEMENT_TEMPLATE_GENERIC",
    "RELATIONSHIP_ANNOUNCEMENT_TEMPLATE_ENDED",
    "RELATIONSHIP_ANNOUNCEMENT_TEMPLATE_MEMBER_LEFT",
    "RELATIONSHIP_REQUIRED_ROLES_CREATE",
    "RELATIONSHIP_REQUIRED_ROLES_ACCEPT",
    "RELATIONSHIP_REQUIRED_ROLES_END",
}

SENSITIVE_ENV_VARS = {
    "DISCORD_BOT_TOKEN",
}

ADMIN_SETUP_VISIBLE_ENV_VARS = OVERRIDEABLE_ENV_VARS - SENSITIVE_ENV_VARS


def is_test_mode() -> bool:
    return os.getenv("CODEX", "").upper() == "TRUE"


@dataclass(slots=True)
class Settings:
    discord_bot_token: str
    status_channel_id: int | None
    command_guild_id: int | None
    restart_admin_user_ids: set[int]
    restart_admin_role_ids: set[int]
    log_level: str = "INFO"
    shutdown_grace_seconds: int = 15
    relationships_db_path: str = "relationships.sqlite3"
    relationship_requests_channel_id: int | None = None
    relationship_updates_channel_id: int | None = None
    relationship_dashboard_channel_id: int | None = None
    relationship_dashboard_message_id: int | None = None
    relationship_dashboard_text: str | None = None
    relationship_announcement_template_pet: str | None = None
    relationship_announcement_template_partner: str | None = None
    relationship_announcement_template_generic: str | None = None
    relationship_announcement_template_ended: str | None = None
    relationship_announcement_template_member_left: str | None = None
    relationship_required_roles_create: set[int] | None = None
    relationship_required_roles_accept: set[int] | None = None
    relationship_required_roles_end: set[int] | None = None


class ConfigError(ValueError):
    """Raised when required configuration is invalid."""

    def __init__(self, message: str, *, reason_code: str = "CONFIG_INVALID") -> None:
        super().__init__(message)
        self.reason_code = reason_code


def _parse_csv_int_set(raw: str | None) -> set[int]:
    if not raw:
        return set()

    values: set[int] = set()
    for part in raw.split(","):
        piece = part.strip()
        if not piece:
            continue
        try:
            values.add(int(piece))
        except ValueError as exc:
            raise ConfigError(f"Invalid integer value: {piece}", reason_code="INVALID_INT_SET") from exc
    return values


def _get_overrides_path() -> Path:
    return Path(os.getenv("BOT_RUNTIME_OVERRIDES_FILE", "runtime_overrides.local.json"))


def load_runtime_overrides() -> dict[str, str]:
    path = _get_overrides_path()
    if not path.exists():
        return {}

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"Failed to read runtime overrides from {path}: {exc}") from exc

    if not isinstance(payload, dict):
        raise ConfigError(f"Runtime overrides file must contain a JSON object: {path}")

    overrides: dict[str, str] = {}
    for key, value in payload.items():
        if key not in OVERRIDEABLE_ENV_VARS:
            logger.warning("Ignoring unknown runtime override key: %s", key)
            continue
        if value is None:
            continue
        if not isinstance(value, str):
            raise ConfigError(f"Override value for {key} must be a string")
        overrides[key] = value
    return overrides


def save_runtime_overrides(overrides: dict[str, str]) -> Path:
    path = _get_overrides_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(overrides, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def get_effective_config_values() -> dict[str, str | None]:
    values: dict[str, str | None] = {key: os.getenv(key) for key in OVERRIDEABLE_ENV_VARS}
    values.update(load_runtime_overrides())
    return values


def validate_override_value(key: str, raw_value: str) -> None:
    if key not in OVERRIDEABLE_ENV_VARS:
        raise ConfigError(f"Unknown override key: {key}", reason_code="UNKNOWN_OVERRIDE_KEY")

    if key == "DISCORD_BOT_TOKEN":
        if not raw_value.strip():
            raise ConfigError("DISCORD_BOT_TOKEN cannot be empty", reason_code="EMPTY_TOKEN")
        return

    if key in {
        "STATUS_CHANNEL_ID",
        "COMMAND_GUILD_ID",
        "SHUTDOWN_GRACE_SECONDS",
        "RELATIONSHIP_REQUESTS_CHANNEL_ID",
        "RELATIONSHIP_UPDATES_CHANNEL_ID",
        "RELATIONSHIP_DASHBOARD_CHANNEL_ID",
        "RELATIONSHIP_DASHBOARD_MESSAGE_ID",
    }:
        try:
            int(raw_value)
        except ValueError as exc:
            raise ConfigError(f"{key} must be an integer", reason_code="INVALID_INT_VALUE") from exc
        return

    if key in {"RESTART_ADMIN_USER_IDS", "RESTART_ADMIN_ROLE_IDS"}:
        _parse_csv_int_set(raw_value)
        return

    if key == "RELATIONSHIPS_DB_PATH":
        if not raw_value.strip():
            raise ConfigError("RELATIONSHIPS_DB_PATH cannot be empty", reason_code="EMPTY_DB_PATH")
        return


def settings_to_overrides(settings: Settings) -> dict[str, str]:
    return {
        "DISCORD_BOT_TOKEN": settings.discord_bot_token,
        "STATUS_CHANNEL_ID": "" if settings.status_channel_id is None else str(settings.status_channel_id),
        "COMMAND_GUILD_ID": "" if settings.command_guild_id is None else str(settings.command_guild_id),
        "RESTART_ADMIN_USER_IDS": ",".join(str(v) for v in sorted(settings.restart_admin_user_ids)),
        "RESTART_ADMIN_ROLE_IDS": ",".join(str(v) for v in sorted(settings.restart_admin_role_ids)),
        "LOG_LEVEL": settings.log_level,
        "SHUTDOWN_GRACE_SECONDS": str(settings.shutdown_grace_seconds),
        "RELATIONSHIPS_DB_PATH": settings.relationships_db_path,
        "RELATIONSHIP_REQUESTS_CHANNEL_ID": (
            ""
            if settings.relationship_requests_channel_id is None
            else str(settings.relationship_requests_channel_id)
        ),
        "RELATIONSHIP_UPDATES_CHANNEL_ID": (
            ""
            if settings.relationship_updates_channel_id is None
            else str(settings.relationship_updates_channel_id)
        ),
        "RELATIONSHIP_DASHBOARD_CHANNEL_ID": (
            ""
            if settings.relationship_dashboard_channel_id is None
            else str(settings.relationship_dashboard_channel_id)
        ),
        "RELATIONSHIP_DASHBOARD_MESSAGE_ID": (
            ""
            if settings.relationship_dashboard_message_id is None
            else str(settings.relationship_dashboard_message_id)
        ),
        "RELATIONSHIP_DASHBOARD_TEXT": settings.relationship_dashboard_text or "",
    }


def load_settings() -> Settings:
    cwd = Path.cwd()
    logger.info("Loading settings from process environment (cwd=%s).", cwd)
    logger.info("Environment file hint: %s", os.getenv("BOT_ENV_FILE", "/home/ubuntu/adoption_bot/.env"))

    config_values = get_effective_config_values()

    token = config_values.get("DISCORD_BOT_TOKEN")
    if not token:
        logger.error("Missing required env var DISCORD_BOT_TOKEN (found=%s).", bool(token))
        raise ConfigError("DISCORD_BOT_TOKEN is required.")
    logger.info("DISCORD_BOT_TOKEN found (length=%s).", len(token))

    status_channel_id_raw = config_values.get("STATUS_CHANNEL_ID")
    if status_channel_id_raw:
        try:
            status_channel_id = int(status_channel_id_raw)
        except ValueError as exc:
            logger.error("STATUS_CHANNEL_ID must be an integer, got: %s", status_channel_id_raw)
            raise ConfigError(f"Invalid STATUS_CHANNEL_ID: {status_channel_id_raw}") from exc
    else:
        status_channel_id = None
    logger.info("STATUS_CHANNEL_ID raw value: %s", status_channel_id_raw if status_channel_id_raw else "<unset>")

    command_guild_id_raw = config_values.get("COMMAND_GUILD_ID")
    if not command_guild_id_raw:
        logger.error("Missing required env var COMMAND_GUILD_ID for guild-scoped command sync.")
        raise ConfigError("COMMAND_GUILD_ID is required.")
    try:
        command_guild_id = int(command_guild_id_raw)
    except ValueError as exc:
        logger.error("COMMAND_GUILD_ID must be an integer, got: %s", command_guild_id_raw)
        raise ConfigError(f"Invalid COMMAND_GUILD_ID: {command_guild_id_raw}") from exc
    logger.info("COMMAND_GUILD_ID raw value: %s", command_guild_id_raw if command_guild_id_raw else "<unset>")

    restart_admin_user_ids_raw = config_values.get("RESTART_ADMIN_USER_IDS")
    restart_admin_role_ids_raw = config_values.get("RESTART_ADMIN_ROLE_IDS")
    logger.info("RESTART_ADMIN_USER_IDS raw value: %s", restart_admin_user_ids_raw if restart_admin_user_ids_raw else "<unset>")
    logger.info("RESTART_ADMIN_ROLE_IDS raw value: %s", restart_admin_role_ids_raw if restart_admin_role_ids_raw else "<unset>")

    log_level = config_values.get("LOG_LEVEL") or "INFO"
    shutdown_grace_seconds_raw = config_values.get("SHUTDOWN_GRACE_SECONDS") or "15"
    relationships_db_path = config_values.get("RELATIONSHIPS_DB_PATH") or "relationships.sqlite3"
    relationship_requests_channel_id_raw = config_values.get("RELATIONSHIP_REQUESTS_CHANNEL_ID")
    relationship_updates_channel_id_raw = config_values.get("RELATIONSHIP_UPDATES_CHANNEL_ID")
    relationship_dashboard_channel_id_raw = config_values.get("RELATIONSHIP_DASHBOARD_CHANNEL_ID")
    relationship_dashboard_message_id_raw = config_values.get("RELATIONSHIP_DASHBOARD_MESSAGE_ID")
    relationship_dashboard_text = config_values.get("RELATIONSHIP_DASHBOARD_TEXT")
    logger.info("LOG_LEVEL raw value: %s", log_level)
    logger.info("SHUTDOWN_GRACE_SECONDS raw value: %s", shutdown_grace_seconds_raw)
    logger.info("RELATIONSHIPS_DB_PATH raw value: %s", relationships_db_path)
    logger.info(
        "RELATIONSHIP_REQUESTS_CHANNEL_ID raw value: %s",
        relationship_requests_channel_id_raw if relationship_requests_channel_id_raw else "<unset>",
    )
    logger.info(
        "RELATIONSHIP_UPDATES_CHANNEL_ID raw value: %s",
        relationship_updates_channel_id_raw if relationship_updates_channel_id_raw else "<unset>",
    )
    logger.info(
        "RELATIONSHIP_DASHBOARD_CHANNEL_ID raw value: %s",
        relationship_dashboard_channel_id_raw if relationship_dashboard_channel_id_raw else "<unset>",
    )
    logger.info(
        "RELATIONSHIP_DASHBOARD_MESSAGE_ID raw value: %s",
        relationship_dashboard_message_id_raw if relationship_dashboard_message_id_raw else "<unset>",
    )
    logger.info(
        "RELATIONSHIP_DASHBOARD_TEXT raw value: %s",
        relationship_dashboard_text if relationship_dashboard_text else "<unset>",
    )

    try:
        shutdown_grace_seconds = int(shutdown_grace_seconds_raw)
    except ValueError as exc:
        logger.error("SHUTDOWN_GRACE_SECONDS must be an integer, got: %s", shutdown_grace_seconds_raw)
        raise ConfigError(f"Invalid SHUTDOWN_GRACE_SECONDS: {shutdown_grace_seconds_raw}") from exc

    if relationship_requests_channel_id_raw:
        try:
            relationship_requests_channel_id = int(relationship_requests_channel_id_raw)
        except ValueError as exc:
            logger.error(
                "RELATIONSHIP_REQUESTS_CHANNEL_ID must be an integer, got: %s",
                relationship_requests_channel_id_raw,
            )
            raise ConfigError(
                f"Invalid RELATIONSHIP_REQUESTS_CHANNEL_ID: {relationship_requests_channel_id_raw}"
            ) from exc
    else:
        relationship_requests_channel_id = None

    if relationship_updates_channel_id_raw:
        try:
            relationship_updates_channel_id = int(relationship_updates_channel_id_raw)
        except ValueError as exc:
            logger.error(
                "RELATIONSHIP_UPDATES_CHANNEL_ID must be an integer, got: %s",
                relationship_updates_channel_id_raw,
            )
            raise ConfigError(
                f"Invalid RELATIONSHIP_UPDATES_CHANNEL_ID: {relationship_updates_channel_id_raw}"
            ) from exc
    else:
        relationship_updates_channel_id = None

    if relationship_dashboard_channel_id_raw:
        try:
            relationship_dashboard_channel_id = int(relationship_dashboard_channel_id_raw)
        except ValueError as exc:
            logger.error(
                "RELATIONSHIP_DASHBOARD_CHANNEL_ID must be an integer, got: %s",
                relationship_dashboard_channel_id_raw,
            )
            raise ConfigError(
                f"Invalid RELATIONSHIP_DASHBOARD_CHANNEL_ID: {relationship_dashboard_channel_id_raw}"
            ) from exc
    else:
        relationship_dashboard_channel_id = None

    if relationship_dashboard_message_id_raw:
        try:
            relationship_dashboard_message_id = int(relationship_dashboard_message_id_raw)
        except ValueError as exc:
            logger.error(
                "RELATIONSHIP_DASHBOARD_MESSAGE_ID must be an integer, got: %s",
                relationship_dashboard_message_id_raw,
            )
            raise ConfigError(
                f"Invalid RELATIONSHIP_DASHBOARD_MESSAGE_ID: {relationship_dashboard_message_id_raw}"
            ) from exc
    else:
        relationship_dashboard_message_id = None

    return Settings(
        discord_bot_token=token,
        status_channel_id=status_channel_id,
        command_guild_id=command_guild_id,
        restart_admin_user_ids=_parse_csv_int_set(restart_admin_user_ids_raw),
        restart_admin_role_ids=_parse_csv_int_set(restart_admin_role_ids_raw),
        log_level=log_level,
        shutdown_grace_seconds=shutdown_grace_seconds,
        relationships_db_path=relationships_db_path,
        relationship_requests_channel_id=relationship_requests_channel_id,
        relationship_updates_channel_id=relationship_updates_channel_id,
        relationship_dashboard_channel_id=relationship_dashboard_channel_id,
        relationship_dashboard_message_id=relationship_dashboard_message_id,
        relationship_dashboard_text=relationship_dashboard_text,
    )
