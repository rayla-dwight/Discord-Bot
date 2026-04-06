from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from bot.cogs.admin_cog import AdminCog
from bot.services.restart_service import RestartDecision


class DummyInteraction:
    def __init__(self, *, guild=None, user=None) -> None:
        self.guild = guild
        self.user = user
        self.application_id = 12345
        self.token = "interaction-token"
        self.namespace = SimpleNamespace()
        self.response = SimpleNamespace(send_message=AsyncMock(), edit_message=AsyncMock(), is_done=Mock(return_value=False))
        self.followup = SimpleNamespace(send=AsyncMock())
        self.delete_original_response = AsyncMock()


def test_admin_restart_rejects_unauthorized() -> None:
    restart_service = SimpleNamespace(
        validate_restart_request=lambda _req: RestartDecision(
            allowed=False,
            reason="denied",
            reason_code="NOT_AUTHORIZED",
        ),
        execute_restart=AsyncMock(),
    )
    bot = SimpleNamespace(
        status_service=SimpleNamespace(record_pending_restart_ack=Mock(), clear_pending_restart_ack=Mock()),
        shutdown_grace_seconds=15,
    )
    cog = AdminCog(bot=bot, restart_service=restart_service)
    cog._shutdown_bot = AsyncMock()
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, roles=[]))

    asyncio.run(cog.admin_restart.callback(cog, interaction))

    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert embed.title == "Restart Denied"
    assert "Reason Code: NOT_AUTHORIZED" in embed.footer.text
    restart_service.execute_restart.assert_not_called()


def test_admin_restart_clears_acknowledgement_on_success() -> None:
    async def fake_execute_restart(*, request, announce_restart, shutdown):
        await shutdown()
        return RestartDecision(allowed=True, reason="done", reason_code="RESTART_INITIATED")

    restart_service = SimpleNamespace(
        validate_restart_request=lambda _req: RestartDecision(
            allowed=True,
            reason="ok",
            reason_code="AUTHORIZED",
        ),
        execute_restart=AsyncMock(side_effect=fake_execute_restart),
    )
    status_service = SimpleNamespace(
        record_pending_restart_ack=Mock(),
        clear_pending_restart_ack=Mock(),
    )
    bot = SimpleNamespace(status_service=status_service, shutdown_grace_seconds=15)
    cog = AdminCog(bot=bot, restart_service=restart_service)
    cog._shutdown_bot = AsyncMock()
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, roles=[]))

    asyncio.run(cog.admin_restart.callback(cog, interaction))
    confirm_view = interaction.response.send_message.await_args.kwargs["view"]
    confirm_interaction = DummyInteraction(guild=object(), user=interaction.user)
    confirm_interaction.application_id = interaction.application_id
    confirm_interaction.token = interaction.token
    asyncio.run(confirm_view.confirm_button.callback(confirm_interaction))

    status_service.record_pending_restart_ack.assert_called_once()
    restart_service.execute_restart.assert_awaited_once()


def test_admin_config_view_opens_selector(monkeypatch) -> None:
    cog = AdminCog(bot=SimpleNamespace(), restart_service=SimpleNamespace())
    monkeypatch.setattr(cog, "_is_admin_user", lambda _i: True)
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))

    asyncio.run(cog.config_view.callback(cog, interaction))

    kwargs = interaction.response.send_message.await_args.kwargs
    assert kwargs["view"] is not None
    assert kwargs["embed"].title == "Config Controls"


def test_admin_help_opens_overview(monkeypatch) -> None:
    cog = AdminCog(bot=SimpleNamespace(), restart_service=SimpleNamespace())
    monkeypatch.setattr(cog, "_is_admin_user", lambda _i: True)
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))

    asyncio.run(cog.admin_help.callback(cog, interaction))

    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert embed.title == "Admin Command Help"
    assert "/moderator relationship guide" in embed.fields[1].value


def test_moderator_help_opens_overview_for_admin(monkeypatch) -> None:
    cog = AdminCog(bot=SimpleNamespace(), restart_service=SimpleNamespace())
    monkeypatch.setattr(cog, "_is_moderator_user", lambda _i: True)
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))

    asyncio.run(cog.moderator_help.callback(cog, interaction))

    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert embed.title == "Moderator Command Help"
    assert "/admin ..." in embed.fields[1].value


def test_admin_restart_shows_confirmation_before_execution() -> None:
    restart_service = SimpleNamespace(
        validate_restart_request=lambda _req: RestartDecision(
            allowed=True,
            reason="ok",
            reason_code="AUTHORIZED",
        ),
        execute_restart=AsyncMock(),
    )
    bot = SimpleNamespace(status_service=SimpleNamespace(record_pending_restart_ack=Mock(), clear_pending_restart_ack=Mock()))
    cog = AdminCog(bot=bot, restart_service=restart_service)
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, roles=[]))

    asyncio.run(cog.admin_restart.callback(cog, interaction))

    kwargs = interaction.response.send_message.await_args.kwargs
    assert kwargs["embed"].title == "Confirm Restart"
    assert kwargs["view"] is not None
    restart_service.execute_restart.assert_not_called()


def test_admin_restart_enforces_cooldown() -> None:
    restart_service = SimpleNamespace(
        validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok", reason_code="AUTHORIZED"),
        execute_restart=AsyncMock(),
    )
    cog = AdminCog(
        bot=SimpleNamespace(status_service=SimpleNamespace(record_pending_restart_ack=Mock(), clear_pending_restart_ack=Mock())),
        restart_service=restart_service,
    )
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, roles=[]))
    cog._mark_cooldown(action="admin.restart", user_id=1)

    asyncio.run(cog.admin_restart.callback(cog, interaction))

    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert embed.title == "Restart Cooling Down"
    restart_service.execute_restart.assert_not_called()


def test_admin_config_set_validate_only_does_not_save(monkeypatch) -> None:
    cog = AdminCog(bot=SimpleNamespace(), restart_service=SimpleNamespace())
    monkeypatch.setattr(cog, "_is_admin_user", lambda _i: True)
    monkeypatch.setattr(cog, "get_current_value", lambda _key: "123")
    monkeypatch.setattr("bot.cogs.admin_cog.save_runtime_overrides", Mock())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))

    asyncio.run(
        cog.config_set.callback(
            cog,
            interaction,
            key="COMMAND_GUILD_ID",
            value="456",
            validate_only=True,
        )
    )

    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert embed.title == "Validation Passed"
    assert "Pending Value" in [field.name for field in embed.fields]


def test_request_id_autocomplete_scopes_to_selected_user() -> None:
    relationship_cog = SimpleNamespace(
        relationship_service=SimpleNamespace(
            debug_relationships=lambda request_id=None: [
                SimpleNamespace(subject_id=2, object_id=3, created_at="2026-04-04T12:00:00+00:00", metadata={"request_id": "REL-1"}),
                SimpleNamespace(subject_id=4, object_id=5, created_at="2026-04-04T11:00:00+00:00", metadata={"request_id": "REL-2"}),
            ]
        )
    )
    bot = SimpleNamespace(get_cog=lambda name: relationship_cog if name == "RelationshipCog" else None)
    cog = AdminCog(bot=bot, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))
    interaction.namespace.user = SimpleNamespace(id=2)

    choices = asyncio.run(cog._request_id_autocomplete(interaction, ""))

    assert [choice.value for choice in choices] == ["REL-1"]


def test_admin_relationship_user_clear_history_opens_confirmation(monkeypatch) -> None:
    relationship_cog = SimpleNamespace(
        relationship_service=SimpleNamespace(update_user_display_name=lambda **_kwargs: None),
    )
    bot = SimpleNamespace(get_cog=lambda name: relationship_cog if name == "RelationshipCog" else None)
    cog = AdminCog(bot=bot, restart_service=SimpleNamespace())
    monkeypatch.setattr(cog, "_is_admin_user", lambda _i: True)
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="Admin"))

    asyncio.run(
        cog.relationship_user_clear_history.callback(
            cog,
            interaction,
            user=SimpleNamespace(id=2, display_name="User2"),
        )
    )

    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert embed.title == "Confirm History Reset"
    assert interaction.response.send_message.await_args.kwargs["view"] is not None


def test_confirm_clear_relationship_history_delegates_to_relationship_cog() -> None:
    relationship_cog = SimpleNamespace(
        _admin_relationship_reset_user=AsyncMock(),
        relationship_service=SimpleNamespace(update_user_display_name=lambda **_kwargs: None),
    )
    bot = SimpleNamespace(get_cog=lambda name: relationship_cog if name == "RelationshipCog" else None)
    cog = AdminCog(bot=bot, restart_service=SimpleNamespace())
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="Admin"))
    user = SimpleNamespace(id=2, display_name="User2")

    asyncio.run(
        cog._confirm_clear_relationship_history(
            interaction,
            audit_id="MODUSER-12345678",
            user=user,
        )
    )

    relationship_cog._admin_relationship_reset_user.assert_awaited_once_with(interaction, user, confirmed=True)


def test_admin_relationship_create_delegates_to_relationship_cog(monkeypatch) -> None:
    relationship_cog = SimpleNamespace(
        _admin_relationship_create_for_users=AsyncMock(),
        relationship_service=SimpleNamespace(update_user_display_name=lambda **_kwargs: None),
    )
    bot = SimpleNamespace(get_cog=lambda name: relationship_cog if name == "RelationshipCog" else None)
    cog = AdminCog(bot=bot, restart_service=SimpleNamespace())
    monkeypatch.setattr(cog, "_is_admin_user", lambda _i: True)
    interaction = DummyInteraction(
        guild=object(),
        user=SimpleNamespace(id=1, display_name="Admin"),
    )
    user = SimpleNamespace(id=2, display_name="User2")
    target_user = SimpleNamespace(id=3, display_name="User3")

    asyncio.run(
        cog.relationship_create.callback(
            cog,
            interaction,
            user=user,
            target_user=target_user,
            relationship_type="owns_pet",
        )
    )

    relationship_cog._admin_relationship_create_for_users.assert_awaited_once()


def test_admin_relationship_create_returns_embedded_result(monkeypatch) -> None:
    async def fake_create(interaction, *, initiator, target, relationship_type):
        await interaction.response.send_message(
            embed=SimpleNamespace(
                title="Relationship Created",
                description="Created request `REL-1`. Auto-approve result: Relationship accepted.",
                footer=SimpleNamespace(text="Reason Code: REQUEST_FINALIZED | Action: moderator.relationship.create | Audit ID: RELADM-12345678"),
            ),
            ephemeral=True,
        )

    relationship_cog = SimpleNamespace(
        _admin_relationship_create_for_users=fake_create,
        relationship_service=SimpleNamespace(update_user_display_name=lambda **_kwargs: None),
    )
    bot = SimpleNamespace(get_cog=lambda name: relationship_cog if name == "RelationshipCog" else None)
    cog = AdminCog(bot=bot, restart_service=SimpleNamespace())
    monkeypatch.setattr(cog, "_is_admin_user", lambda _i: True)
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="Admin"))

    asyncio.run(
        cog.relationship_create.callback(
            cog,
            interaction,
            user=SimpleNamespace(id=2, display_name="User2"),
            target_user=SimpleNamespace(id=3, display_name="User3"),
            relationship_type="owns_pet",
        )
    )

    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert embed.title == "Relationship Created"
    assert "REQUEST_FINALIZED" in embed.footer.text


def test_admin_relationship_approve_returns_embedded_result(monkeypatch) -> None:
    async def fake_approve(interaction, *, request_id, approver):
        await interaction.response.send_message(
            embed=SimpleNamespace(
                title="Relationship Request Approved",
                description="Relationship accepted.",
                footer=SimpleNamespace(text="Reason Code: REQUEST_FINALIZED | Action: moderator.relationship.approve | Audit ID: RELADM-12345678"),
            ),
            ephemeral=True,
        )

    relationship_cog = SimpleNamespace(
        _admin_relationship_approve_for_user=fake_approve,
        relationship_service=SimpleNamespace(update_user_display_name=lambda **_kwargs: None),
    )
    bot = SimpleNamespace(get_cog=lambda name: relationship_cog if name == "RelationshipCog" else None)
    cog = AdminCog(bot=bot, restart_service=SimpleNamespace())
    monkeypatch.setattr(cog, "_is_admin_user", lambda _i: True)
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="Admin"))

    asyncio.run(
        cog.relationship_approve.callback(
            cog,
            interaction,
            request_id="REL-1",
            user=SimpleNamespace(id=2, display_name="User2"),
        )
    )

    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert embed.title == "Relationship Request Approved"
    assert "REQUEST_FINALIZED" in embed.footer.text


def test_admin_relationship_guide_opens_guided_view(monkeypatch) -> None:
    cog = AdminCog(bot=SimpleNamespace(), restart_service=SimpleNamespace())
    monkeypatch.setattr(cog, "_is_moderator_user", lambda _i: True)
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="Admin"))

    asyncio.run(cog.relationship_guide.callback(cog, interaction))

    kwargs = interaction.response.send_message.await_args.kwargs
    assert kwargs["view"] is not None
    assert kwargs["embed"].title == "Relationship Moderator Guide"


def test_admin_relationship_guide_user_picker_delegates(monkeypatch) -> None:
    relationship_cog = SimpleNamespace(
        _admin_debug_relationship=AsyncMock(),
        relationship_service=SimpleNamespace(update_user_display_name=lambda **_kwargs: None),
    )
    bot = SimpleNamespace(get_cog=lambda name: relationship_cog if name == "RelationshipCog" else None)
    cog = AdminCog(bot=bot, restart_service=SimpleNamespace())
    picker_view = __import__("bot.cogs.admin_cog", fromlist=["AdminRelationshipUserPickerView"]).AdminRelationshipUserPickerView(
        cog=cog,
        mode="view",
    )
    picker = picker_view.children[0]
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="Admin"))
    picker._values = [SimpleNamespace(id=2, display_name="User2")]

    asyncio.run(picker.callback(interaction))

    relationship_cog._admin_debug_relationship.assert_awaited_once()


def test_admin_relationship_type_list_delegates(monkeypatch) -> None:
    relationship_cog = SimpleNamespace(
        _admin_relationship_type_list=AsyncMock(),
        relationship_service=SimpleNamespace(update_user_display_name=lambda **_kwargs: None),
    )
    bot = SimpleNamespace(get_cog=lambda name: relationship_cog if name == "RelationshipCog" else None)
    cog = AdminCog(bot=bot, restart_service=SimpleNamespace())
    monkeypatch.setattr(cog, "_is_admin_user", lambda _i: True)
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="Admin"))

    asyncio.run(cog.relationship_type_list.callback(cog, interaction))

    relationship_cog._admin_relationship_type_list.assert_awaited_once()


def test_admin_relationship_guide_request_view_picker_delegates() -> None:
    relationship_cog = SimpleNamespace(
        _admin_debug_relationship=AsyncMock(),
        relationship_service=SimpleNamespace(update_user_display_name=lambda **_kwargs: None),
    )
    bot = SimpleNamespace(get_cog=lambda name: relationship_cog if name == "RelationshipCog" else None)
    cog = AdminCog(bot=bot, restart_service=SimpleNamespace())
    picker_view = __import__("bot.cogs.admin_cog", fromlist=["AdminRelationshipUserPickerView"]).AdminRelationshipUserPickerView(
        cog=cog,
        mode="request_view",
    )
    picker = picker_view.children[0]
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="Admin"))
    picker._values = [SimpleNamespace(id=2, display_name="User2")]

    asyncio.run(picker.callback(interaction))

    relationship_cog._admin_debug_relationship.assert_awaited_once()


def test_admin_relationship_guide_approve_latest_picker_delegates() -> None:
    relationship_cog = SimpleNamespace(
        _latest_request_id_for_user=lambda _user_id: "REL-1",
        _admin_relationship_approve_for_user=AsyncMock(),
        relationship_service=SimpleNamespace(update_user_display_name=lambda **_kwargs: None),
    )
    bot = SimpleNamespace(get_cog=lambda name: relationship_cog if name == "RelationshipCog" else None)
    cog = AdminCog(bot=bot, restart_service=SimpleNamespace())
    picker_view = __import__("bot.cogs.admin_cog", fromlist=["AdminRelationshipUserPickerView"]).AdminRelationshipUserPickerView(
        cog=cog,
        mode="approve_latest",
    )
    picker = picker_view.children[0]
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="Admin"))
    selected_user = SimpleNamespace(id=2, display_name="User2")
    picker._values = [selected_user]

    asyncio.run(picker.callback(interaction))

    relationship_cog._admin_relationship_approve_for_user.assert_awaited_once()


def test_admin_relationship_guide_request_update_picker_opens_update_view() -> None:
    relationship_cog = SimpleNamespace(
        relationship_service=SimpleNamespace(update_user_display_name=lambda **_kwargs: None),
    )
    bot = SimpleNamespace(get_cog=lambda name: relationship_cog if name == "RelationshipCog" else None)
    cog = AdminCog(bot=bot, restart_service=SimpleNamespace())
    picker_view = __import__("bot.cogs.admin_cog", fromlist=["AdminRelationshipUserPickerView"]).AdminRelationshipUserPickerView(
        cog=cog,
        mode="request_update",
    )
    picker = picker_view.children[0]
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="Admin"))
    selected_user = SimpleNamespace(id=2, display_name="User2")
    picker._values = [selected_user]
    interaction.response.edit_message = AsyncMock()

    asyncio.run(picker.callback(interaction))

    kwargs = interaction.response.edit_message.await_args.kwargs
    assert kwargs["view"] is not None
    assert kwargs["embed"].title == "Update Latest Request"


def test_admin_relationship_request_update_view_buttons_delegate() -> None:
    relationship_cog = SimpleNamespace(
        _latest_request_id_for_user=lambda _user_id: "REL-1",
        _admin_relationship_update_attribute=AsyncMock(),
    )
    bot = SimpleNamespace(get_cog=lambda name: relationship_cog if name == "RelationshipCog" else None)
    cog = AdminCog(bot=bot, restart_service=SimpleNamespace())
    update_view = __import__("bot.cogs.admin_cog", fromlist=["AdminRelationshipRequestUpdateView"]).AdminRelationshipRequestUpdateView(
        cog=cog,
        user=SimpleNamespace(id=2, display_name="User2"),
    )
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="Admin"))

    asyncio.run(update_view._run_update(interaction, attribute="status", attribute_value="accepted"))

    relationship_cog._admin_relationship_update_attribute.assert_awaited_once()


def test_admin_relationship_request_picker_view_by_id_delegates() -> None:
    relationship_cog = SimpleNamespace(
        _admin_debug_relationship=AsyncMock(),
        relationship_service=SimpleNamespace(
            debug_relationships=lambda request_id=None: [
                SimpleNamespace(
                    subject_id=2,
                    object_id=3,
                    created_at="2026-04-04T12:00:00+00:00",
                    metadata={"request_id": "REL-1", "initiator_id": 2},
                )
            ],
            get_user_display_name=lambda user_id: {2: "User2", 3: "User3"}.get(user_id),
        ),
    )
    bot = SimpleNamespace(get_cog=lambda name: relationship_cog if name == "RelationshipCog" else None)
    cog = AdminCog(bot=bot, restart_service=SimpleNamespace())
    picker_view = __import__("bot.cogs.admin_cog", fromlist=["AdminRelationshipRequestPickerView"]).AdminRelationshipRequestPickerView(
        cog=cog,
        mode="request_view_specific",
    )
    picker = picker_view.children[0]
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="Admin"))
    picker._values = ["REL-1"]

    asyncio.run(picker.callback(interaction))

    relationship_cog._admin_debug_relationship.assert_awaited_once_with(interaction, user=None, request_id="REL-1")


def test_admin_relationship_request_picker_update_by_id_opens_specific_view() -> None:
    relationship_cog = SimpleNamespace(
        relationship_service=SimpleNamespace(
            debug_relationships=lambda request_id=None: [
                SimpleNamespace(
                    subject_id=2,
                    object_id=3,
                    created_at="2026-04-04T12:00:00+00:00",
                    metadata={"request_id": "REL-1", "initiator_id": 2},
                )
            ],
            get_user_display_name=lambda user_id: {2: "User2", 3: "User3"}.get(user_id),
        ),
    )
    bot = SimpleNamespace(get_cog=lambda name: relationship_cog if name == "RelationshipCog" else None)
    cog = AdminCog(bot=bot, restart_service=SimpleNamespace())
    picker_view = __import__("bot.cogs.admin_cog", fromlist=["AdminRelationshipRequestPickerView"]).AdminRelationshipRequestPickerView(
        cog=cog,
        mode="request_update_specific",
    )
    picker = picker_view.children[0]
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="Admin"))
    interaction.response.edit_message = AsyncMock()
    picker._values = ["REL-1"]

    asyncio.run(picker.callback(interaction))

    kwargs = interaction.response.edit_message.await_args.kwargs
    assert kwargs["embed"].title == "Update Request `REL-1`"
    assert kwargs["view"] is not None


def test_admin_relationship_specific_request_update_view_delegates_exact_request() -> None:
    relationship_cog = SimpleNamespace(
        _admin_relationship_update_attribute=AsyncMock(),
    )
    bot = SimpleNamespace(get_cog=lambda name: relationship_cog if name == "RelationshipCog" else None)
    cog = AdminCog(bot=bot, restart_service=SimpleNamespace())
    update_view = __import__(
        "bot.cogs.admin_cog", fromlist=["AdminRelationshipSpecificRequestUpdateView"]
    ).AdminRelationshipSpecificRequestUpdateView(
        cog=cog,
        request_id="REL-9",
        user=SimpleNamespace(id=2, display_name="User2"),
    )
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="Admin"))

    asyncio.run(update_view._run_update(interaction, attribute="confirmed_at", attribute_value="clear"))

    relationship_cog._admin_relationship_update_attribute.assert_awaited_once_with(
        interaction=interaction,
        request_id="REL-9",
        user=update_view.user,
        attribute="confirmed_at",
        attribute_value="clear",
    )


def test_admin_relationship_request_picker_approve_by_id_delegates() -> None:
    relationship_cog = SimpleNamespace(
        _admin_relationship_approve_for_user=AsyncMock(),
        relationship_service=SimpleNamespace(
            debug_relationships=lambda request_id=None: [
                SimpleNamespace(
                    subject_id=2,
                    object_id=3,
                    created_at="2026-04-04T12:00:00+00:00",
                    metadata={"request_id": "REL-1", "initiator_id": 2},
                )
            ],
            get_user_display_name=lambda user_id: {2: "User2", 3: "User3"}.get(user_id),
        ),
    )
    bot = SimpleNamespace(get_cog=lambda name: relationship_cog if name == "RelationshipCog" else None)
    cog = AdminCog(bot=bot, restart_service=SimpleNamespace())
    picker_view = __import__("bot.cogs.admin_cog", fromlist=["AdminRelationshipRequestPickerView"]).AdminRelationshipRequestPickerView(
        cog=cog,
        mode="approve_specific",
    )
    picker = picker_view.children[0]
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="Admin"))
    picker._values = ["REL-1"]

    asyncio.run(picker.callback(interaction))

    kwargs = relationship_cog._admin_relationship_approve_for_user.await_args.kwargs
    assert kwargs["request_id"] == "REL-1"
    assert kwargs["approver"].id == 3


def test_admin_relationship_approve_allows_request_id_without_user() -> None:
    relationship_cog = SimpleNamespace(
        _admin_relationship_approve_for_user=AsyncMock(),
        relationship_service=SimpleNamespace(update_user_display_name=lambda **_kwargs: None),
    )
    bot = SimpleNamespace(get_cog=lambda name: relationship_cog if name == "RelationshipCog" else None)
    cog = AdminCog(
        bot=bot,
        restart_service=SimpleNamespace(
            validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok", reason_code="AUTHORIZED")
        ),
    )
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="Admin"))

    asyncio.run(cog.relationship_approve.callback(cog, interaction, request_id="REL-1", user=None))

    relationship_cog._admin_relationship_approve_for_user.assert_awaited_once_with(
        interaction,
        request_id="REL-1",
        approver=None,
    )


def test_admin_relationship_request_update_allows_request_id_without_user() -> None:
    relationship_cog = SimpleNamespace(
        _admin_relationship_update_attribute=AsyncMock(),
        relationship_service=SimpleNamespace(update_user_display_name=lambda **_kwargs: None),
    )
    bot = SimpleNamespace(get_cog=lambda name: relationship_cog if name == "RelationshipCog" else None)
    cog = AdminCog(
        bot=bot,
        restart_service=SimpleNamespace(
            validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok", reason_code="AUTHORIZED")
        ),
    )
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, display_name="Admin"))

    asyncio.run(
        cog.relationship_request_update.callback(
            cog,
            interaction,
            user=None,
            request_id="REL-1",
            attribute="status",
            attribute_value="accepted",
        )
    )

    relationship_cog._admin_relationship_update_attribute.assert_awaited_once_with(
        interaction=interaction,
        request_id="REL-1",
        user=None,
        attribute="status",
        attribute_value="accepted",
    )
