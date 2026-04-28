# EevieTheFox
#
# Adoption Bot
# Relationship View Handler
# This module hosts a handler class for the view classes

#********** TO DO **********#
# define handlers
# refactor references

#********** Imports **********#
from __future__ import annotations
from typing import TYPE_CHECKING

# Discord Imports
import discord
if TYPE_CHECKING:
    from bot.cogs.relationship_cog import RelationshipCog

#********** Class Declaration **********#
class RelationshipViewHandler:
    """Public handler boundary for relationship UI views."""

    def __init__(self, cog: RelationshipCog) -> None:
        self.cog = cog

    async def send_ephemeral_response(
        self,
        interaction: discord.Interaction,
        *,
        content: str | None = None,
        embed: discord.Embed | None = None,
        view: discord.ui.View | None = None,
    ) -> None:
        await self.cog.send_ephemeral_response(
            interaction,
            content=content,
            embed=embed,
            view=view,
        )

    async def send_ephemeral_chunked_response(
        self,
        interaction: discord.Interaction,
        *,
        content: str,
    ) -> None:
        await self.cog.send_ephemeral_chunked_response(
            interaction,
            content=content,
        )

    async def handle_relationship_action(
        self,
        interaction: discord.Interaction,
        *,
        action: str,
        user: discord.User | discord.Member | None = None,
        relationship_type: str | None = None,
    ) -> None:
        await self.cog.handle_relationship_action(
            interaction,
            action=action,
            user=user,
            relationship_type=relationship_type,
        )

    async def create_relationship_request(
        self,
        *,
        interaction: discord.Interaction,
        user: discord.User | discord.Member,
        relationship_type: str,
        requester_is_subject: bool = True,
    ) -> None:
        await self.cog.create_relationship_request(
            interaction=interaction,
            user=user,
            relationship_type=relationship_type,
            requester_is_subject=requester_is_subject,
        )

    def cache_relationship_display_name(self, user: discord.abc.User) -> None:
        self.cog.cache_relationship_display_name(user)