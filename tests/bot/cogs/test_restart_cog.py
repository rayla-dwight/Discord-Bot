from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from bot.cogs.restart_cog import RestartCog
from bot.services.restart_service import RestartDecision


class DummyInteraction:
    def __init__(self, *, guild=None, user=None) -> None:
        self.guild = guild
        self.user = user
        self.response = SimpleNamespace(send_message=AsyncMock())
        self.followup = SimpleNamespace(send=AsyncMock())


def test_restart_rejects_dm() -> None:
    cog = RestartCog(bot=SimpleNamespace(), restart_service=SimpleNamespace(), status_service=SimpleNamespace())
    interaction = DummyInteraction(guild=None, user=SimpleNamespace(id=1, roles=[]))

    asyncio.run(cog.restart.callback(cog, interaction))
    interaction.response.send_message.assert_awaited_once()


def test_restart_rejects_unauthorized() -> None:
    restart_service = SimpleNamespace(
        validate_restart_request=lambda _req: RestartDecision(allowed=False, reason="denied"),
        execute_restart=AsyncMock(),
    )
    cog = RestartCog(bot=SimpleNamespace(), restart_service=restart_service, status_service=SimpleNamespace())
    user = SimpleNamespace(id=1, roles=[])
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(cog.restart.callback(cog, interaction))

    restart_service.execute_restart.assert_not_called()
    assert "denied" in interaction.response.send_message.await_args.args[0]


def test_restart_executes_when_authorized() -> None:
    restart_service = SimpleNamespace(
        validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"),
        execute_restart=AsyncMock(return_value=RestartDecision(allowed=True, reason="done", reason_code="RESTART_INITIATED")),
    )
    cog = RestartCog(bot=SimpleNamespace(), restart_service=restart_service, status_service=SimpleNamespace())
    user = SimpleNamespace(id=1, roles=[])
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(cog.restart.callback(cog, interaction))

    restart_service.execute_restart.assert_awaited_once()
    interaction.followup.send.assert_not_called()


def test_restart_sends_followup_when_execution_fails() -> None:
    restart_service = SimpleNamespace(
        validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"),
        execute_restart=AsyncMock(return_value=RestartDecision(allowed=False, reason="boom", reason_code="SHUTDOWN_FAILED")),
    )
    cog = RestartCog(bot=SimpleNamespace(), restart_service=restart_service, status_service=SimpleNamespace())
    user = SimpleNamespace(id=1, roles=[])
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(cog.restart.callback(cog, interaction))

    interaction.followup.send.assert_awaited_once()



def test_restart_acknowledgement_is_ephemeral_and_auto_clears() -> None:
    restart_service = SimpleNamespace(
        validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"),
        execute_restart=AsyncMock(return_value=RestartDecision(allowed=True, reason="done", reason_code="RESTART_INITIATED")),
    )
    bot = SimpleNamespace(shutdown_grace_seconds=20)
    cog = RestartCog(bot=bot, restart_service=restart_service, status_service=SimpleNamespace())
    user = SimpleNamespace(id=1, roles=[])
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(cog.restart.callback(cog, interaction))

    kwargs = interaction.response.send_message.await_args.kwargs
    assert kwargs["ephemeral"] is True
    assert kwargs["delete_after"] == 50


def test_announce_restart_and_shutdown_paths() -> None:
    status_service = SimpleNamespace(report_shutdown_start=AsyncMock())
    bot = SimpleNamespace(status_channel_id=5, get_channel=lambda _id: object(), shutdown_grace_seconds=9)
    cog = RestartCog(bot=bot, restart_service=SimpleNamespace(), status_service=status_service)

    asyncio.run(cog._announce_restart(22))
    status_service.report_shutdown_start.assert_awaited_once()

    called = {"value": None}

    async def fake_shutdown(_bot, *, timeout_seconds):
        called["value"] = timeout_seconds

    import bot.cogs.restart_cog as mod

    original = mod.graceful_shutdown
    mod.graceful_shutdown = fake_shutdown
    try:
        asyncio.run(cog._shutdown_bot())
    finally:
        mod.graceful_shutdown = original

    assert called["value"] == 9


def test_announce_restart_skips_missing_channel() -> None:
    status_service = SimpleNamespace(report_shutdown_start=AsyncMock())
    bot = SimpleNamespace(status_channel_id=None, get_channel=lambda _id: None, shutdown_grace_seconds=9)
    cog = RestartCog(bot=bot, restart_service=SimpleNamespace(), status_service=status_service)
    asyncio.run(cog._announce_restart(1))
    status_service.report_shutdown_start.assert_not_called()
