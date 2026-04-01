from __future__ import annotations

import json

import discord
from discord import app_commands
from discord.ext import commands

from bot.services.relationship_service import RELATIONSHIP_TYPES, RelationshipService
from bot.services.restart_service import RestartRequest, RestartService


class RelationshipCog(commands.Cog):
    def __init__(
        self,
        bot: commands.Bot,
        relationship_service: RelationshipService,
        restart_service: RestartService,
    ) -> None:
        self.bot = bot
        self.relationship_service = relationship_service
        self.restart_service = restart_service

    @app_commands.command(name="relationship_create", description="Create a directed relationship request.")
    @app_commands.choices(
        relationship_type=[
            app_commands.Choice(name="owns_pet", value="owns_pet"),
            app_commands.Choice(name="significant_other", value="significant_other"),
        ]
    )
    @app_commands.describe(target="The target user", relationship_type="Relationship type")
    async def relationship_create(
        self,
        interaction: discord.Interaction,
        target: discord.User,
        relationship_type: str,
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("This command is only available in servers.", ephemeral=True)
            return

        decision = self.relationship_service.create_request(
            subject_id=interaction.user.id,
            relationship_type=relationship_type,
            object_id=target.id,
            metadata={
                "guild_id": getattr(interaction.guild, "id", None),
                "channel_id": getattr(interaction.channel, "id", None),
            },
        )
        await interaction.response.send_message(
            f"{decision.reason} (code: {decision.reason_code}, request_id: {decision.request_id})",
            ephemeral=True,
        )

    @app_commands.command(name="relationship_accept", description="Accept a pending relationship request.")
    async def relationship_accept(self, interaction: discord.Interaction, request_id: str) -> None:
        decision = self.relationship_service.accept_request(request_id=request_id, confirmer_id=interaction.user.id)
        await interaction.response.send_message(
            f"{decision.reason} (code: {decision.reason_code})",
            ephemeral=True,
        )

    @app_commands.command(name="relationship_reject", description="Reject a pending relationship request.")
    async def relationship_reject(self, interaction: discord.Interaction, request_id: str) -> None:
        decision = self.relationship_service.reject_request(request_id=request_id, confirmer_id=interaction.user.id)
        await interaction.response.send_message(
            f"{decision.reason} (code: {decision.reason_code})",
            ephemeral=True,
        )

    @app_commands.command(name="relationship_view", description="View relationship rows for a user.")
    async def relationship_view(
        self,
        interaction: discord.Interaction,
        user: discord.User | None = None,
        status: str | None = None,
        relationship_type: str | None = None,
        direction: str = "all",
    ) -> None:
        target_id = (user or interaction.user).id
        rows = self.relationship_service.list_relationships(
            user_id=target_id,
            status=status if status in {"pending", "accepted", "rejected"} else None,
            relationship_type=relationship_type,
            direction=direction if direction in {"outgoing", "incoming", "all"} else "all",
        )
        if not rows:
            await interaction.response.send_message("No relationships found for that filter.", ephemeral=True)
            return

        lines = [
            f"#{row.id} ({row.status}) {row.subject_id} --{row.relationship_type}--> {row.object_id}"
            for row in rows[:20]
        ]
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    def _is_admin_user(self, interaction: discord.Interaction) -> bool:
        if interaction.guild is None:
            return False

        member = interaction.user if isinstance(interaction.user, discord.Member) else None
        if member and member.guild_permissions.administrator:
            return True

        role_ids = {role.id for role in member.roles} if member else set()
        decision = self.restart_service.validate_restart_request(
            RestartRequest(user_id=interaction.user.id, role_ids=role_ids)
        )
        return decision.allowed

    @app_commands.command(name="admin_debug_relationship", description="Admin-only raw relationship data debug.")
    async def admin_debug_relationship(
        self,
        interaction: discord.Interaction,
        user: discord.User | None = None,
        request_id: str | None = None,
    ) -> None:
        if not self._is_admin_user(interaction):
            await interaction.response.send_message("You are not authorized to use this command.", ephemeral=True)
            return

        rows = self.relationship_service.debug_relationships(
            user_id=user.id if user is not None else None,
            request_id=request_id,
        )
        if not rows:
            await interaction.response.send_message("No relationship rows found.", ephemeral=True)
            return

        payload = [
            {
                "id": row.id,
                "subject_id": row.subject_id,
                "relationship_type": row.relationship_type,
                "object_id": row.object_id,
                "status": row.status,
                "created_at": row.created_at,
                "confirmed_at": row.confirmed_at,
                "metadata": row.metadata,
            }
            for row in rows
        ]
        raw = json.dumps(payload, indent=2, sort_keys=True)
        if len(raw) > 1800:
            raw = raw[:1800] + "\n...truncated"
        await interaction.response.send_message(f"```json\n{raw}\n```", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    service: RelationshipService = bot.relationship_service  # type: ignore[attr-defined]
    restart_service: RestartService = bot.restart_service  # type: ignore[attr-defined]
    command_guild_id = getattr(bot, "command_guild_id", None)
    if command_guild_id is not None:
        await bot.add_cog(RelationshipCog(bot, service, restart_service), guild=discord.Object(id=command_guild_id))
        return

    await bot.add_cog(RelationshipCog(bot, service, restart_service))
