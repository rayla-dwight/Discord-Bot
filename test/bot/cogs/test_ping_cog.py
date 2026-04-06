from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from bot.cogs.ping_cog import PingCog


def test_ping_command_sends_latency_message() -> None:
    bot = SimpleNamespace(latency=0.123)
    cog = PingCog(bot)
    interaction = SimpleNamespace(response=SimpleNamespace(send_message=AsyncMock()))

    asyncio.run(cog.ping.callback(cog, interaction))

    interaction.response.send_message.assert_awaited_once()
    kwargs = interaction.response.send_message.await_args.kwargs
    embed = kwargs["embed"]
    assert "123ms" in embed.description
