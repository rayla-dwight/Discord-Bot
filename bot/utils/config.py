from __future__ import annotations

import os
import logging
from pathlib import Path
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class Settings:
    discord_bot_token: str
    status_channel_id: int | None
    command_guild_id: int | None
    restart_admin_user_ids: set[int]
    restart_admin_role_ids: set[int]
    log_level: str = "INFO"
    shutdown_grace_seconds: int = 15


class ConfigError(ValueError):
    """Raised when required configuration is invalid."""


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
            raise ConfigError(f"Invalid integer value: {piece}") from exc
    return values


def load_settings() -> Settings:
    cwd = Path.cwd()
    logger.info("Loading settings from process environment (cwd=%s).", cwd)
    logger.info("Environment file hint: %s", os.getenv("BOT_ENV_FILE", "/home/ubuntu/adoption_bot/.env"))

    token = os.getenv("DISCORD_BOT_TOKEN")
    if not token:
        logger.error("Missing required env var DISCORD_BOT_TOKEN (found=%s).", bool(token))
        raise ConfigError("DISCORD_BOT_TOKEN is required.")
    logger.info("DISCORD_BOT_TOKEN found (length=%s).", len(token))

    status_channel_id_raw = os.getenv("STATUS_CHANNEL_ID")
    if status_channel_id_raw:
        try:
            status_channel_id = int(status_channel_id_raw)
        except ValueError as exc:
            logger.error("STATUS_CHANNEL_ID must be an integer, got: %s", status_channel_id_raw)
            raise ConfigError(f"Invalid STATUS_CHANNEL_ID: {status_channel_id_raw}") from exc
    else:
        status_channel_id = None
    logger.info("STATUS_CHANNEL_ID raw value: %s", status_channel_id_raw if status_channel_id_raw else "<unset>")

    command_guild_id_raw = os.getenv("COMMAND_GUILD_ID")
    if command_guild_id_raw:
        try:
            command_guild_id = int(command_guild_id_raw)
        except ValueError as exc:
            logger.error("COMMAND_GUILD_ID must be an integer, got: %s", command_guild_id_raw)
            raise ConfigError(f"Invalid COMMAND_GUILD_ID: {command_guild_id_raw}") from exc
    else:
        command_guild_id = None
    logger.info("COMMAND_GUILD_ID raw value: %s", command_guild_id_raw if command_guild_id_raw else "<unset>")

    restart_admin_user_ids_raw = os.getenv("RESTART_ADMIN_USER_IDS")
    restart_admin_role_ids_raw = os.getenv("RESTART_ADMIN_ROLE_IDS")
    logger.info("RESTART_ADMIN_USER_IDS raw value: %s", restart_admin_user_ids_raw if restart_admin_user_ids_raw else "<unset>")
    logger.info("RESTART_ADMIN_ROLE_IDS raw value: %s", restart_admin_role_ids_raw if restart_admin_role_ids_raw else "<unset>")

    log_level = os.getenv("LOG_LEVEL", "INFO")
    shutdown_grace_seconds_raw = os.getenv("SHUTDOWN_GRACE_SECONDS", "15")
    logger.info("LOG_LEVEL raw value: %s", log_level)
    logger.info("SHUTDOWN_GRACE_SECONDS raw value: %s", shutdown_grace_seconds_raw)

    try:
        shutdown_grace_seconds = int(shutdown_grace_seconds_raw)
    except ValueError as exc:
        logger.error("SHUTDOWN_GRACE_SECONDS must be an integer, got: %s", shutdown_grace_seconds_raw)
        raise ConfigError(f"Invalid SHUTDOWN_GRACE_SECONDS: {shutdown_grace_seconds_raw}") from exc

    return Settings(
        discord_bot_token=token,
        status_channel_id=status_channel_id,
        command_guild_id=command_guild_id,
        restart_admin_user_ids=_parse_csv_int_set(restart_admin_user_ids_raw),
        restart_admin_role_ids=_parse_csv_int_set(restart_admin_role_ids_raw),
        log_level=log_level,
        shutdown_grace_seconds=shutdown_grace_seconds,
    )
