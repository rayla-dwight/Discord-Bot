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
    assert "123ms" in interaction.response.send_message.await_args.args[0]
