from __future__ import annotations

from discord.abc import Messageable


class StatusService:
    async def report_online(self, channel: Messageable) -> None:
        await channel.send("✅ Bot is now online.")

    async def report_shutdown_start(self, channel: Messageable, initiated_by: int | None = None) -> None:
        suffix = f" by <@{initiated_by}>" if initiated_by else ""
        await channel.send(f"⚠️ Restart initiated{suffix}. Shutting down gracefully...")

    async def report_shutdown_complete(self, channel: Messageable) -> None:
        await channel.send("🛑 Bot is now offline.")
