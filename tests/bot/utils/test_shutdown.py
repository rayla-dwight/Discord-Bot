from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

from bot.utils.shutdown import graceful_shutdown


def test_graceful_shutdown_closes_bot() -> None:
    bot = type("B", (), {"close": AsyncMock()})()
    asyncio.run(graceful_shutdown(bot, timeout_seconds=1))
    bot.close.assert_awaited_once()
