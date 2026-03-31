from __future__ import annotations

import logging
import os
import sys
import traceback

import discord
from discord.ext import commands

from bot.services.status_service import StatusService
from bot.services.restart_service import RestartService
from bot.utils.config import ConfigError, load_settings
from bot.utils.logger import configure_logging

logger = logging.getLogger(__name__)
RESTART_REQUESTED_EXIT_CODE = 85


class AdoptionBot(commands.Bot):
    def __init__(
        self,
        *,
        restart_service: RestartService,
        status_service: StatusService,
        status_channel_id: int | None,
        shutdown_grace_seconds: int,
    ) -> None:
        intents = discord.Intents.default()
        super().__init__(command_prefix="!", intents=intents)
        self.restart_service = restart_service
        self.status_service = status_service
        self.status_channel_id = status_channel_id
        self.shutdown_grace_seconds = shutdown_grace_seconds

    async def setup_hook(self) -> None:
        await self.load_extension("bot.cogs.ping_cog")
        await self.load_extension("bot.cogs.restart_cog")
        await self.tree.sync()

    async def on_ready(self) -> None:
        logger.info("Logged in as %s (%s)", self.user, getattr(self.user, "id", None))
        if self.status_channel_id is None:
            return

        channel = self.get_channel(self.status_channel_id)
        if channel is None:
            logger.warning("STATUS_CHANNEL_ID=%s not found in cache.", self.status_channel_id)
            return
        await self.status_service.report_online(channel)


def run() -> None:
    bootstrap_log_level = os.getenv("LOG_LEVEL", "INFO")
    log_file = os.getenv("LOG_FILE", "logs/adoption_bot.log")
    configure_logging(bootstrap_log_level, log_file=log_file)

    settings = load_settings()
    configure_logging(settings.log_level, log_file=log_file)

    restart_service = RestartService(
        allowed_users=settings.restart_admin_user_ids,
        allowed_roles=settings.restart_admin_role_ids,
    )
    bot = AdoptionBot(
        restart_service=restart_service,
        status_service=StatusService(),
        status_channel_id=settings.status_channel_id,
        shutdown_grace_seconds=settings.shutdown_grace_seconds,
    )
    bot.run(settings.discord_bot_token)
    if restart_service.restart_requested:
        logger.info(
            "Restart requested via /restart; exiting process with code %s so the service manager relaunches it.",
            RESTART_REQUESTED_EXIT_CODE,
        )
        raise SystemExit(RESTART_REQUESTED_EXIT_CODE)


if __name__ == "__main__":
    try:
        run()
    except ConfigError as exc:
        logger.critical("Configuration error: %s", exc)
        sys.stderr.write(
            "FATAL: configuration error while starting adoption-bot: "
            f"{exc}\n"
            "Run: journalctl -u adoption-bot.service -n 200 --no-pager\n"
        )
        sys.stderr.flush()
        raise SystemExit(1) from exc
    except Exception:
        logger.exception(
            "Unhandled fatal error while starting/running the bot. "
            "Check `journalctl -u adoption-bot.service -n 200 --no-pager` for details."
        )
        sys.stderr.write(
            "FATAL: unhandled exception while starting/running adoption-bot.\n"
            "Run: journalctl -u adoption-bot.service -n 200 --no-pager\n"
        )
        traceback.print_exc(file=sys.stderr)
        sys.stderr.flush()
        raise SystemExit(1)
