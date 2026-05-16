# EevieTheFox
#
# Adoption Bot
# Admin View Handler
# This module hosts a handler class for admin views

#********** TO DO **********#
# create handlers
# clean up dependencies

#********** Imports **********#
from __future__ import annotations

from typing import TYPE_CHECKING

import discord

from bot.utils.ephemeral import send_managed_ephemeral
from bot.cogs.admin_config_ui import build_admin_embed, generate_admin_audit_id
from bot.services.relationship_admin_service import AdminDebugRelationshipResult

if TYPE_CHECKING:
    from bot.cogs.admin_cog import AdminCog


class AdminViewHandler:
    """Public handler boundary for admin UI views."""

    def __init__(self, cog: "AdminCog") -> None:
        self.cog = cog
        self.relationship_queries = cog.relationship_queries
        self.relationship_admin_service = cog.relationship_admin_service
        self.relationship_service = cog.relationship_service

    async def send_ephemeral_response(
            self,
            interaction: discord.Interaction,
            *,
            content: str | None = None,
            embed: discord.Embed | None = None,
            view: discord.ui.View | None = None,
    ) -> None:
        await send_managed_ephemeral(
            interaction,
            content=content,
            embed=embed,
            view=view,
        )

    def cache_relationship_display_names(
            self,
            *users: discord.abc.User | None,
    ) -> None:
        for user in users:
            if user is None:
                continue

            self.relationship_service.update_user_display_name(
                user_id=user.id,
                display_name=user.display_name,
            )

    async def handle_relationship_request_view(
            self,
            interaction: discord.Interaction,
            *,
            user: discord.User | None = None,
            request_id: str | None = None,
    ) -> None:
        result: AdminDebugRelationshipResult = self.relationship_admin_service.debug_relationship(
            user_id=user.id if user is not None else None,
            request_id=request_id,
        )

        if not result.allowed:
            await self.send_ephemeral_response(
                interaction,
                embed=build_admin_embed(
                    title="No Relationship Rows",
                    description=result.reason,
                    style="info",
                    action="moderator.relationship.request-view",
                    reason_code=result.reason_code,
                    audit_id=generate_admin_audit_id(prefix="MODREQ"),
                    next_step="Try a different user or provide a specific request ID.",
                ),
            )
            return

        chunks = self._chunk_message_lines(result.lines)

        first = True
        for chunk in chunks:
            if first:
                await self.send_ephemeral_response(interaction, content=chunk)
                first = False
            else:
                await interaction.followup.send(chunk, ephemeral=True)

    async def handle_relationship_request_approve(
        self,
        interaction: discord.Interaction,
        *,
        request_id: str | None = None,
        user: discord.User | None = None,
    ) -> None:
        await self.cog.handle_relationship_request_approve(
            interaction,
            request_id=request_id,
            user=user,
        )

    async def handle_relationship_request_update(
        self,
        interaction: discord.Interaction,
        *,
        request_id: str | None = None,
        user: discord.User | None = None,
        attribute: str,
        attribute_value: str,
    ) -> None:
        await self.cog.handle_relationship_request_update(
            interaction,
            request_id=request_id,
            user=user,
            attribute=attribute,
            attribute_value=attribute_value,
        )

    async def prompt_clear_relationship_history(
        self,
        interaction: discord.Interaction,
        *,
        user: discord.User,
    ) -> None:
        await self.cog.prompt_clear_relationship_history(
            interaction,
            user=user,
        )

    def get_request_participant_for_action(
            self,
            request_id: str,
            *,
            role: str,
    ) -> discord.abc.User:
        return self.relationship_queries.request_participant_for_action(
            request_id,
            role=role,
        )

    def guided_request_picker_options(self) -> list[discord.SelectOption]:
        return self.relationship_queries.guided_request_picker_options()

    @staticmethod
    def _chunk_message_lines(lines: list[str], max_length: int = 1800) -> list[str]:
        chunks: list[str] = []
        current = ""

        for line in lines:
            candidate = f"{current}\n{line}" if current else line

            if len(candidate) <= max_length:
                current = candidate
            else:
                if current:
                    chunks.append(current)
                current = line

        if current:
            chunks.append(current)

        return chunks