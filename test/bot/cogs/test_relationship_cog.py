from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord

import bot.cogs.relationship_cog as relationship_cog_module
from bot.cogs.relationship_cog import (
    RelationshipCog,
)
from bot.services.restart_service import RestartDecision


class DummyInteraction:
    def __init__(self, *, guild=None, user=None, channel=None) -> None:
        self.guild = guild
        self.user = user
        self.channel = channel
        self.response = SimpleNamespace(
            send_message=AsyncMock(),
            send_modal=AsyncMock(),
            defer=AsyncMock(),
            is_done=Mock(return_value=False),
        )
        self.followup = SimpleNamespace(send=AsyncMock())
        self.delete_original_response = AsyncMock()


def test_relationship_create_rejects_dm() -> None:
    service = SimpleNamespace(
        create_request=lambda **_kwargs: SimpleNamespace(reason="ok", reason_code="OK", request_id="x"),
        list_relationship_types=lambda **_kwargs: [("owns_pet", SimpleNamespace(display_name="Pet/Owner"))],
    )
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=None, user=SimpleNamespace(id=1), channel=SimpleNamespace(id=10))

    asyncio.run(cog.relationship.callback(cog, interaction))
    kwargs = interaction.response.send_message.await_args.kwargs
    embed = kwargs["embed"]
    assert "only available in servers" in embed.description


def test_relationship_create_posts_request_message_when_channel_configured() -> None:
    send = AsyncMock()
    request_channel = SimpleNamespace(send=send)
    guild = SimpleNamespace(id=777, get_channel=lambda _id: request_channel)
    service = SimpleNamespace(
        create_request=lambda **_kwargs: SimpleNamespace(
            allowed=True,
            reason="Relationship request created.",
            reason_code="REQUEST_CREATED",
            request_id="req-1",
        ),
        get_relationship_display_name=lambda _type: "Pet/Owner",
        list_relationship_types=lambda **_kwargs: [("owns_pet", SimpleNamespace(display_name="Pet/Owner"))],
    )
    bot = SimpleNamespace(relationship_requests_channel_id=123)
    cog = RelationshipCog(bot=bot, relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=guild, user=SimpleNamespace(id=1, mention="<@1>"), channel=SimpleNamespace(id=10))

    asyncio.run(cog._create_relationship_request(interaction=interaction, user=SimpleNamespace(id=2, mention="<@2>"), relationship_type="owns_pet"))

    assert send.await_count == 1
    assert "pending relationship request" in send.await_args.kwargs["content"]


def test_relationship_create_tolerates_missing_request_channel_and_still_replies() -> None:
    guild = SimpleNamespace(id=777, get_channel=lambda _id: None)
    service = SimpleNamespace(
        create_request=lambda **_kwargs: SimpleNamespace(
            allowed=True,
            reason="Relationship request created.",
            reason_code="REQUEST_CREATED",
            request_id="req-1",
        ),
        get_relationship_display_name=lambda _type: "Pet/Owner",
        list_relationship_types=lambda **_kwargs: [("owns_pet", SimpleNamespace(display_name="Pet/Owner"))],
    )
    bot = SimpleNamespace(relationship_requests_channel_id=123)
    cog = RelationshipCog(bot=bot, relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=guild, user=SimpleNamespace(id=1, mention="<@1>"), channel=SimpleNamespace(id=10))

    asyncio.run(
        cog._create_relationship_request(
            interaction=interaction,
            user=SimpleNamespace(id=2, mention="<@2>"),
            relationship_type="owns_pet",
        )
    )

    interaction.response.send_message.assert_awaited_once()
    assert "REQUEST_CREATED" in interaction.response.send_message.await_args.args[0]


def test_relationship_create_tolerates_request_channel_send_failure_and_still_replies() -> None:
    request_channel = SimpleNamespace(
        send=AsyncMock(
            side_effect=discord.HTTPException(
                response=SimpleNamespace(status=503, reason="Unavailable"),
                message="send failed",
            )
        )
    )
    guild = SimpleNamespace(id=777, get_channel=lambda _id: request_channel)
    service = SimpleNamespace(
        create_request=lambda **_kwargs: SimpleNamespace(
            allowed=True,
            reason="Relationship request created.",
            reason_code="REQUEST_CREATED",
            request_id="req-1",
        ),
        get_relationship_display_name=lambda _type: "Pet/Owner",
        list_relationship_types=lambda **_kwargs: [("owns_pet", SimpleNamespace(display_name="Pet/Owner"))],
    )
    bot = SimpleNamespace(relationship_requests_channel_id=123)
    cog = RelationshipCog(bot=bot, relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=guild, user=SimpleNamespace(id=1, mention="<@1>"), channel=SimpleNamespace(id=10))

    asyncio.run(
        cog._create_relationship_request(
            interaction=interaction,
            user=SimpleNamespace(id=2, mention="<@2>"),
            relationship_type="owns_pet",
        )
    )

    request_channel.send.assert_awaited_once()
    interaction.response.send_message.assert_awaited_once()
    assert "REQUEST_CREATED" in interaction.response.send_message.await_args.args[0]


def test_relationship_opens_modal_in_guild() -> None:
    service = SimpleNamespace(update_user_display_name=lambda **_kwargs: None)
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="TestUser"))

    asyncio.run(cog.relationship.callback(cog, interaction))
    kwargs = interaction.response.send_message.await_args.kwargs
    assert kwargs["ephemeral"] is True
    assert "Relationship actions" in interaction.response.send_message.await_args.args[0]


def test_relationship_view_handles_empty_result() -> None:
    service = SimpleNamespace(
        list_relationships=lambda **_kwargs: [],
        update_user_display_name=lambda **_kwargs: None,
    )
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="Invoker"))

    asyncio.run(cog.relationship.callback(cog, interaction, action="view"))
    assert "No relationships found" in interaction.response.send_message.await_args.args[0]


def test_relationship_view_includes_readable_details() -> None:
    rows = [
        SimpleNamespace(
            id=42,
            subject_id=100,
            relationship_type="owns_pet",
            object_id=200,
            status="accepted",
            created_at="2026-01-01T00:00:00+00:00",
            metadata={"request_id": "REL-000042", "source": "slash"},
        )
    ]
    service = SimpleNamespace(
        list_relationships=lambda **_kwargs: rows,
        get_user_display_name=lambda user_id: f"<@{user_id}>",
        update_user_display_name=lambda **_kwargs: None,
    )
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=100, display_name="Viewer"))

    asyncio.run(cog.relationship.callback(cog, interaction, action="view"))
    kwargs = interaction.response.send_message.await_args.kwargs
    embed = kwargs["embed"]
    assert "👨‍👩‍👧‍👦 Viewer's relationships · Active relationships" == embed.title
    assert "Showing active relationships 1–1 of 1." in embed.description
    assert "<@200>" in embed.description
    assert "owns_pet" in embed.description
    assert "Relationship ID: `REL-000042`" in embed.description
    assert "Since: <t:1767225600:f>" in embed.description
    assert "```" not in embed.description
    assert kwargs["view"] is not None
    assert any(getattr(item, "placeholder", "") == "Choose which relationships to view..." for item in kwargs["view"].children)


def test_relationship_view_hides_types_marked_not_visible() -> None:
    rows = [
        SimpleNamespace(
            id=42,
            subject_id=100,
            relationship_type="hidden_type",
            object_id=200,
            status="accepted",
            created_at="2026-01-01T00:00:00+00:00",
            metadata={"request_id": "REL-000042"},
        )
    ]
    service = SimpleNamespace(
        list_relationship_records=lambda **_kwargs: rows,
        relationship_types={
            "hidden_type": SimpleNamespace(
                config=SimpleNamespace(
                    to_storage_dict=lambda: {
                        "active": True,
                        "temporary": False,
                        "visible_in_view": False,
                    }
                )
            )
        },
        list_relationships=lambda **_kwargs: rows,
        get_user_display_name=lambda user_id: f"<@{user_id}>",
        update_user_display_name=lambda **_kwargs: None,
    )
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=100, display_name="Viewer"))

    asyncio.run(cog.relationship.callback(cog, interaction, action="view"))

    assert "No relationships found" in interaction.response.send_message.await_args.args[0]


def test_relationship_timestamp_formatter_uses_discord_tags() -> None:
    cog = RelationshipCog(
        bot=SimpleNamespace(),
        relationship_service=SimpleNamespace(),
        restart_service=SimpleNamespace(),
    )

    assert cog._format_timestamp("2026-04-02T12:34:56Z") == "<t:1775133296:f>"


def test_admin_relationship_type_list_uses_admin_embed_response() -> None:
    service = SimpleNamespace(
        list_relationship_types=lambda: [
            (
                "owns_pet",
                SimpleNamespace(
                    reverse_type="owned_by",
                    display_name="Pet/Owner",
                    creatable=True,
                    exclusive=False,
                    allow_self=False,
                    config=SimpleNamespace(to_storage_dict=lambda: {"active": True, "temporary": False, "visible_in_view": True}),
                ),
            )
        ],
        update_user_display_name=lambda **_kwargs: None,
    )
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    user = SimpleNamespace(id=1, roles=[], guild_permissions=SimpleNamespace(administrator=True), display_name="TestUser")
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(cog._admin_relationship_type_list(interaction))
    kwargs = interaction.response.send_message.await_args.kwargs
    embed = kwargs["embed"]
    assert embed.title == "Relationship Types"
    assert embed.description == "Configured relationship types available to the bot."
    assert kwargs["ephemeral"] is True
    assert len(embed.fields) == 1
    field = embed.fields[0]
    assert field.name == "Pet/Owner (`owns_pet`)"
    assert "Reverse: `owned_by`" in field.value
    assert "Config: active=True, temporary=False, visible_in_view=True" in field.value


def test_send_admin_embed_response_omits_view_when_not_provided() -> None:
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=SimpleNamespace(), restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))

    asyncio.run(
        cog._send_admin_embed_response(
            interaction,
            title="Created",
            description="Relationship created.",
            action="moderator.relationship.create",
            reason_code="REQUEST_CREATED",
            style="success",
        )
    )

    kwargs = interaction.response.send_message.await_args.kwargs
    assert kwargs["ephemeral"] is True
    assert "view" not in kwargs
    assert kwargs["embed"].title == "Created"


def test_relationship_dashboard_posts_public_view() -> None:
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=SimpleNamespace(), restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))

    asyncio.run(cog.relationship_dashboard.callback(cog, interaction))
    kwargs = interaction.response.send_message.await_args.kwargs
    assert kwargs["view"] is not None
    assert kwargs["embed"].title == "❤️ Relationship Dashboard"


def test_cog_load_starts_expired_relationship_cleanup_task(monkeypatch) -> None:
    created = {"task": None}
    cog = RelationshipCog(bot=SimpleNamespace(add_view=Mock()), relationship_service=SimpleNamespace(), restart_service=SimpleNamespace())

    def fake_create_task(coro):
        created["task"] = "cleanup-task"
        coro.close()
        return "cleanup-task"

    monkeypatch.setattr(relationship_cog_module.asyncio, "create_task", fake_create_task)

    asyncio.run(cog.cog_load())

    assert created["task"] == "cleanup-task"
    assert cog._expired_relationship_cleanup_task == "cleanup-task"


def test_cog_unload_cancels_cleanup_task() -> None:
    cleanup_task = SimpleNamespace(cancel=Mock())
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=SimpleNamespace(), restart_service=SimpleNamespace())
    cog._expired_relationship_cleanup_task = cleanup_task

    asyncio.run(cog.cog_unload())

    cleanup_task.cancel.assert_called_once()
    assert cog._expired_relationship_cleanup_task is None


def test_periodic_expired_relationship_cleanup_runs_service(monkeypatch) -> None:
    service = SimpleNamespace(cleanup_expired_relationships=Mock(return_value=2))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())

    async def stop_after_first_sleep(_seconds: float) -> None:
        raise asyncio.CancelledError

    monkeypatch.setattr(relationship_cog_module.asyncio, "sleep", stop_after_first_sleep)

    try:
        asyncio.run(cog._run_periodic_expired_relationship_cleanup())
    except asyncio.CancelledError:
        pass

    service.cleanup_expired_relationships.assert_called_once()


def test_relationship_dashboard_posts_in_configured_channel(monkeypatch) -> None:
    monkeypatch.setattr("bot.cogs.relationship_cog.load_runtime_overrides", lambda: {})
    monkeypatch.setattr("bot.cogs.relationship_cog.save_runtime_overrides", lambda _overrides: None)
    send = AsyncMock()
    dashboard_channel = SimpleNamespace(send=send, mention="#relationships")
    send.return_value = SimpleNamespace(id=321)
    guild = SimpleNamespace(get_channel=lambda _id: dashboard_channel)
    bot = SimpleNamespace(relationship_dashboard_channel_id=999)
    cog = RelationshipCog(bot=bot, relationship_service=SimpleNamespace(), restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=guild, user=SimpleNamespace(id=1))

    asyncio.run(cog.relationship_dashboard.callback(cog, interaction))
    assert send.await_count == 1
    interaction.response.send_message.assert_not_awaited()
    assert cog.relationship_dashboard_message_id == 321


def test_on_ready_fetches_dashboard_channel_when_cache_misses(monkeypatch) -> None:
    monkeypatch.setattr("bot.cogs.relationship_cog.load_runtime_overrides", lambda: {})
    monkeypatch.setattr("bot.cogs.relationship_cog.save_runtime_overrides", lambda _overrides: None)
    sent_message = SimpleNamespace(id=555)
    async def empty_history(*, limit):
        if False:
            yield None

    dashboard_channel = SimpleNamespace(
        id=999,
        send=AsyncMock(return_value=sent_message),
        fetch_message=AsyncMock(side_effect=discord.NotFound(response=SimpleNamespace(status=404, reason="Not Found"), message="missing")),
        history=empty_history,
    )
    bot = SimpleNamespace(
        relationship_dashboard_channel_id=999,
        relationship_dashboard_message_id=None,
        get_channel=lambda _id: None,
        fetch_channel=AsyncMock(return_value=dashboard_channel),
        user=SimpleNamespace(id=77),
    )
    cog = RelationshipCog(bot=bot, relationship_service=SimpleNamespace(), restart_service=SimpleNamespace())

    asyncio.run(cog.on_ready())

    bot.fetch_channel.assert_awaited_once_with(999)
    dashboard_channel.send.assert_awaited_once()
    assert cog.relationship_dashboard_message_id == 555


def test_on_ready_tolerates_dashboard_channel_fetch_failure_and_next_command_still_works(monkeypatch) -> None:
    monkeypatch.setattr("bot.cogs.relationship_cog.load_runtime_overrides", lambda: {})
    monkeypatch.setattr("bot.cogs.relationship_cog.save_runtime_overrides", lambda _overrides: None)
    service = SimpleNamespace(
        list_relationships=lambda **_kwargs: [],
        update_user_display_name=lambda **_kwargs: None,
    )
    bot = SimpleNamespace(
        relationship_dashboard_channel_id=999,
        relationship_dashboard_message_id=None,
        get_channel=lambda _id: None,
        fetch_channel=AsyncMock(
            side_effect=discord.HTTPException(
                response=SimpleNamespace(status=503, reason="Unavailable"),
                message="fetch failed",
            )
        ),
        user=SimpleNamespace(id=77),
    )
    cog = RelationshipCog(bot=bot, relationship_service=service, restart_service=SimpleNamespace())

    asyncio.run(cog.on_ready())

    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="RestartUser"))
    asyncio.run(cog.relationship.callback(cog, interaction, action="view"))

    bot.fetch_channel.assert_awaited_once_with(999)
    assert "No relationships found" in interaction.response.send_message.await_args.args[0]


def test_on_ready_tolerates_unsupported_fetched_dashboard_channel_and_next_command_still_works(monkeypatch) -> None:
    monkeypatch.setattr("bot.cogs.relationship_cog.load_runtime_overrides", lambda: {})
    monkeypatch.setattr("bot.cogs.relationship_cog.save_runtime_overrides", lambda _overrides: None)
    service = SimpleNamespace(
        list_relationships=lambda **_kwargs: [],
        update_user_display_name=lambda **_kwargs: None,
    )
    unsupported_channel = SimpleNamespace(id=999)
    bot = SimpleNamespace(
        relationship_dashboard_channel_id=999,
        relationship_dashboard_message_id=None,
        get_channel=lambda _id: None,
        fetch_channel=AsyncMock(return_value=unsupported_channel),
        user=SimpleNamespace(id=77),
    )
    cog = RelationshipCog(bot=bot, relationship_service=service, restart_service=SimpleNamespace())

    asyncio.run(cog.on_ready())

    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="RestartUser"))
    asyncio.run(cog.relationship.callback(cog, interaction, action="view"))

    bot.fetch_channel.assert_awaited_once_with(999)
    assert "No relationships found" in interaction.response.send_message.await_args.args[0]


def test_on_ready_rehydrates_existing_dashboard_by_marker(monkeypatch) -> None:
    monkeypatch.setattr("bot.cogs.relationship_cog.load_runtime_overrides", lambda: {})
    monkeypatch.setattr("bot.cogs.relationship_cog.save_runtime_overrides", lambda _overrides: None)
    existing_message = SimpleNamespace(
        id=654,
        author=SimpleNamespace(id=77),
        embeds=[SimpleNamespace(footer=SimpleNamespace(text="relationship-dashboard-static-v1"))],
        edit=AsyncMock(),
    )

    async def history_messages(*, limit):
        yield existing_message

    dashboard_channel = SimpleNamespace(
        id=999,
        send=AsyncMock(),
        fetch_message=AsyncMock(side_effect=discord.NotFound(response=SimpleNamespace(status=404, reason="Not Found"), message="missing")),
        history=history_messages,
    )
    bot = SimpleNamespace(
        relationship_dashboard_channel_id=999,
        relationship_dashboard_message_id=111,
        get_channel=lambda _id: dashboard_channel,
        user=SimpleNamespace(id=77),
    )
    cog = RelationshipCog(bot=bot, relationship_service=SimpleNamespace(), restart_service=SimpleNamespace())

    asyncio.run(cog.on_ready())

    existing_message.edit.assert_awaited_once()
    dashboard_channel.send.assert_not_called()
    assert cog.relationship_dashboard_message_id == 654


def test_on_ready_recovers_when_saved_dashboard_fetch_errors(monkeypatch) -> None:
    monkeypatch.setattr("bot.cogs.relationship_cog.load_runtime_overrides", lambda: {})
    monkeypatch.setattr("bot.cogs.relationship_cog.save_runtime_overrides", lambda _overrides: None)
    sent_message = SimpleNamespace(id=777)

    async def empty_history(*, limit):
        if False:
            yield None

    dashboard_channel = SimpleNamespace(
        id=999,
        send=AsyncMock(return_value=sent_message),
        fetch_message=AsyncMock(
            side_effect=discord.HTTPException(
                response=SimpleNamespace(status=500, reason="Server Error"),
                message="boom",
            )
        ),
        history=empty_history,
    )
    bot = SimpleNamespace(
        relationship_dashboard_channel_id=999,
        relationship_dashboard_message_id=111,
        get_channel=lambda _id: dashboard_channel,
        user=SimpleNamespace(id=77),
    )
    cog = RelationshipCog(bot=bot, relationship_service=SimpleNamespace(), restart_service=SimpleNamespace())

    asyncio.run(cog.on_ready())

    dashboard_channel.fetch_message.assert_awaited_once_with(111)
    dashboard_channel.send.assert_awaited_once()
    assert cog.relationship_dashboard_message_id == 777


def test_on_ready_recovers_when_dashboard_history_scan_fails(monkeypatch) -> None:
    monkeypatch.setattr("bot.cogs.relationship_cog.load_runtime_overrides", lambda: {})
    monkeypatch.setattr("bot.cogs.relationship_cog.save_runtime_overrides", lambda _overrides: None)
    sent_message = SimpleNamespace(id=888)

    async def broken_history(*, limit):
        raise discord.Forbidden(response=SimpleNamespace(status=403, reason="Forbidden"), message="history denied")
        yield None

    dashboard_channel = SimpleNamespace(
        id=999,
        send=AsyncMock(return_value=sent_message),
        fetch_message=AsyncMock(side_effect=discord.NotFound(response=SimpleNamespace(status=404, reason="Not Found"), message="missing")),
        history=broken_history,
    )
    bot = SimpleNamespace(
        relationship_dashboard_channel_id=999,
        relationship_dashboard_message_id=None,
        get_channel=lambda _id: dashboard_channel,
        user=SimpleNamespace(id=77),
    )
    cog = RelationshipCog(bot=bot, relationship_service=SimpleNamespace(), restart_service=SimpleNamespace())

    asyncio.run(cog.on_ready())

    dashboard_channel.fetch_message.assert_not_awaited()
    dashboard_channel.send.assert_awaited_once()
    assert cog.relationship_dashboard_message_id == 888


def test_on_ready_tolerates_dashboard_post_failure_and_next_command_still_works(monkeypatch) -> None:
    monkeypatch.setattr("bot.cogs.relationship_cog.load_runtime_overrides", lambda: {})
    monkeypatch.setattr("bot.cogs.relationship_cog.save_runtime_overrides", lambda _overrides: None)

    async def empty_history(*, limit):
        if False:
            yield None

    dashboard_channel = SimpleNamespace(
        id=999,
        send=AsyncMock(
            side_effect=discord.HTTPException(
                response=SimpleNamespace(status=503, reason="Unavailable"),
                message="send failed",
            )
        ),
        fetch_message=AsyncMock(side_effect=discord.NotFound(response=SimpleNamespace(status=404, reason="Not Found"), message="missing")),
        history=empty_history,
    )
    service = SimpleNamespace(
        list_relationships=lambda **_kwargs: [],
        update_user_display_name=lambda **_kwargs: None,
    )
    bot = SimpleNamespace(
        relationship_dashboard_channel_id=999,
        relationship_dashboard_message_id=None,
        get_channel=lambda _id: dashboard_channel,
        user=SimpleNamespace(id=77),
    )
    cog = RelationshipCog(bot=bot, relationship_service=service, restart_service=SimpleNamespace())

    asyncio.run(cog.on_ready())

    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="RestartUser"))
    asyncio.run(cog.relationship.callback(cog, interaction, action="view"))

    dashboard_channel.send.assert_awaited_once()
    assert cog.relationship_dashboard_message_id is None
    assert "No relationships found" in interaction.response.send_message.await_args.args[0]


def test_dashboard_view_button_returns_ephemeral_summary() -> None:
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=100))
    interaction.type = discord.InteractionType.component
    interaction.data = {"custom_id": "relhub:view"}

    rows = [
        SimpleNamespace(
            id=7,
            subject_id=100,
            object_id=200,
            relationship_type="owns_pet",
            status="accepted",
            created_at="2026-02-01T00:00:00+00:00",
            metadata={},
        )
    ]
    service = SimpleNamespace(list_relationships=lambda **_kwargs: rows, get_user_display_name=lambda user_id: f"<@{user_id}>")
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())

    asyncio.run(cog.on_interaction(interaction))
    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert "👨‍👩‍👧‍👦 Relationship view for <@100> · Active relationships" == embed.title
    assert "<@200>" in embed.description
    assert "⬅️ Page 1/1 ➡️" == embed.footer.text


def test_relationship_view_uses_pagination_for_large_active_list() -> None:
    rows = [
        SimpleNamespace(
            id=i,
            subject_id=100,
            relationship_type="owns_pet",
            object_id=200 + i,
            status="accepted",
            created_at="2026-01-01T00:00:00+00:00",
            metadata={},
        )
        for i in range(1, 10)
    ]
    service = SimpleNamespace(list_relationships=lambda **_kwargs: rows, get_user_display_name=lambda user_id: f"<@{user_id}>")
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=100))

    # Test the internal method directly since command now uses modal
    asyncio.run(cog._run_relationship_action(interaction, action="view", user=None))
    kwargs = interaction.response.send_message.await_args.kwargs
    embed = kwargs["embed"]
    assert "Showing active relationships 1–8 of 9." in embed.description
    assert "⬅️ Page 1/2 ➡️" == embed.footer.text


def test_relationship_cog_no_longer_exposes_legacy_admin_commands() -> None:
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=SimpleNamespace(), restart_service=SimpleNamespace())

    assert not hasattr(cog, "admin_relationship")
    assert not hasattr(cog, "admin_relationship_request")
    assert not hasattr(cog, "admin_relationship_user")
    assert not hasattr(cog, "admin_relationship_type")
    assert not hasattr(cog, "_build_admin_quick_action_view")
    assert hasattr(cog, "_admin_relationship_edit")
    assert hasattr(cog, "_admin_relationship_type_list")


def test_admin_debug_relationship_denied_when_not_admin() -> None:
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=False, reason="no"))
    service = SimpleNamespace(debug_relationships=lambda **_kwargs: [])
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    user = SimpleNamespace(id=1, roles=[], guild_permissions=SimpleNamespace(administrator=False))
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(cog._admin_relationship_edit(interaction, relationship_id="REL-000001"))
    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert "not authorized" in embed.description.lower()
    assert "Reason Code: NOT_AUTHORIZED" in embed.footer.text


def test_admin_debug_relationship_formats_recent_rows_with_attributes() -> None:
    rows = [
        SimpleNamespace(
            id=1,
            subject_id=10,
            relationship_type="owns_pet",
            object_id=20,
            status="accepted",
            created_at="2026-01-01T00:00:00+00:00",
            confirmed_at="2026-01-01T01:00:00+00:00",
            metadata={"request_id": "REL-000001"},
        ),
        SimpleNamespace(
            id=2,
            subject_id=10,
            relationship_type="owns_pet",
            object_id=30,
            status="pending",
            created_at="2026-02-01T00:00:00+00:00",
            confirmed_at=None,
            metadata={},
        ),
    ]
    service = SimpleNamespace(
        debug_relationships=lambda **_kwargs: rows,
        relationship_types={
                "owns_pet": SimpleNamespace(
                    reverse_type="owned_by",
                    display_name="Pet/Owner",
                    config=SimpleNamespace(
                        to_storage_dict=lambda: {
                            "active": True,
                            "temporary": False,
                            "visible_in_view": True,
                        }
                    ),
                )
            },
            update_user_display_name=lambda **_kwargs: None,
    )
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    user = SimpleNamespace(id=1, roles=[], guild_permissions=SimpleNamespace(administrator=True), display_name="TestUser")
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(cog._admin_debug_relationship(interaction, user=None, request_id=None))
    content = interaction.response.send_message.await_args.args[0]
    assert "most recent first" in content
    assert "status: `pending`" in content
    assert "participants: <@10> -> <@30>" in content
    assert "config=active=True, temporary=False, visible_in_view=True" in content


def test_on_member_remove_ends_relationships_and_posts_update() -> None:
    sent = AsyncMock()
    updates_channel = SimpleNamespace(send=sent)
    guild = SimpleNamespace(id=9, get_channel=lambda _id: updates_channel)
    service = SimpleNamespace(end_all_relationships_for_user=lambda **_kwargs: SimpleNamespace(ended_pairs=2))
    cog = RelationshipCog(
        bot=SimpleNamespace(relationship_updates_channel_id=321),
        relationship_service=service,
        restart_service=SimpleNamespace(),
    )
    member = SimpleNamespace(id=12, mention="<@12>", guild=guild)

    asyncio.run(cog.on_member_remove(member))
    assert sent.await_count == 1




def test_relationship_accept_by_user_calls_service() -> None:
    service = SimpleNamespace(
        accept_request_for_users=lambda **_kwargs: SimpleNamespace(
            allowed=True, reason="Relationship accepted.", reason_code="REQUEST_FINALIZED"
        ),
        list_relationships=lambda **_kwargs: [],
        get_relationship_display_name=lambda rt: rt,
    )
    cog = RelationshipCog(bot=SimpleNamespace(settings=SimpleNamespace(relationship_required_roles_accept=None)), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))

    asyncio.run(cog._run_relationship_action(interaction, action="accept", user=SimpleNamespace(id=2)))
    assert "REQUEST_FINALIZED" in interaction.response.send_message.await_args.args[0]


def test_relationship_reject_by_user_calls_service() -> None:
    service = SimpleNamespace(
        reject_request_for_users=lambda **_kwargs: SimpleNamespace(reason="Relationship rejected.", reason_code="REQUEST_FINALIZED")
    )
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))

    asyncio.run(cog._run_relationship_action(interaction, action="reject", user=SimpleNamespace(id=2)))
    assert "REQUEST_FINALIZED" in interaction.response.send_message.await_args.args[0]


def test_relationship_deny_action_routes_to_reject_prompt_when_no_user_selected() -> None:
    service = SimpleNamespace(
        update_user_display_name=lambda **_kwargs: None,
        list_relationships=lambda **_kwargs: [],
        reject_request_for_users=lambda **_kwargs: SimpleNamespace(reason="Relationship rejected.", reason_code="REQUEST_FINALIZED"),
    )
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="Invoker"))

    asyncio.run(cog.relationship.callback(cog, interaction, action="deny"))
    assert "Pending requests you can reject" in interaction.response.send_message.await_args.args[0]


def test_relationship_cancel_calls_service() -> None:
    service = SimpleNamespace(
        cancel_request_for_users=lambda **_kwargs: SimpleNamespace(reason="Relationship request cancelled.", reason_code="REQUEST_CANCELLED")
    )
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))

    asyncio.run(cog._run_relationship_action(interaction, action="cancel_request", user=SimpleNamespace(id=2)))
    assert "REQUEST_CANCELLED" in interaction.response.send_message.await_args.args[0]


def test_relationship_end_calls_service() -> None:
    service = SimpleNamespace(
        end_relationship_for_users=lambda **_kwargs: SimpleNamespace(
            allowed=True, reason="Relationship ended.", reason_code="RELATIONSHIP_ENDED"
        ),
        get_relationship_display_name=lambda rt: rt or "unknown",
    )
    cog = RelationshipCog(bot=SimpleNamespace(settings=SimpleNamespace(relationship_required_roles_end=None)), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))

    asyncio.run(cog._run_relationship_action(interaction, action="end", user=SimpleNamespace(id=2)))
    assert "RELATIONSHIP_ENDED" in interaction.response.send_message.await_args.args[0]


def test_custom_announcement_templates() -> None:
    """Test that custom announcement templates are used when configured."""
    from unittest.mock import patch

    service = SimpleNamespace(
        list_relationships=lambda **_kwargs: [],
        get_relationship_display_name=lambda rt: "Pet/Owner",
    )
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())

    # Test custom pet template
    with patch('bot.cogs.relationship_cog.load_runtime_overrides') as mock_load:
        mock_load.return_value = {"RELATIONSHIP_ANNOUNCEMENT_TEMPLATE_PET": "Custom: {user1} adopted {user2}! {sparkles}"}
        title, description, color = cog._generate_creation_announcement(1, 2, "owns_pet")
        assert "Custom: <@1> adopted <@2>! ✨" == description

    # Test fallback to default when no custom template
    with patch('bot.cogs.relationship_cog.load_runtime_overrides') as mock_load:
        mock_load.return_value = {}
        title, description, color = cog._generate_creation_announcement(1, 2, "owns_pet")
        assert "Congratulations! <@1> has adopted <@2> as their pet!" in description


def test_custom_template_auto_appends_tags_when_mentions_missing() -> None:
    from unittest.mock import patch

    service = SimpleNamespace(
        list_relationships=lambda **_kwargs: [],
        get_relationship_display_name=lambda rt: "Pet/Owner",
    )
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())

    with patch("bot.cogs.relationship_cog.load_runtime_overrides") as mock_load:
        mock_load.return_value = {"RELATIONSHIP_ANNOUNCEMENT_TEMPLATE_PET": "No direct mentions here."}
        _, description, _ = cog._generate_creation_announcement(1, 2, "owns_pet")
        assert "No direct mentions here." in description
        assert "<@1>" in description
        assert "<@2>" in description


def test_admin_relationship_edit_rejects_invalid_metadata_json() -> None:
    service = SimpleNamespace(update_user_display_name=lambda **_kwargs: None)
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    user = SimpleNamespace(id=1, roles=[], guild_permissions=SimpleNamespace(administrator=True), display_name="TestUser")
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(cog._admin_relationship_edit(interaction, relationship_id="REL-000001", metadata_json="{not-json}"))
    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert "valid JSON" in embed.description
    assert "Reason Code: INVALID_METADATA_JSON" in embed.footer.text


def test_admin_relationship_edit_calls_service() -> None:
    service = SimpleNamespace(
        admin_update_request=lambda **_kwargs: SimpleNamespace(reason="Relationship request updated.", reason_code="REQUEST_UPDATED"),
        update_user_display_name=lambda **_kwargs: None,
    )
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    user = SimpleNamespace(id=1, roles=[], guild_permissions=SimpleNamespace(administrator=True), display_name="TestUser")
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(
        cog._admin_relationship_edit(
            interaction,
            relationship_id="REL-000001",
            subject=SimpleNamespace(id=10, display_name="User10"),
            relationship_type="owns_pet",
            object_user=SimpleNamespace(id=20, display_name="User20"),
            status="accepted",
            created_at="2026-01-01T00:00:00+00:00",
            confirmed_at_mode="set_now",
            metadata_json='{"note":"ok"}',
        )
    )
    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert embed.title == "Relationship Request Updated"
    assert "Reason Code: REQUEST_UPDATED" in embed.footer.text


def test_admin_relationship_edit_can_resolve_relationship_by_users() -> None:
    service = SimpleNamespace(
        get_pending_request_id_for_users=lambda **_kwargs: SimpleNamespace(
            allowed=True,
            reason="Pending relationship request found.",
            reason_code="REQUEST_FOUND",
            request_id="REL-000002",
        ),
        admin_update_request=lambda **_kwargs: SimpleNamespace(reason="Relationship request updated.", reason_code="REQUEST_UPDATED"),
        update_user_display_name=lambda **_kwargs: None,
    )
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    user = SimpleNamespace(id=1, roles=[], guild_permissions=SimpleNamespace(administrator=True), display_name="TestUser")
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(
        cog._admin_relationship_edit(
            interaction,
            initiator=SimpleNamespace(id=10, display_name="User10"),
            target=SimpleNamespace(id=20, display_name="User20"),
            confirmed_at_mode="keep",
        )
    )
    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert embed.title == "Relationship Request Updated"
    assert "Reason Code: REQUEST_UPDATED" in embed.footer.text


def test_admin_relationship_edit_surfaces_service_invariant_failures() -> None:
    service = SimpleNamespace(
        admin_update_request=lambda **_kwargs: SimpleNamespace(
            allowed=False,
            reason="A pending or accepted relationship already exists.",
            reason_code="DUPLICATE_RELATIONSHIP",
        ),
        update_user_display_name=lambda **_kwargs: None,
    )
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    user = SimpleNamespace(id=1, roles=[], guild_permissions=SimpleNamespace(administrator=True), display_name="TestUser")
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(cog._admin_relationship_edit(interaction, relationship_id="REL-000001", object_user=SimpleNamespace(id=20)))

    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert embed.title == "Request Update Result"
    assert "pending or accepted relationship already exists" in embed.description.lower()
    assert "Reason Code: DUPLICATE_RELATIONSHIP" in embed.footer.text


def test_admin_relationship_edit_posts_announcement_when_request_becomes_accepted() -> None:
    rows_before = [SimpleNamespace(status="pending")]
    rows_after = [SimpleNamespace(status="accepted", subject_id=10, object_id=20, relationship_type="owns_pet")]
    service = SimpleNamespace(
        debug_relationships=Mock(side_effect=[rows_before, rows_after]),
        admin_update_request=lambda **_kwargs: SimpleNamespace(reason="Relationship request updated.", reason_code="REQUEST_UPDATED", allowed=True),
        update_user_display_name=lambda **_kwargs: None,
    )
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    user = SimpleNamespace(id=1, roles=[], guild_permissions=SimpleNamespace(administrator=True), display_name="TestUser")
    interaction = DummyInteraction(guild=object(), user=user)
    cog._generate_relationship_announcement = Mock(return_value=("Created", "desc", discord.Color.green()))
    cog._post_relationship_update = AsyncMock()

    asyncio.run(cog._admin_relationship_edit(interaction, relationship_id="REL-000001", status="accepted"))

    cog._post_relationship_update.assert_awaited_once()


def test_admin_relationship_edit_skips_announcement_when_type_disables_create_announcement() -> None:
    rows_before = [SimpleNamespace(status="pending")]
    rows_after = [SimpleNamespace(status="accepted", subject_id=10, object_id=20, relationship_type="quiet_type")]
    service = SimpleNamespace(
        debug_relationships=Mock(side_effect=[rows_before, rows_after]),
        relationship_types={
            "quiet_type": SimpleNamespace(
                config=SimpleNamespace(
                    to_storage_dict=lambda: {
                        "announce_on_create": False,
                        "announce_on_end": True,
                        "visible_in_view": True,
                        "active": True,
                        "temporary": False,
                    }
                )
            )
        },
        list_relationship_types=lambda: [],
        admin_update_request=lambda **_kwargs: SimpleNamespace(reason="Relationship request updated.", reason_code="REQUEST_UPDATED", allowed=True),
        update_user_display_name=lambda **_kwargs: None,
    )
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    user = SimpleNamespace(id=1, roles=[], guild_permissions=SimpleNamespace(administrator=True), display_name="TestUser")
    interaction = DummyInteraction(guild=object(), user=user)
    cog._generate_relationship_announcement = Mock(return_value=("Created", "desc", discord.Color.green()))
    cog._post_relationship_update = AsyncMock()

    asyncio.run(cog._admin_relationship_edit(interaction, relationship_id="REL-000001", status="accepted"))

    cog._generate_relationship_announcement.assert_not_called()
    cog._post_relationship_update.assert_not_awaited()


def test_admin_relationship_create_for_users_posts_announcement_on_success() -> None:
    service = SimpleNamespace(
        create_request=lambda **_kwargs: SimpleNamespace(allowed=True, reason="created", reason_code="REQUEST_CREATED", request_id="REL-123"),
        accept_request=lambda **_kwargs: SimpleNamespace(allowed=True, reason="Relationship accepted.", reason_code="REQUEST_FINALIZED"),
        debug_relationships=lambda **_kwargs: [SimpleNamespace(status="accepted", subject_id=10, object_id=20, relationship_type="owns_pet")],
        update_user_display_name=lambda **_kwargs: None,
    )
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))
    cog._generate_relationship_announcement = Mock(return_value=("Created", "desc", discord.Color.green()))
    cog._post_relationship_update = AsyncMock()

    asyncio.run(
        cog._admin_relationship_create_for_users(
            interaction,
            initiator=SimpleNamespace(id=10),
            target=SimpleNamespace(id=20),
            relationship_type="owns_pet",
        )
    )

    cog._post_relationship_update.assert_awaited_once()


def test_admin_relationship_approve_for_user_posts_announcement_on_success() -> None:
    service = SimpleNamespace(
        accept_request=lambda **_kwargs: SimpleNamespace(allowed=True, reason="Relationship accepted.", reason_code="REQUEST_FINALIZED"),
        debug_relationships=lambda **_kwargs: [SimpleNamespace(status="accepted", subject_id=10, object_id=20, relationship_type="owns_pet")],
        update_user_display_name=lambda **_kwargs: None,
    )
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))
    cog._generate_relationship_announcement = Mock(return_value=("Created", "desc", discord.Color.green()))
    cog._post_relationship_update = AsyncMock()

    asyncio.run(
        cog._admin_relationship_approve_for_user(
            interaction,
            request_id="REL-123",
            approver=SimpleNamespace(id=20),
        )
    )

    cog._post_relationship_update.assert_awaited_once()


def test_admin_relationship_approve_for_user_can_resolve_latest_request_from_user() -> None:
    service = SimpleNamespace(
        accept_request=Mock(return_value=SimpleNamespace(allowed=True, reason="Relationship accepted.", reason_code="REQUEST_FINALIZED")),
        debug_relationships=lambda **_kwargs: [SimpleNamespace(status="accepted", subject_id=10, object_id=20, relationship_type="owns_pet")],
        update_user_display_name=lambda **_kwargs: None,
    )
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))
    cog._latest_request_id_for_user = Mock(return_value="REL-123")
    cog._generate_relationship_announcement = Mock(return_value=("Created", "desc", discord.Color.green()))
    cog._post_relationship_update = AsyncMock()

    asyncio.run(
        cog._admin_relationship_approve_for_user(
            interaction,
            request_id=None,
            approver=SimpleNamespace(id=20),
        )
    )

    service.accept_request.assert_called_once_with(request_id="REL-123", confirmer_id=20)


def test_admin_relationship_approve_for_user_can_infer_approver_from_request_id() -> None:
    service = SimpleNamespace(
        accept_request=Mock(return_value=SimpleNamespace(allowed=True, reason="Relationship accepted.", reason_code="REQUEST_FINALIZED")),
        debug_relationships=lambda **_kwargs: [
            SimpleNamespace(status="pending", subject_id=10, object_id=20, relationship_type="owns_pet", metadata={"initiator_id": 10}),
            SimpleNamespace(status="pending", subject_id=20, object_id=10, relationship_type="owned_by", metadata={"initiator_id": 10}),
        ],
        update_user_display_name=lambda **_kwargs: None,
    )
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))
    cog._generate_relationship_announcement = Mock(return_value=("Created", "desc", discord.Color.green()))
    cog._post_relationship_update = AsyncMock()

    asyncio.run(
        cog._admin_relationship_approve_for_user(
            interaction,
            request_id="REL-123",
            approver=None,
        )
    )

    service.accept_request.assert_called_once_with(request_id="REL-123", confirmer_id=20)


def test_admin_relationship_update_attribute_can_resolve_latest_request_from_user() -> None:
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=SimpleNamespace(), restart_service=restart_service)
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))
    cog._latest_request_id_for_user = Mock(return_value="REL-123")
    cog._admin_relationship_edit = AsyncMock()

    asyncio.run(
        cog._admin_relationship_update_attribute(
            interaction=interaction,
            request_id=None,
            user=SimpleNamespace(id=20),
            attribute="status",
            attribute_value="accepted",
        )
    )

    cog._admin_relationship_edit.assert_awaited_once_with(
        interaction=interaction,
        relationship_id="REL-123",
        status="accepted",
    )


def test_admin_relationship_reset_user_calls_service() -> None:
    service = SimpleNamespace(
        admin_reset_relationship_history_for_user=lambda **_kwargs: SimpleNamespace(
            reason="Deleted 2 relationship rows for the selected user.",
            reason_code="HISTORY_RESET",
        ),
        update_user_display_name=lambda **_kwargs: None,
    )
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    user = SimpleNamespace(id=1, roles=[], guild_permissions=SimpleNamespace(administrator=True), display_name="TestUser")
    interaction = DummyInteraction(guild=object(), user=user)

    target_user = SimpleNamespace(id=2, display_name="User2")
    asyncio.run(cog._admin_relationship_reset_user(interaction, target_user))
    prompt_embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert prompt_embed.title == "Confirm History Reset"
    assert "about to clear all relationship history" in prompt_embed.description
    assert "Reason Code: CONFIRMATION_REQUIRED" in prompt_embed.footer.text
    assert interaction.response.send_message.await_args.kwargs["view"] is not None

    confirmed_interaction = DummyInteraction(guild=object(), user=user)
    asyncio.run(cog._admin_relationship_reset_user(confirmed_interaction, target_user, confirmed=True))
    embed = confirmed_interaction.response.send_message.await_args.kwargs["embed"]
    assert "Reason Code: HISTORY_RESET" in embed.footer.text
    assert embed.title == "Relationship History Reset"


def test_admin_relationship_type_management_disabled_message() -> None:
    service = SimpleNamespace(
        list_relationship_types=lambda: [],
        update_user_display_name=lambda **_kwargs: None,
    )
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    interaction = DummyInteraction(
        guild=object(),
        user=SimpleNamespace(id=1, roles=[], guild_permissions=SimpleNamespace(administrator=True), display_name="TestUser"),
    )

    asyncio.run(cog._admin_relationship_type_management_disabled(interaction))
    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert embed.title == "Relationship Type Editing Disabled"
    assert "developer-managed only" in embed.description
    assert "Reason Code: RELATIONSHIP_TYPE_EDIT_DISABLED" in embed.footer.text


def test_admin_updates_channel_set_uses_admin_embed_response(monkeypatch) -> None:
    monkeypatch.setattr(relationship_cog_module, "load_runtime_overrides", lambda: {})
    monkeypatch.setattr(relationship_cog_module, "save_runtime_overrides", lambda _overrides: None)
    bot = SimpleNamespace()
    cog = RelationshipCog(bot=bot, relationship_service=SimpleNamespace(), restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))
    channel = SimpleNamespace(id=123, mention="#updates")

    asyncio.run(cog._admin_updates_channel_set(interaction, announcement_channel=channel))

    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert embed.title == "Updates Channel Saved"
    assert "Reason Code: UPDATES_CHANNEL_SAVED" in embed.footer.text


def test_admin_dashboard_channel_set_uses_admin_embed_response(monkeypatch) -> None:
    monkeypatch.setattr(relationship_cog_module, "load_runtime_overrides", lambda: {})
    monkeypatch.setattr(relationship_cog_module, "save_runtime_overrides", lambda _overrides: None)
    bot = SimpleNamespace()
    cog = RelationshipCog(bot=bot, relationship_service=SimpleNamespace(), restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))
    channel = SimpleNamespace(id=456, mention="#dashboard")

    asyncio.run(cog._admin_dashboard_channel_set(interaction, announcement_channel=channel))

    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert embed.title == "Dashboard Channel Saved"
    assert "Reason Code: DASHBOARD_CHANNEL_SAVED" in embed.footer.text
