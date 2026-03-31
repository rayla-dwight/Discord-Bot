import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord

from bot.cogs import admin_setup_cog, ping_cog, restart_cog
from bot.services.restart_service import RestartService
from bot.services.status_service import StatusService


def test_cog_setup_registers_to_specific_guild_when_command_guild_id_is_set() -> None:
    bot = SimpleNamespace(
        command_guild_id=123456789,
        add_cog=AsyncMock(),
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=StatusService(),
    )

    asyncio.run(ping_cog.setup(bot))
    asyncio.run(restart_cog.setup(bot))
    asyncio.run(admin_setup_cog.setup(bot))

    assert bot.add_cog.await_count == 3
    for call in bot.add_cog.await_args_list:
        guild = call.kwargs.get("guild")
        assert isinstance(guild, discord.Object)
        assert guild.id == 123456789


def test_cog_setup_registers_globally_when_command_guild_id_not_set() -> None:
    bot = SimpleNamespace(
        command_guild_id=None,
        add_cog=AsyncMock(),
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=StatusService(),
    )

    asyncio.run(ping_cog.setup(bot))
    asyncio.run(restart_cog.setup(bot))
    asyncio.run(admin_setup_cog.setup(bot))

    assert bot.add_cog.await_count == 3
    for call in bot.add_cog.await_args_list:
        assert "guild" not in call.kwargs
