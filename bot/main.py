from __future__ import annotations

import asyncio
import logging
import os
import discord
from discord.ext import commands

from bot.utils.ephemeral import EphemeralMessageManager, send_managed_ephemeral
from bot.utils.family_tree_renderer import FamilyTreeRenderUnavailable, ensure_graphviz_runtime
from bot.services.status_service import StatusService
from bot.services.relationship_service import RelationshipService
from bot.services.restart_service import RestartService
from bot.utils.config import ConfigError, Settings, is_test_mode, load_settings
from bot.utils.logger import configure_logging

logger = logging.getLogger(__name__)
RESTART_REQUESTED_EXIT_CODE = 85
RESTART_BOOT_TIMEOUT_SECONDS = 15


class AdoptionBot(commands.Bot):
    def __init__(
        self,
        *,
        settings: Settings | None = None,
        restart_service: RestartService,
        status_service: StatusService,
        status_channel_id: int | None,
        command_guild_id: int | None,
        shutdown_grace_seconds: int,
        relationship_service: RelationshipService,
        relationship_requests_channel_id: int | None,
        relationship_updates_channel_id: int | None = None,
        relationship_dashboard_channel_id: int | None = None,
        relationship_dashboard_message_id: int | None = None,
    ) -> None:
        intents = discord.Intents.default()
        super().__init__(command_prefix="!", intents=intents)
        self.settings = settings or Settings(
            discord_bot_token="",
            status_channel_id=status_channel_id,
            command_guild_id=command_guild_id,
            restart_admin_user_ids=set(),
            restart_admin_role_ids=set(),
            shutdown_grace_seconds=shutdown_grace_seconds,
            relationship_requests_channel_id=relationship_requests_channel_id,
            relationship_updates_channel_id=relationship_updates_channel_id,
            relationship_dashboard_channel_id=relationship_dashboard_channel_id,
            relationship_dashboard_message_id=relationship_dashboard_message_id,
        )
        self.restart_service = restart_service
        self.status_service = status_service
        self.status_channel_id = status_channel_id
        self.command_guild_id = command_guild_id
        self.shutdown_grace_seconds = shutdown_grace_seconds
        self.relationship_service = relationship_service
        self.relationship_requests_channel_id = relationship_requests_channel_id
        self.relationship_updates_channel_id = relationship_updates_channel_id
        self.relationship_dashboard_channel_id = relationship_dashboard_channel_id
        self.relationship_dashboard_message_id = relationship_dashboard_message_id
        self.ephemeral_message_manager = EphemeralMessageManager()
        self._commands_synced = False
        self._shutdown_status_reported = False
        self._restart_status_watchdog: asyncio.Task[None] | None = None
        self._pending_restart_first_interaction_logged = False
        self.tree.on_error = self.on_app_command_error

    def _command_scope_guild(self) -> discord.Object | None:
        if self.command_guild_id is None:
            return None
        return discord.Object(id=self.command_guild_id)

    def _remove_legacy_admin_commands(self, *, guild: discord.Object) -> None:
        for command_name in (
            "restart",
            "admin_setup",
            "admin_relationship",
            "admin_relationship_type",
            "admin_relationship_request",
            "admin_relationship_user",
        ):
            self.tree.remove_command(command_name, guild=guild)

    async def setup_hook(self) -> None:
        command_guild = self._command_scope_guild()
        if command_guild is None:
            raise ConfigError("COMMAND_GUILD_ID is required for guild-scoped slash command registration.")
        self.tree.clear_commands(guild=command_guild)

        await self.load_extension("bot.cogs.ping_cog")
        await self.load_extension("bot.cogs.relationship_cog")
        await self.load_extension("bot.cogs.admin_cog")
        self._remove_legacy_admin_commands(guild=command_guild)

        if self._commands_synced:
            logger.info("Slash commands already synced; skipping duplicate sync.")
            return

        await self.tree.sync(guild=command_guild)
        self._commands_synced = True
        logger.info("Synced slash commands once to guild_id=%s", self.command_guild_id)
        try:
            ensure_graphviz_runtime()
        except FamilyTreeRenderUnavailable as exc:
            logger.warning("Family tree rendering runtime check failed during startup: %s", exc)
        except Exception:
            logger.warning("Unexpected family tree runtime check failure during startup.", exc_info=True)
        else:
            logger.info("Family tree rendering runtime check passed.")
        has_pending_restart_ack = getattr(self.status_service, "has_pending_restart_ack", lambda: False)
        if has_pending_restart_ack():
            self._restart_status_watchdog = asyncio.create_task(self._watch_pending_restart_status())

    async def _watch_pending_restart_status(self) -> None:
        await asyncio.sleep(RESTART_BOOT_TIMEOUT_SECONDS)
        has_pending_restart_ack = getattr(self.status_service, "has_pending_restart_ack", lambda: False)
        if has_pending_restart_ack():
            try:
                await self.status_service.report_pending_restart_failure(
                    self,
                    reason=f"The bot did not report ready within {RESTART_BOOT_TIMEOUT_SECONDS} seconds after restart.",
                )
            except Exception:
                logger.warning("Failed to report pending restart failure from watchdog.", exc_info=True)

    async def on_ready(self) -> None:
        logger.info("Logged in as %s (%s)", self.user, getattr(self.user, "id", None))
        if self._restart_status_watchdog is not None:
            self._restart_status_watchdog.cancel()
            self._restart_status_watchdog = None
        try:
            await self.change_presence(status=discord.Status.online)
        except Exception:
            logger.warning("Failed to set bot presence to online during ready.", exc_info=True)
        has_pending_restart_ack = getattr(self.status_service, "has_pending_restart_ack", lambda: False)
        if has_pending_restart_ack():
            try:
                await self.status_service.report_pending_restart_success(self)
            except Exception:
                logger.warning("Failed to report pending restart success on ready.", exc_info=True)
        if self.status_channel_id is None:
            return

        channel = self.get_channel(self.status_channel_id)
        if channel is None:
            logger.warning("STATUS_CHANNEL_ID=%s not found in cache; attempting fetch.", self.status_channel_id)
            try:
                channel = await self.fetch_channel(self.status_channel_id)
            except (discord.HTTPException, discord.Forbidden, discord.NotFound):
                logger.warning("Failed to fetch STATUS_CHANNEL_ID=%s.", self.status_channel_id, exc_info=True)
                return
        try:
            await self.status_service.report_online(channel)
        except Exception:
            logger.warning("Failed to report online status on ready.", exc_info=True)

    async def on_app_command_error(
        self,
        interaction: discord.Interaction,
        error: discord.app_commands.AppCommandError,
    ) -> None:
        correlation_id = getattr(interaction, "id", None)
        command_name = getattr(getattr(interaction, "command", None), "qualified_name", "<unknown>")

        logger.exception(
            "Unhandled app command error. correlation_id=%s command=%s user_id=%s guild_id=%s",
            correlation_id,
            command_name,
            getattr(interaction.user, "id", None),
            getattr(interaction.guild, "id", None),
            exc_info=error,
        )
        self.status_service.record_runtime_error(f"App command error ({command_name}): {error}")
        has_pending_restart_ack = getattr(self.status_service, "has_pending_restart_ack", lambda: False)
        if has_pending_restart_ack() and not self._pending_restart_first_interaction_logged:
            logger.warning(
                "First interaction after restart failed. correlation_id=%s command=%s user_id=%s guild_id=%s",
                correlation_id,
                command_name,
                getattr(interaction.user, "id", None),
                getattr(interaction.guild, "id", None),
            )
            self.status_service.record_runtime_error(
                f"First interaction after restart failed ({command_name}) correlation_id={correlation_id}"
            )
            self._pending_restart_first_interaction_logged = True

        message = (
            "Something went wrong while processing that command. "
            f"If this keeps happening, contact staff with correlation ID `{correlation_id}`."
        )

        try:
            if interaction.response.is_done():
                await send_managed_ephemeral(interaction, content=message)
                return
            await send_managed_ephemeral(interaction, content=message)
        except Exception:
            logger.warning(
                "Failed to send app-command error response. correlation_id=%s command=%s",
                correlation_id,
                command_name,
                exc_info=True,
            )

    async def close(self) -> None:
        try:
            await self.ephemeral_message_manager.shutdown()
        except Exception:
            logger.warning("Failed to clean up managed ephemeral responses during shutdown.", exc_info=True)
        if not self._shutdown_status_reported and self.status_channel_id is not None:
            channel = self.get_channel(self.status_channel_id)
            if channel is not None:
                try:
                    await self.status_service.report_shutdown_complete(channel)
                    self._shutdown_status_reported = True
                except Exception:
                    logger.warning("Failed to report shutdown completion status.", exc_info=True)
        await super().close()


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
    relationship_service = RelationshipService(db_path=settings.relationships_db_path)
    bot = create_bot(
        settings=settings,
        restart_service=restart_service,
        status_service=StatusService(),
        relationship_service=relationship_service,
    )
    if is_test_mode():
        logger.info("CODEX=TRUE detected; running in simulation mode. Discord API connection is disabled.")
        return

    bot.run(settings.discord_bot_token)
    if restart_service.restart_requested:
        logger.info(
            "Restart requested via /restart; exiting process with code %s so the service manager relaunches it.",
            RESTART_REQUESTED_EXIT_CODE,
        )
        os._exit(RESTART_REQUESTED_EXIT_CODE)


def create_bot(
    *,
    settings: Settings,
    restart_service: RestartService,
    status_service: StatusService,
    relationship_service: RelationshipService,
) -> AdoptionBot:
    return AdoptionBot(
        settings=settings,
        restart_service=restart_service,
        status_service=status_service,
        status_channel_id=settings.status_channel_id,
        command_guild_id=settings.command_guild_id,
        shutdown_grace_seconds=settings.shutdown_grace_seconds,
        relationship_service=relationship_service,
        relationship_requests_channel_id=settings.relationship_requests_channel_id,
        relationship_updates_channel_id=settings.relationship_updates_channel_id,
        relationship_dashboard_channel_id=settings.relationship_dashboard_channel_id,
        relationship_dashboard_message_id=settings.relationship_dashboard_message_id,
    )


if __name__ == "__main__":
    try:
        run()
    except ConfigError as exc:
        logger.critical("Configuration error: %s", exc)
        StatusService().record_runtime_error(f"Configuration error: {exc}")

        raise SystemExit(1) from exc
    except Exception:
        logger.exception(
            "Unhandled fatal error while starting/running the bot. "
            "Check `journalctl -u adoption-bot.service -n 200 --no-pager` for details."
        )
        StatusService().record_runtime_error("Unhandled fatal error while starting/running the bot.")

        raise SystemExit(1)
