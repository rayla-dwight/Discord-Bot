from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from unittest.mock import Mock
from unittest.mock import patch

from bot.cogs.restart_cog import RestartCog
from bot.services.restart_service import RestartDecision


class DummyInteraction:
    def __init__(self, *, guild=None, user=None) -> None:
        self.guild = guild
        self.user = user
        self.application_id = 12345
        self.token = "interaction-token"
        self.response = SimpleNamespace(send_message=AsyncMock())
        self.followup = SimpleNamespace(send=AsyncMock())


def test_restart_rejects_dm() -> None:
    cog = RestartCog(
        bot=SimpleNamespace(),
        restart_service=SimpleNamespace(),
        status_service=SimpleNamespace(record_pending_restart_ack=lambda **_kwargs: None, clear_pending_restart_ack=lambda: None),
    )
    interaction = DummyInteraction(guild=None, user=SimpleNamespace(id=1, roles=[]))

    asyncio.run(cog.restart.callback(cog, interaction))
    interaction.response.send_message.assert_awaited_once()
    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert "only available in servers" in embed.description
    assert "Reason Code: GUILD_ONLY" in embed.footer.text


def test_restart_rejects_unauthorized() -> None:
    restart_service = SimpleNamespace(
        validate_restart_request=lambda _req: RestartDecision(allowed=False, reason="denied"),
        execute_restart=AsyncMock(),
    )
    cog = RestartCog(
        bot=SimpleNamespace(),
        restart_service=restart_service,
        status_service=SimpleNamespace(record_pending_restart_ack=lambda **_kwargs: None, clear_pending_restart_ack=lambda: None),
    )
    cog._shutdown_bot = AsyncMock()
    user = SimpleNamespace(id=1, roles=[])
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(cog.restart.callback(cog, interaction))

    restart_service.execute_restart.assert_not_called()
    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert "denied" in embed.description
    assert "Reason Code" in embed.footer.text
    assert "Audit ID" in embed.footer.text


def test_restart_executes_when_authorized() -> None:
    async def fake_execute_restart(*, request, announce_restart, shutdown):
        await shutdown()
        return RestartDecision(allowed=True, reason="done", reason_code="RESTART_INITIATED")

    restart_service = SimpleNamespace(
        validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"),
        execute_restart=AsyncMock(side_effect=fake_execute_restart),
    )
    status_service = SimpleNamespace(
        record_pending_restart_ack=Mock(),
        clear_pending_restart_ack=Mock(),
    )
    cog = RestartCog(bot=SimpleNamespace(), restart_service=restart_service, status_service=status_service)
    cog._shutdown_bot = AsyncMock()
    user = SimpleNamespace(id=1, roles=[])
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(cog.restart.callback(cog, interaction))

    restart_service.execute_restart.assert_awaited_once()
    interaction.followup.send.assert_not_called()
    status_service.record_pending_restart_ack.assert_called_once()
    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert embed.title == "Restart Authorized"
    assert "Audit ID" in embed.footer.text


def test_restart_sends_followup_when_execution_fails() -> None:
    restart_service = SimpleNamespace(
        validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"),
        execute_restart=AsyncMock(return_value=RestartDecision(allowed=False, reason="boom", reason_code="SHUTDOWN_FAILED")),
    )
    status_service = SimpleNamespace(
        record_pending_restart_ack=Mock(),
        clear_pending_restart_ack=Mock(),
    )
    cog = RestartCog(bot=SimpleNamespace(), restart_service=restart_service, status_service=status_service)
    user = SimpleNamespace(id=1, roles=[])
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(cog.restart.callback(cog, interaction))

    interaction.followup.send.assert_awaited_once()
    status_service.clear_pending_restart_ack.assert_called_once()
    embed = interaction.followup.send.await_args.kwargs["embed"]
    assert embed.title == "Restart Failed"
    assert "Reason Code: SHUTDOWN_FAILED" in embed.footer.text


def test_restart_passes_member_role_ids_to_restart_service() -> None:
    captured_request = {"value": None}

    def validate_restart_request(request):
        captured_request["value"] = request
        return RestartDecision(allowed=True, reason="ok")

    restart_service = SimpleNamespace(
        validate_restart_request=validate_restart_request,
        execute_restart=AsyncMock(return_value=RestartDecision(allowed=True, reason="done", reason_code="RESTART_INITIATED")),
    )
    bot = SimpleNamespace(shutdown_grace_seconds=15)
    cog = RestartCog(
        bot=bot,
        restart_service=restart_service,
        status_service=SimpleNamespace(record_pending_restart_ack=lambda **_kwargs: None, clear_pending_restart_ack=lambda: None),
    )
    user = SimpleNamespace(id=1, roles=[SimpleNamespace(id=10), SimpleNamespace(id=20)])
    interaction = DummyInteraction(guild=object(), user=user)

    with patch("bot.cogs.restart_cog.discord.Member", new=type(user)):
        asyncio.run(cog.restart.callback(cog, interaction))

    assert captured_request["value"] is not None
    assert captured_request["value"].role_ids == {10, 20}


def test_restart_uses_empty_role_ids_for_non_member_user() -> None:
    captured_request = {"value": None}

    def validate_restart_request(request):
        captured_request["value"] = request
        return RestartDecision(allowed=False, reason="denied")

    restart_service = SimpleNamespace(
        validate_restart_request=validate_restart_request,
        execute_restart=AsyncMock(),
    )
    cog = RestartCog(
        bot=SimpleNamespace(),
        restart_service=restart_service,
        status_service=SimpleNamespace(record_pending_restart_ack=lambda **_kwargs: None, clear_pending_restart_ack=lambda: None),
    )
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, roles=[SimpleNamespace(id=99)]))

    asyncio.run(cog.restart.callback(cog, interaction))

    assert captured_request["value"] is not None
    assert captured_request["value"].role_ids == set()


def test_restart_acknowledgement_is_ephemeral_and_persists_until_followup_state() -> None:
    restart_service = SimpleNamespace(
        validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"),
        execute_restart=AsyncMock(return_value=RestartDecision(allowed=True, reason="done", reason_code="RESTART_INITIATED")),
    )
    bot = SimpleNamespace(shutdown_grace_seconds=20)
    status_service = SimpleNamespace(
        record_pending_restart_ack=Mock(),
        clear_pending_restart_ack=Mock(),
    )
    cog = RestartCog(bot=bot, restart_service=restart_service, status_service=status_service)
    user = SimpleNamespace(id=1, roles=[])
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(cog.restart.callback(cog, interaction))

    kwargs = interaction.response.send_message.await_args.kwargs
    assert kwargs["ephemeral"] is True
    assert "delete_after" not in kwargs
    status_service.record_pending_restart_ack.assert_called_once()
    assert "Audit ID" in kwargs["embed"].footer.text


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
