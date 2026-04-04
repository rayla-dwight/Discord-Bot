import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

from bot.cogs import admin_cog, ping_cog, relationship_cog
from bot.services.restart_service import RestartService
from bot.services.relationship_service import RelationshipService


@pytest.fixture
def relationship_service(tmp_path):
    return RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))


def test_cog_setup_registers_to_specific_guild_when_command_guild_id_is_set(relationship_service) -> None:
    bot = SimpleNamespace(
        command_guild_id=123456789,
        add_cog=AsyncMock(),
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        relationship_service=relationship_service,
    )

    asyncio.run(ping_cog.setup(bot))
    asyncio.run(relationship_cog.setup(bot))
    asyncio.run(admin_cog.setup(bot))

    assert bot.add_cog.await_count == 3
    for call in bot.add_cog.await_args_list:
        guild = call.kwargs.get("guild")
        assert isinstance(guild, discord.Object)
        assert guild.id == 123456789


def test_cog_setup_requires_command_guild_id(relationship_service) -> None:
    bot = SimpleNamespace(
        command_guild_id=None,
        add_cog=AsyncMock(),
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        relationship_service=relationship_service,
    )

    with pytest.raises(ValueError):
        asyncio.run(ping_cog.setup(bot))
    with pytest.raises(ValueError):
        asyncio.run(relationship_cog.setup(bot))
    with pytest.raises(ValueError):
        asyncio.run(admin_cog.setup(bot))
