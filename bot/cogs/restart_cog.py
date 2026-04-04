from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot.services.restart_service import RestartRequest, RestartService
from bot.services.status_service import StatusService
from bot.utils.admin_ui import build_admin_embed, generate_admin_audit_id
from bot.utils.shutdown import graceful_shutdown

logger = logging.getLogger(__name__)


class RestartCog(commands.Cog):
    def __init__(self, bot: commands.Bot, restart_service: RestartService, status_service: StatusService) -> None:
        self.bot = bot
        self.restart_service = restart_service
        self.status_service = status_service

    @app_commands.command(name="restart", description="Admin-only graceful restart.")
    async def restart(self, interaction: discord.Interaction) -> None:
        audit_id = generate_admin_audit_id(prefix="RST")
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=build_admin_embed(
                    title="Access Denied",
                    description="This command is only available in servers.",
                    style="error",
                    action="restart",
                    reason_code="GUILD_ONLY",
                    audit_id=audit_id,
                ),
                ephemeral=True,
            )
            return

        role_ids = {role.id for role in interaction.user.roles} if isinstance(interaction.user, discord.Member) else set()
        decision = self.restart_service.validate_restart_request(
            RestartRequest(user_id=interaction.user.id, role_ids=role_ids)
        )

        if not decision.allowed:
            logger.info(
                "audit.command.restart.denied user_id=%s guild_id=%s reason_code=%s audit_id=%s",
                interaction.user.id,
                getattr(interaction.guild, "id", None),
                decision.reason_code,
                audit_id,
            )
            embed = build_admin_embed(
                title="Restart Denied",
                description=decision.reason,
                style="error",
                action="restart",
                reason_code=decision.reason_code,
                audit_id=audit_id,
                next_step="Verify your admin allowlist or role access, then retry.",
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        logger.info(
            "audit.command.restart.approved user_id=%s guild_id=%s reason_code=%s audit_id=%s",
            interaction.user.id,
            getattr(interaction.guild, "id", None),
            decision.reason_code,
            audit_id,
        )
        embed = build_admin_embed(
            title="Restart Authorized",
            description="Starting graceful shutdown...",
            style="warning",
            action="restart",
            reason_code=decision.reason_code,
            audit_id=audit_id,
        )
        clear_after_seconds = max(30, int(getattr(self.bot, "shutdown_grace_seconds", 15)) + 30)
        await interaction.response.send_message(embed=embed, ephemeral=True, delete_after=clear_after_seconds)
        execution = await self.restart_service.execute_restart(
            request=RestartRequest(user_id=interaction.user.id, role_ids=role_ids),
            announce_restart=self._announce_restart,
            shutdown=lambda: self._shutdown_with_ack_cleanup(interaction),
        )
        logger.info(
            "audit.command.restart.execution user_id=%s guild_id=%s allowed=%s reason_code=%s audit_id=%s",
            interaction.user.id,
            getattr(interaction.guild, "id", None),
            execution.allowed,
            execution.reason_code,
            audit_id,
        )
        if not execution.allowed:
            embed = build_admin_embed(
                title="Restart Failed",
                description=execution.reason,
                style="error",
                action="restart",
                reason_code=execution.reason_code,
                audit_id=audit_id,
                next_step="Check bot logs and restart prerequisites before trying again.",
            )
            await interaction.followup.send(embed=embed, ephemeral=True)

    async def _clear_restart_acknowledgement(self, interaction: discord.Interaction) -> None:
        try:
            await interaction.delete_original_response()
        except (AttributeError, discord.HTTPException):
            logger.debug("Unable to clear restart acknowledgement message.", exc_info=True)

    async def _announce_restart(self, user_id: int) -> None:
        status_channel_id = getattr(self.bot, "status_channel_id", None)
        if status_channel_id is None:
            return

        channel = self.bot.get_channel(status_channel_id)
        if channel is None:
            logger.warning("Unable to post restart status; channel id=%s not found.", status_channel_id)
            return
        await self.status_service.report_shutdown_start(
            channel,
            initiated_by=user_id,
            reason="Manual /restart command",
        )

    async def _shutdown_bot(self) -> None:
        shutdown_grace_seconds = int(getattr(self.bot, "shutdown_grace_seconds", 15))
        await graceful_shutdown(self.bot, timeout_seconds=shutdown_grace_seconds)

    async def _shutdown_with_ack_cleanup(self, interaction: discord.Interaction) -> None:
        await self._clear_restart_acknowledgement(interaction)
        await self._shutdown_bot()


async def setup(bot: commands.Bot) -> None:
    service: RestartService = bot.restart_service  # type: ignore[attr-defined]
    status_service: StatusService = bot.status_service  # type: ignore[attr-defined]
    command_guild_id = getattr(bot, "command_guild_id", None)
    if command_guild_id is None:
        raise ValueError("command_guild_id is required for RestartCog setup.")
    await bot.add_cog(
        RestartCog(bot, service, status_service),
        guild=discord.Object(id=command_guild_id),
    )
