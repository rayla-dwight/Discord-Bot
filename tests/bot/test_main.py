from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord
import pytest
from discord.ext import commands

from bot import main
from bot.services.restart_service import RestartService
from bot.services.status_service import StatusService
from bot.services.relationship_service import RelationshipService
from bot.utils.config import Settings


def _relationship_service_for_test(tmp_path: Path) -> RelationshipService:
    return RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))


def test_command_scope_guild_none() -> None:
    bot = object.__new__(main.AdoptionBot)
    bot.command_guild_id = None
    assert bot._command_scope_guild() is None


def test_command_scope_guild_object() -> None:
    bot = object.__new__(main.AdoptionBot)
    bot.command_guild_id = 123
    guild = bot._command_scope_guild()
    assert isinstance(guild, discord.Object)
    assert guild.id == 123


def test_create_bot_maps_settings(tmp_path: Path) -> None:
    settings = Settings("token", 1, 2, {3}, {4}, "INFO", 15, "relationships.sqlite3", 55, 66)
    restart_service = RestartService(allowed_users=set(), allowed_roles=set())
    status_service = StatusService()
    relationship_service = _relationship_service_for_test(tmp_path)

    bot = main.create_bot(
        settings=settings,
        restart_service=restart_service,
        status_service=status_service,
        relationship_service=relationship_service,
    )
    assert bot.status_channel_id == 1
    assert bot.command_guild_id == 2
    assert bot.relationship_requests_channel_id == 55
    assert bot.relationship_updates_channel_id == 66


def test_setup_hook_loads_extensions_and_syncs_once(tmp_path: Path) -> None:
    command_guild_id = 77
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=StatusService(),
        status_channel_id=None,
        command_guild_id=command_guild_id,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    bot.load_extension = AsyncMock()
    bot.tree.clear_commands = Mock()
    bot.tree.remove_command = Mock()
    bot.tree.sync = AsyncMock()

    asyncio.run(bot.setup_hook())
    asyncio.run(bot.setup_hook())

    assert bot.load_extension.await_count == 6
    assert bot.tree.sync.await_count == 1
    assert bot.tree.clear_commands.call_count == 2
    assert bot.tree.remove_command.call_count == 12
    for call in bot.tree.clear_commands.call_args_list:
        guild = call.kwargs["guild"]
        assert isinstance(guild, discord.Object)
        assert guild.id == command_guild_id

    first_sync_call = bot.tree.sync.call_args_list[0]
    assert isinstance(first_sync_call.kwargs["guild"], discord.Object)
    assert first_sync_call.kwargs["guild"].id == command_guild_id


def test_setup_hook_never_uses_global_command_sync(tmp_path: Path) -> None:
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=StatusService(),
        status_channel_id=None,
        command_guild_id=77,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    bot.load_extension = AsyncMock()
    bot.tree.clear_commands = Mock()
    bot.tree.remove_command = Mock()
    bot.tree.sync = AsyncMock()

    asyncio.run(bot.setup_hook())

    for call in bot.tree.clear_commands.call_args_list:
        assert "guild" in call.kwargs
        assert isinstance(call.kwargs["guild"], discord.Object)

    for call in bot.tree.sync.call_args_list:
        assert "guild" in call.kwargs
        assert isinstance(call.kwargs["guild"], discord.Object)


def test_setup_hook_runs_family_tree_runtime_check(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=StatusService(),
        status_channel_id=None,
        command_guild_id=77,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    bot.load_extension = AsyncMock()
    bot.tree.clear_commands = Mock()
    bot.tree.remove_command = Mock()
    bot.tree.sync = AsyncMock()
    checked = {"called": False}

    def fake_check() -> None:
        checked["called"] = True

    monkeypatch.setattr(main, "ensure_graphviz_runtime", fake_check)

    asyncio.run(bot.setup_hook())

    assert checked["called"] is True


def test_setup_hook_tolerates_family_tree_runtime_check_failure(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=StatusService(),
        status_channel_id=None,
        command_guild_id=77,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    bot.load_extension = AsyncMock()
    bot.tree.clear_commands = Mock()
    bot.tree.remove_command = Mock()
    bot.tree.sync = AsyncMock()
    monkeypatch.setattr(
        main,
        "ensure_graphviz_runtime",
        lambda: (_ for _ in ()).throw(main.FamilyTreeRenderUnavailable("missing dot")),
    )

    asyncio.run(bot.setup_hook())

    bot.tree.sync.assert_awaited_once()


def test_setup_hook_tolerates_unexpected_family_tree_runtime_check_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=StatusService(),
        status_channel_id=None,
        command_guild_id=77,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    bot.load_extension = AsyncMock()
    bot.tree.clear_commands = Mock()
    bot.tree.remove_command = Mock()
    bot.tree.sync = AsyncMock()
    monkeypatch.setattr(main, "ensure_graphviz_runtime", lambda: (_ for _ in ()).throw(RuntimeError("boom")))

    asyncio.run(bot.setup_hook())

    bot.tree.sync.assert_awaited_once()


def test_setup_hook_starts_restart_watchdog_when_pending_ack(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    status_service = SimpleNamespace(has_pending_restart_ack=lambda: True)
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=status_service,
        status_channel_id=None,
        command_guild_id=77,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    bot.load_extension = AsyncMock()
    bot.tree.clear_commands = Mock()
    bot.tree.remove_command = Mock()
    bot.tree.sync = AsyncMock()

    created = {"task": None}

    def fake_create_task(coro):
        created["task"] = "watchdog"
        coro.close()
        return "watchdog"

    monkeypatch.setattr(main.asyncio, "create_task", fake_create_task)

    asyncio.run(bot.setup_hook())

    assert bot._restart_status_watchdog == "watchdog"


def test_setup_hook_requires_command_guild_id(tmp_path: Path) -> None:
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=StatusService(),
        status_channel_id=None,
        command_guild_id=None,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    bot.load_extension = AsyncMock()
    bot.tree.clear_commands = Mock()
    bot.tree.remove_command = Mock()
    bot.tree.sync = AsyncMock()

    with pytest.raises(main.ConfigError):
        asyncio.run(bot.setup_hook())


def test_on_ready_reports_online_when_channel_present(tmp_path: Path) -> None:
    status_service = SimpleNamespace(report_online=AsyncMock())
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=status_service,
        status_channel_id=99,
        command_guild_id=None,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    channel = object()
    bot.get_channel = lambda _id: channel

    asyncio.run(bot.on_ready())

    status_service.report_online.assert_awaited_once_with(channel)


def test_on_ready_fetches_status_channel_when_cache_misses(tmp_path: Path) -> None:
    status_service = SimpleNamespace(report_online=AsyncMock())
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=status_service,
        status_channel_id=99,
        command_guild_id=None,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    channel = object()
    bot.get_channel = lambda _id: None
    bot.fetch_channel = AsyncMock(return_value=channel)
    bot.change_presence = AsyncMock()

    asyncio.run(bot.on_ready())

    bot.change_presence.assert_awaited_once_with(status=discord.Status.online)
    bot.fetch_channel.assert_awaited_once_with(99)
    status_service.report_online.assert_awaited_once_with(channel)


def test_on_ready_reports_pending_restart_success_before_online(tmp_path: Path) -> None:
    status_service = SimpleNamespace(
        has_pending_restart_ack=lambda: True,
        report_pending_restart_success=AsyncMock(),
        report_online=AsyncMock(),
    )
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=status_service,
        status_channel_id=99,
        command_guild_id=None,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    bot._restart_status_watchdog = SimpleNamespace(cancel=Mock())
    channel = object()
    bot.get_channel = lambda _id: channel

    asyncio.run(bot.on_ready())

    status_service.report_pending_restart_success.assert_awaited_once_with(bot)
    status_service.report_online.assert_awaited_once_with(channel)


def test_on_ready_continues_when_pending_restart_success_report_fails(tmp_path: Path) -> None:
    status_service = SimpleNamespace(
        has_pending_restart_ack=lambda: True,
        report_pending_restart_success=AsyncMock(side_effect=RuntimeError("ack failed")),
        report_online=AsyncMock(),
    )
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=status_service,
        status_channel_id=99,
        command_guild_id=None,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    channel = object()
    bot.get_channel = lambda _id: channel

    asyncio.run(bot.on_ready())

    status_service.report_pending_restart_success.assert_awaited_once_with(bot)
    status_service.report_online.assert_awaited_once_with(channel)


def test_on_ready_skips_when_no_status_channel(tmp_path: Path) -> None:
    status_service = SimpleNamespace(report_online=AsyncMock())
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=status_service,
        status_channel_id=None,
        command_guild_id=None,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )

    asyncio.run(bot.on_ready())

    status_service.report_online.assert_not_called()


def test_on_ready_tolerates_report_online_failure(tmp_path: Path) -> None:
    status_service = SimpleNamespace(report_online=AsyncMock(side_effect=RuntimeError("status failed")))
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=status_service,
        status_channel_id=99,
        command_guild_id=None,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    channel = object()
    bot.get_channel = lambda _id: channel
    bot.change_presence = AsyncMock()

    asyncio.run(bot.on_ready())

    bot.change_presence.assert_awaited_once_with(status=discord.Status.online)
    status_service.report_online.assert_awaited_once_with(channel)


def test_on_ready_continues_when_change_presence_fails(tmp_path: Path) -> None:
    status_service = SimpleNamespace(report_online=AsyncMock())
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=status_service,
        status_channel_id=99,
        command_guild_id=None,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    channel = object()
    bot.get_channel = lambda _id: channel
    bot.change_presence = AsyncMock(side_effect=RuntimeError("presence failed"))

    asyncio.run(bot.on_ready())

    bot.change_presence.assert_awaited_once_with(status=discord.Status.online)
    status_service.report_online.assert_awaited_once_with(channel)


def test_restart_watchdog_reports_failure_after_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    status_service = SimpleNamespace(
        has_pending_restart_ack=lambda: True,
        report_pending_restart_failure=AsyncMock(),
    )
    bot = object.__new__(main.AdoptionBot)
    bot.status_service = status_service

    async def no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(main.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(main, "RESTART_BOOT_TIMEOUT_SECONDS", 0)

    asyncio.run(main.AdoptionBot._watch_pending_restart_status(bot))

    status_service.report_pending_restart_failure.assert_awaited_once_with(
        bot,
        reason="The bot did not report ready within 0 seconds after restart.",
    )


def test_restart_watchdog_tolerates_failure_reporting_error(monkeypatch: pytest.MonkeyPatch) -> None:
    status_service = SimpleNamespace(
        has_pending_restart_ack=lambda: True,
        report_pending_restart_failure=AsyncMock(side_effect=RuntimeError("watchdog report failed")),
    )
    bot = object.__new__(main.AdoptionBot)
    bot.status_service = status_service

    async def no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(main.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(main, "RESTART_BOOT_TIMEOUT_SECONDS", 0)

    asyncio.run(main.AdoptionBot._watch_pending_restart_status(bot))

    status_service.report_pending_restart_failure.assert_awaited_once()


def test_restart_ready_smoke_then_relationship_view_succeeds(tmp_path: Path) -> None:
    status_service = SimpleNamespace(
        has_pending_restart_ack=lambda: True,
        report_pending_restart_success=AsyncMock(),
        report_online=AsyncMock(),
    )
    relationship_service = _relationship_service_for_test(tmp_path)
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=status_service,
        status_channel_id=99,
        command_guild_id=77,
        shutdown_grace_seconds=15,
        relationship_service=relationship_service,
        relationship_requests_channel_id=None,
    )
    bot._restart_status_watchdog = SimpleNamespace(cancel=Mock())
    bot.get_channel = lambda _id: object()
    bot.change_presence = AsyncMock()

    asyncio.run(bot.on_ready())

    from bot.cogs.relationship_cog import RelationshipCog

    cog = RelationshipCog(bot=bot, relationship_service=relationship_service, restart_service=SimpleNamespace())
    interaction = SimpleNamespace(
        guild=object(),
        user=SimpleNamespace(id=123, display_name="RestartUser"),
        channel=SimpleNamespace(id=456),
        response=SimpleNamespace(send_message=AsyncMock(), is_done=lambda: False),
        followup=SimpleNamespace(send=AsyncMock()),
        delete_original_response=AsyncMock(),
    )

    asyncio.run(cog.relationship.callback(cog, interaction, action="view"))

    status_service.report_pending_restart_success.assert_awaited_once_with(bot)
    status_service.report_online.assert_awaited_once()
    interaction.response.send_message.assert_awaited_once()
    assert "No relationships found" in interaction.response.send_message.await_args.args[0]


def test_on_app_command_error_uses_interaction_response_when_not_done(tmp_path: Path) -> None:
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=StatusService(),
        status_channel_id=None,
        command_guild_id=None,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    response = SimpleNamespace(is_done=lambda: False, send_message=AsyncMock())
    interaction = SimpleNamespace(
        id=777,
        command=SimpleNamespace(qualified_name="ping"),
        user=SimpleNamespace(id=1),
        guild=SimpleNamespace(id=2),
        response=response,
        followup=SimpleNamespace(send=AsyncMock()),
    )

    asyncio.run(bot.on_app_command_error(interaction, RuntimeError("boom")))

    response.send_message.assert_awaited_once()
    interaction.followup.send.assert_not_called()


def test_on_app_command_error_uses_followup_when_response_done(tmp_path: Path) -> None:
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=StatusService(),
        status_channel_id=None,
        command_guild_id=None,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    response = SimpleNamespace(is_done=lambda: True, send_message=AsyncMock())
    interaction = SimpleNamespace(
        id=888,
        command=SimpleNamespace(qualified_name="restart"),
        user=SimpleNamespace(id=1),
        guild=SimpleNamespace(id=2),
        response=response,
        followup=SimpleNamespace(send=AsyncMock()),
    )

    asyncio.run(bot.on_app_command_error(interaction, RuntimeError("boom")))

    interaction.followup.send.assert_awaited_once()
    response.send_message.assert_not_called()


def test_on_app_command_error_records_first_post_restart_failure_once(tmp_path: Path) -> None:
    status_service = SimpleNamespace(
        record_runtime_error=Mock(),
        has_pending_restart_ack=lambda: True,
    )
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=status_service,
        status_channel_id=None,
        command_guild_id=None,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    response = SimpleNamespace(is_done=lambda: False, send_message=AsyncMock())
    interaction = SimpleNamespace(
        id=999,
        command=SimpleNamespace(qualified_name="relationship"),
        user=SimpleNamespace(id=1),
        guild=SimpleNamespace(id=2),
        response=response,
        followup=SimpleNamespace(send=AsyncMock()),
    )

    asyncio.run(bot.on_app_command_error(interaction, RuntimeError("boom")))
    asyncio.run(bot.on_app_command_error(interaction, RuntimeError("boom again")))

    assert status_service.record_runtime_error.call_count == 3
    first_post_restart = [call.args[0] for call in status_service.record_runtime_error.call_args_list if "First interaction after restart failed" in call.args[0]]
    assert len(first_post_restart) == 1


def test_on_app_command_error_tolerates_ephemeral_send_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=StatusService(),
        status_channel_id=None,
        command_guild_id=None,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    response = SimpleNamespace(is_done=lambda: False, send_message=AsyncMock())
    interaction = SimpleNamespace(
        id=1001,
        command=SimpleNamespace(qualified_name="relationship"),
        user=SimpleNamespace(id=1),
        guild=SimpleNamespace(id=2),
        response=response,
        followup=SimpleNamespace(send=AsyncMock()),
    )
    send_mock = AsyncMock(side_effect=RuntimeError("ephemeral send failed"))
    monkeypatch.setattr(main, "send_managed_ephemeral", send_mock)

    asyncio.run(bot.on_app_command_error(interaction, RuntimeError("boom")))

    send_mock.assert_awaited_once()


def test_close_reports_shutdown_complete_when_status_channel_present(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    status_service = SimpleNamespace(report_shutdown_complete=AsyncMock())
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=status_service,
        status_channel_id=99,
        command_guild_id=None,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    channel = object()
    bot.get_channel = lambda _id: channel
    close_mock = AsyncMock()
    monkeypatch.setattr(commands.Bot, "close", close_mock)

    asyncio.run(bot.close())

    status_service.report_shutdown_complete.assert_awaited_once_with(channel)
    close_mock.assert_awaited_once()


def test_close_continues_when_ephemeral_shutdown_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    status_service = SimpleNamespace(report_shutdown_complete=AsyncMock())
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=status_service,
        status_channel_id=99,
        command_guild_id=None,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    bot.ephemeral_message_manager.shutdown = AsyncMock(side_effect=RuntimeError("ephemeral cleanup failed"))
    channel = object()
    bot.get_channel = lambda _id: channel
    close_mock = AsyncMock()
    monkeypatch.setattr(commands.Bot, "close", close_mock)

    asyncio.run(bot.close())

    status_service.report_shutdown_complete.assert_awaited_once_with(channel)
    close_mock.assert_awaited_once()
def test_close_skips_command_deregistration_even_when_restart_requested(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    restart_service = SimpleNamespace(restart_requested=True)
    status_service = SimpleNamespace(report_shutdown_complete=AsyncMock())
    bot = main.AdoptionBot(
        restart_service=restart_service,
        status_service=status_service,
        status_channel_id=None,
        command_guild_id=42,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    close_mock = AsyncMock()
    monkeypatch.setattr(commands.Bot, "close", close_mock)

    asyncio.run(bot.close())

    close_mock.assert_awaited_once()


def test_close_skips_deregister_without_restart_request(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    restart_service = SimpleNamespace(restart_requested=False)
    status_service = SimpleNamespace(report_shutdown_complete=AsyncMock())
    bot = main.AdoptionBot(
        restart_service=restart_service,
        status_service=status_service,
        status_channel_id=None,
        command_guild_id=42,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    close_mock = AsyncMock()
    monkeypatch.setattr(commands.Bot, "close", close_mock)

    asyncio.run(bot.close())

    close_mock.assert_awaited_once()
def test_on_ready_skips_when_status_channel_missing(tmp_path: Path) -> None:
    status_service = SimpleNamespace(report_online=AsyncMock())
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=status_service,
        status_channel_id=999,
        command_guild_id=None,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    bot.get_channel = lambda _id: None
    bot.fetch_channel = AsyncMock(
        side_effect=discord.NotFound(
            response=SimpleNamespace(status=404, reason="Not Found"),
            message="missing",
        )
    )

    asyncio.run(bot.on_ready())

    status_service.report_online.assert_not_called()


def test_on_ready_tolerates_status_channel_fetch_failure_after_restart_ack(tmp_path: Path) -> None:
    status_service = SimpleNamespace(
        has_pending_restart_ack=lambda: True,
        report_pending_restart_success=AsyncMock(),
        report_online=AsyncMock(),
    )
    bot = main.AdoptionBot(
        restart_service=RestartService(allowed_users=set(), allowed_roles=set()),
        status_service=status_service,
        status_channel_id=999,
        command_guild_id=None,
        shutdown_grace_seconds=15,
        relationship_service=_relationship_service_for_test(tmp_path),
        relationship_requests_channel_id=None,
    )
    bot.get_channel = lambda _id: None
    bot.fetch_channel = AsyncMock(
        side_effect=discord.HTTPException(
            response=SimpleNamespace(status=503, reason="Unavailable"),
            message="fetch failed",
        )
    )

    asyncio.run(bot.on_ready())

    status_service.report_pending_restart_success.assert_awaited_once_with(bot)
    status_service.report_online.assert_not_called()


def test_run_skips_discord_connection_in_codex_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODEX", "TRUE")
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "token")
    monkeypatch.setenv("COMMAND_GUILD_ID", "123")
    monkeypatch.setattr(main, "configure_logging", lambda *_args, **_kwargs: None)
    run_called = {"called": False}

    def fake_create_bot(**_kwargs):
        return SimpleNamespace(run=lambda _token: run_called.__setitem__("called", True))

    monkeypatch.setattr(main, "create_bot", fake_create_bot)
    main.run()

    assert run_called["called"] is False


def test_run_calls_bot_run_when_not_test_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CODEX", raising=False)
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "token")
    monkeypatch.setenv("COMMAND_GUILD_ID", "123")
    monkeypatch.setattr(main, "configure_logging", lambda *_args, **_kwargs: None)
    run_called = {"token": None}

    class FakeRestartService:
        restart_requested = False

        def __init__(self, **_kwargs):
            pass

    monkeypatch.setattr(main, "RestartService", FakeRestartService)

    def fake_create_bot(**_kwargs):
        return SimpleNamespace(run=lambda token: run_called.__setitem__("token", token))

    monkeypatch.setattr(main, "create_bot", fake_create_bot)
    main.run()
    assert run_called["token"] == "token"


def test_run_exits_with_restart_code_when_requested(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CODEX", raising=False)
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "token")
    monkeypatch.setenv("COMMAND_GUILD_ID", "123")
    monkeypatch.setattr(main, "configure_logging", lambda *_args, **_kwargs: None)

    class FakeRestartService:
        restart_requested = True

        def __init__(self, **_kwargs):
            pass

    monkeypatch.setattr(main, "RestartService", FakeRestartService)
    monkeypatch.setattr(main, "create_bot", lambda **_kwargs: SimpleNamespace(run=lambda _token: None))
    exit_code = {"value": None}

    def fake_os_exit(code: int) -> None:
        exit_code["value"] = code
        raise SystemExit(code)

    monkeypatch.setattr(main.os, "_exit", fake_os_exit)

    with pytest.raises(SystemExit) as exc:
        main.run()
    assert exc.value.code == main.RESTART_REQUESTED_EXIT_CODE
    assert exit_code["value"] == main.RESTART_REQUESTED_EXIT_CODE
