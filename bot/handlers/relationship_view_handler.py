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

    #***** Temp Passthroughs *****#
    def get_relationship_display_name(self, relationship_type: str) -> str:
        return self.cog.relationship_service.get_relationship_display_name(relationship_type)

    def get_user(self, user_id: int) -> discord.User | None:
        return self.cog.bot.get_user(user_id)

    def get_user_display_name(self, user_id: int) -> str:
        return self.cog.relationship_service.get_user_display_name(user_id)

    def slice_relationship_page(
            self,
            *,
            rows: list[object],
            page_index: int,
            page_size: int,
    ) -> list[object]:
        return self.cog.presenter.slice_relationship_page(
            rows=rows,
            page_index=page_index,
            page_size=page_size,
        )

    def to_relationship_record_views(self, rows):
        return self.cog.relationship_queries.to_relationship_record_views(rows)

    def build_relationship_view_entry_lines(self, records):
        return self.cog.presenter.build_relationship_view_entry_lines(records)

    def get_relationship_definition(self, relationship_type: str):
        return self.cog.relationship_service.relationship_types.get(relationship_type)