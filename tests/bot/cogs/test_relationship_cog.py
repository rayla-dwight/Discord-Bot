from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from bot.cogs.relationship_cog import RelationshipCog
from bot.services.restart_service import RestartDecision


class DummyInteraction:
    def __init__(self, *, guild=None, user=None, channel=None) -> None:
        self.guild = guild
        self.user = user
        self.channel = channel
        self.response = SimpleNamespace(send_message=AsyncMock())


def test_relationship_create_rejects_dm() -> None:
    service = SimpleNamespace(create_request=lambda **_kwargs: SimpleNamespace(reason="ok", reason_code="OK", request_id="x"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=None, user=SimpleNamespace(id=1), channel=SimpleNamespace(id=10))

    choice = SimpleNamespace(value="owns_pet")
    asyncio.run(cog.relationship_create.callback(cog, interaction, SimpleNamespace(id=2), choice))
    assert "only available in servers" in interaction.response.send_message.await_args.args[0]


def test_relationship_view_handles_empty_result() -> None:
    service = SimpleNamespace(list_relationships=lambda **_kwargs: [])
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))

    asyncio.run(cog.relationship_view.callback(cog, interaction, None, None, None, "all"))
    assert "No relationships found" in interaction.response.send_message.await_args.args[0]


def test_admin_debug_relationship_denied_when_not_admin() -> None:
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=False, reason="no"))
    service = SimpleNamespace(debug_relationships=lambda **_kwargs: [])
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    user = SimpleNamespace(id=1, roles=[], guild_permissions=SimpleNamespace(administrator=False))
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(cog.admin_debug_relationship.callback(cog, interaction, None, None))
    assert "not authorized" in interaction.response.send_message.await_args.args[0]
