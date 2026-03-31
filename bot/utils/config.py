from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(slots=True)
class Settings:
    discord_bot_token: str
    status_channel_id: int | None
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
    token = os.getenv("DISCORD_BOT_TOKEN")
    if not token:
        raise ConfigError("DISCORD_BOT_TOKEN is required.")

    status_channel_id_raw = os.getenv("STATUS_CHANNEL_ID")
    status_channel_id = int(status_channel_id_raw) if status_channel_id_raw else None

    return Settings(
        discord_bot_token=token,
        status_channel_id=status_channel_id,
        restart_admin_user_ids=_parse_csv_int_set(os.getenv("RESTART_ADMIN_USER_IDS")),
        restart_admin_role_ids=_parse_csv_int_set(os.getenv("RESTART_ADMIN_ROLE_IDS")),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        shutdown_grace_seconds=int(os.getenv("SHUTDOWN_GRACE_SECONDS", "15")),
    )
