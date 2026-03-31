from __future__ import annotations

import asyncio

from discord.ext import commands


async def graceful_shutdown(bot: commands.Bot, *, timeout_seconds: int = 15) -> None:
    await asyncio.wait_for(bot.close(), timeout=timeout_seconds)
