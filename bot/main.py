from __future__ import annotations

import logging
import os
import discord
from discord.ext import commands

from bot.services.status_service import StatusService
from bot.services.restart_service import RestartService
from bot.utils.config import ConfigError, Settings, is_test_mode, load_settings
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
        command_guild_id: int | None,
        shutdown_grace_seconds: int,
    ) -> None:
        intents = discord.Intents.default()
        super().__init__(command_prefix="!", intents=intents)
        self.restart_service = restart_service
        self.status_service = status_service
        self.status_channel_id = status_channel_id
        self.command_guild_id = command_guild_id
        self.shutdown_grace_seconds = shutdown_grace_seconds
        self._commands_synced = False

    def _command_scope_guild(self) -> discord.Object | None:
        if self.command_guild_id is None:
            return None
        return discord.Object(id=self.command_guild_id)

    async def setup_hook(self) -> None:
        command_guild = self._command_scope_guild()
        if command_guild is not None:
            self.tree.clear_commands(guild=command_guild)

        await self.load_extension("bot.cogs.ping_cog")
        await self.load_extension("bot.cogs.restart_cog")
        await self.load_extension("bot.cogs.admin_setup_cog")

        if self._commands_synced:
            logger.info("Slash commands already synced; skipping duplicate sync.")
            return

        if command_guild is not None:
            await self.tree.sync(guild=command_guild)
            self._commands_synced = True
            logger.info("Synced slash commands once to guild_id=%s", self.command_guild_id)
            return

        await self.tree.sync()
        self._commands_synced = True
        logger.info("Synced slash commands globally")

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
    log_file = os.getenv("LOG_FILE")
    configure_logging(bootstrap_log_level, log_file=log_file)

    settings = load_settings()
    configure_logging(settings.log_level, log_file=log_file)

    restart_service = RestartService(
        allowed_users=settings.restart_admin_user_ids,
        allowed_roles=settings.restart_admin_role_ids,
    )
    bot = create_bot(settings=settings, restart_service=restart_service, status_service=StatusService())
    if is_test_mode():
        logger.info("CODEX=TRUE detected; running in simulation mode. Discord API connection is disabled.")
        return

    bot.run(settings.discord_bot_token)
    if restart_service.restart_requested:
        logger.info(
            "Restart requested via /restart; exiting process with code %s so the service manager relaunches it.",
            RESTART_REQUESTED_EXIT_CODE,
        )
        raise SystemExit(RESTART_REQUESTED_EXIT_CODE)


def create_bot(
    *,
    settings: Settings,
    restart_service: RestartService,
    status_service: StatusService,
) -> AdoptionBot:
    return AdoptionBot(
        restart_service=restart_service,
        status_service=status_service,
        status_channel_id=settings.status_channel_id,
        command_guild_id=settings.command_guild_id,
        shutdown_grace_seconds=settings.shutdown_grace_seconds,
    )


if __name__ == "__main__":
    try:
        run()
    except ConfigError as exc:
        logger.critical("Configuration error: %s", exc)

        raise SystemExit(1) from exc
    except Exception:
        logger.exception(
            "Unhandled fatal error while starting/running the bot. "
            "Check `journalctl -u adoption-bot.service -n 200 --no-pager` for details."
        )

        raise SystemExit(1)
