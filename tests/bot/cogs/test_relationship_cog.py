from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from bot.cogs.relationship_cog import RelationshipCog
from bot.services.restart_service import RestartDecision


class DummyInteraction:
    def __init__(self, *, guild=None, user=None, channel=None) -> None:
        self.guild = guild
        self.user = user
        self.channel = channel
        self.response = SimpleNamespace(send_message=AsyncMock())


def test_relationship_create_rejects_dm() -> None:
    service = SimpleNamespace(create_request=lambda **_kwargs: SimpleNamespace(reason="ok", reason_code="OK", request_id="x"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=None, user=SimpleNamespace(id=1), channel=SimpleNamespace(id=10))

    asyncio.run(
        cog.relationship.callback(
            cog, interaction, "create", SimpleNamespace(id=2), "owns_pet", None, "all"
        )
    )
    assert "only available in servers" in interaction.response.send_message.await_args.args[0]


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
    )
    bot = SimpleNamespace(relationship_requests_channel_id=123)
    cog = RelationshipCog(bot=bot, relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=guild, user=SimpleNamespace(id=1, mention="<@1>"), channel=SimpleNamespace(id=10))

    asyncio.run(
        cog.relationship.callback(
            cog, interaction, "create", SimpleNamespace(id=2, mention="<@2>"), "owns_pet", None, "all"
        )
    )

    assert send.await_count == 1
    assert "pending relationship request" in send.await_args.kwargs["content"]


def test_relationship_view_handles_empty_result() -> None:
    service = SimpleNamespace(list_relationships=lambda **_kwargs: [])
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))

    asyncio.run(cog.relationship.callback(cog, interaction, "view", None, None, None, "all"))
    assert "No relationships found" in interaction.response.send_message.await_args.args[0]


def test_relationship_without_action_shows_guided_flow() -> None:
    service = SimpleNamespace()
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))

    asyncio.run(cog.relationship.callback(cog, interaction, None, None, None, None, "all"))
    kwargs = interaction.response.send_message.await_args.kwargs
    assert kwargs["ephemeral"] is True
    assert kwargs["view"] is not None
    assert "Choose a goal below" in interaction.response.send_message.await_args.args[0]


def test_admin_debug_relationship_denied_when_not_admin() -> None:
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=False, reason="no"))
    service = SimpleNamespace(debug_relationships=lambda **_kwargs: [])
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    user = SimpleNamespace(id=1, roles=[], guild_permissions=SimpleNamespace(administrator=False))
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(cog.admin_relationship.callback(cog, interaction, "debug", None, None))
    assert "not authorized" in interaction.response.send_message.await_args.args[0]


def test_relationship_accept_by_user_calls_service() -> None:
    service = SimpleNamespace(
        accept_request_for_users=lambda **_kwargs: SimpleNamespace(reason="Relationship accepted.", reason_code="REQUEST_FINALIZED")
    )
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))

    asyncio.run(cog.relationship.callback(cog, interaction, "accept", SimpleNamespace(id=2), None, None, "all"))
    assert "REQUEST_FINALIZED" in interaction.response.send_message.await_args.args[0]


def test_relationship_reject_by_user_calls_service() -> None:
    service = SimpleNamespace(
        reject_request_for_users=lambda **_kwargs: SimpleNamespace(reason="Relationship rejected.", reason_code="REQUEST_FINALIZED")
    )
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))

    asyncio.run(cog.relationship.callback(cog, interaction, "reject", SimpleNamespace(id=2), None, None, "all"))
    assert "REQUEST_FINALIZED" in interaction.response.send_message.await_args.args[0]


def test_relationship_cancel_calls_service() -> None:
    service = SimpleNamespace(
        cancel_request_for_users=lambda **_kwargs: SimpleNamespace(reason="Relationship request cancelled.", reason_code="REQUEST_CANCELLED")
    )
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))

    asyncio.run(cog.relationship.callback(cog, interaction, "cancel", SimpleNamespace(id=2), None, None, "all"))
    assert "REQUEST_CANCELLED" in interaction.response.send_message.await_args.args[0]


def test_relationship_end_calls_service() -> None:
    service = SimpleNamespace(
        end_relationship_for_users=lambda **_kwargs: SimpleNamespace(reason="Relationship ended.", reason_code="RELATIONSHIP_ENDED")
    )
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))

    asyncio.run(cog.relationship.callback(cog, interaction, "end", SimpleNamespace(id=2), None, None, "all"))
    assert "RELATIONSHIP_ENDED" in interaction.response.send_message.await_args.args[0]


def test_admin_relationship_edit_rejects_invalid_metadata_json() -> None:
    service = SimpleNamespace()
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    user = SimpleNamespace(id=1, roles=[], guild_permissions=SimpleNamespace(administrator=True))
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(
        cog.admin_relationship.callback(
            cog,
            interaction,
            "edit",
            None,
            None,
            "REL-000001",
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            "keep",
            "{not-json}",
        )
    )
    assert "valid JSON" in interaction.response.send_message.await_args.args[0]


def test_admin_relationship_edit_calls_service() -> None:
    service = SimpleNamespace(
        admin_update_request=lambda **_kwargs: SimpleNamespace(reason="Relationship request updated.", reason_code="REQUEST_UPDATED")
    )
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    user = SimpleNamespace(id=1, roles=[], guild_permissions=SimpleNamespace(administrator=True))
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(
        cog.admin_relationship.callback(
            cog,
            interaction,
            "edit",
            None,
            None,
            "REL-000001",
            None,
            None,
            SimpleNamespace(id=10),
            "owns_pet",
            None,
            SimpleNamespace(id=20),
            "accepted",
            "2026-01-01T00:00:00+00:00",
            "set_now",
            '{"note":"ok"}',
        )
    )
    assert "REQUEST_UPDATED" in interaction.response.send_message.await_args.args[0]


def test_admin_relationship_edit_can_resolve_relationship_by_users() -> None:
    service = SimpleNamespace(
        get_pending_request_id_for_users=lambda **_kwargs: SimpleNamespace(
            allowed=True,
            reason="Pending relationship request found.",
            reason_code="REQUEST_FOUND",
            request_id="REL-000002",
        ),
        admin_update_request=lambda **_kwargs: SimpleNamespace(reason="Relationship request updated.", reason_code="REQUEST_UPDATED"),
    )
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    user = SimpleNamespace(id=1, roles=[], guild_permissions=SimpleNamespace(administrator=True))
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(
        cog.admin_relationship.callback(
            cog,
            interaction,
            "edit",
            None,
            None,
            None,
            SimpleNamespace(id=10),
            SimpleNamespace(id=20),
            None,
            None,
            None,
            None,
            None,
            "keep",
            None,
        )
    )
    assert "REQUEST_UPDATED" in interaction.response.send_message.await_args.args[0]


def test_admin_relationship_reset_user_denied_when_not_admin() -> None:
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=False, reason="no"))
    service = SimpleNamespace(admin_reset_relationship_history_for_user=lambda **_kwargs: None)
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    user = SimpleNamespace(id=1, roles=[], guild_permissions=SimpleNamespace(administrator=False))
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(cog.admin_relationship.callback(cog, interaction, "reset_user", SimpleNamespace(id=2)))
    assert "not authorized" in interaction.response.send_message.await_args.args[0]


def test_admin_relationship_reset_user_calls_service() -> None:
    service = SimpleNamespace(
        admin_reset_relationship_history_for_user=lambda **_kwargs: SimpleNamespace(
            reason="Deleted 2 relationship rows for the selected user.",
            reason_code="HISTORY_RESET",
        )
    )
    restart_service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = RelationshipCog(bot=SimpleNamespace(), relationship_service=service, restart_service=restart_service)
    user = SimpleNamespace(id=1, roles=[], guild_permissions=SimpleNamespace(administrator=True))
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(cog.admin_relationship.callback(cog, interaction, "reset_user", SimpleNamespace(id=2)))
    assert "HISTORY_RESET" in interaction.response.send_message.await_args.args[0]
