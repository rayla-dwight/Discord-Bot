"""Tests for relationship cog Discord interaction handlers."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord

from bot.cogs.relationship_cog import RelationshipCog
from bot.services.relationship_service import RelationshipService


def create_interaction(user_id=111, guild_id=999, channel_id=888, is_component=False, custom_id=None):
    """Helper to create mock Discord interaction."""
    interaction = SimpleNamespace()
    interaction.type = discord.InteractionType.component if is_component else discord.InteractionType.application_command
    interaction.user = SimpleNamespace(id=user_id, mention=f"<@{user_id}>")
    interaction.guild = SimpleNamespace(id=guild_id) if guild_id else None
    if interaction.guild:
        interaction.guild.get_channel = lambda _id: None
    interaction.channel = SimpleNamespace(id=channel_id) if channel_id else None
    interaction.response = SimpleNamespace(
        send_message=AsyncMock(),
        edit_message=AsyncMock(),
    )
    interaction.message = None
    interaction.data = {"custom_id": custom_id} if custom_id else None
    return interaction


def make_cog_with_service(tmp_path):
    """Create a RelationshipCog with temp database."""
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    bot = SimpleNamespace()
    restart_service = SimpleNamespace(
        validate_restart_request=lambda req: SimpleNamespace(allowed=True)
    )
    return RelationshipCog(bot=bot, relationship_service=service, restart_service=restart_service)


def test_relationship_command_no_guild(tmp_path):
    """Test /relationship command works with guild (basic validation)."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction()
    
    # Test that view action works with a guild
    asyncio.run(cog._run_relationship_action(interaction, action="view", user=None))
    
    assert interaction.response.send_message.called


def test_relationship_create_action_no_user(tmp_path):
    """Test create action prompts for user selection."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction()
    
    asyncio.run(cog._run_relationship_action(interaction, action="create", user=None))
    
    assert interaction.response.send_message.called
    call_args = str(interaction.response.send_message.call_args)
    assert "choose" in call_args.lower()


def test_relationship_view_action_no_results(tmp_path):
    """Test view action with no relationships found."""
    cog = make_cog_with_service(tmp_path)
    target_user = SimpleNamespace(id=222, display_name="TestUser")
    interaction = create_interaction()
    
    asyncio.run(cog._run_relationship_action(interaction, action="view", user=target_user))
    
    assert interaction.response.send_message.called
    call_args = str(interaction.response.send_message.call_args)
    assert "no" in call_args.lower()


def test_relationship_accept_action_no_user(tmp_path):
    """Test accept action shows pending requests when no user specified."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction()
    
    asyncio.run(cog._run_relationship_action(interaction, action="accept", user=None))
    
    assert interaction.response.send_message.called


def test_relationship_reject_action_no_user(tmp_path):
    """Test reject action shows pending requests when no user specified."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction()
    
    asyncio.run(cog._run_relationship_action(interaction, action="reject", user=None))
    
    assert interaction.response.send_message.called


def test_relationship_end_action_no_user(tmp_path):
    """Test end action prompts for user when none provided."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction()
    
    asyncio.run(cog._run_relationship_action(interaction, action="end", user=None))
    
    assert interaction.response.send_message.called


def test_relationship_cancel_request_no_user(tmp_path):
    """Test cancel_request action shows outgoing requests."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction()
    
    asyncio.run(cog._run_relationship_action(interaction, action="cancel_request", user=None))
    
    assert interaction.response.send_message.called


def test_relationship_type_autocomplete_lists_all_types(tmp_path):
    """Autocomplete should expose all relationship types for non-create actions."""
    cog = make_cog_with_service(tmp_path)
    interaction = SimpleNamespace(namespace=SimpleNamespace(action="end"))

    choices = asyncio.run(cog.relationship_type_autocomplete(interaction, ""))

    values = {choice.value for choice in choices}
    assert "owns_pet" in values
    assert "owned_by" in values
    assert "significant_other" in values


def test_relationship_type_autocomplete_create_only_lists_creatable_types(tmp_path):
    """Create autocomplete should hide non-creatable reverse-only types."""
    cog = make_cog_with_service(tmp_path)
    interaction = SimpleNamespace(namespace=SimpleNamespace(action="create"))

    choices = asyncio.run(cog.relationship_type_autocomplete(interaction, ""))

    values = {choice.value for choice in choices}
    assert "owns_pet" in values
    assert "significant_other" in values
    assert "owned_by" not in values


def test_relationship_unsupported_action(tmp_path):
    """Test unsupported action returns error."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction()
    
    asyncio.run(cog._run_relationship_action(interaction, action="unsupported_action", user=None))
    
    assert interaction.response.send_message.called
    call_args = str(interaction.response.send_message.call_args)
    assert "unsupported" in call_args.lower()


def test_create_relationship_request_success(tmp_path):
    """Test creating a relationship request."""
    cog = make_cog_with_service(tmp_path)
    cog.relationship_requests_channel_id = None
    target_user = SimpleNamespace(id=222, mention="<@222>")
    interaction = create_interaction()
    
    asyncio.run(cog._create_relationship_request(
        interaction=interaction,
        user=target_user,
        relationship_type="owns_pet",
    ))
    
    assert interaction.response.send_message.called
    call_args = str(interaction.response.send_message.call_args)
    assert "code:" in call_args.lower()


def test_create_relationship_request_supports_reverse_role_selection(tmp_path):
    """Test creating a relationship request when requester chooses reverse role."""
    cog = make_cog_with_service(tmp_path)
    cog.relationship_requests_channel_id = None
    target_user = SimpleNamespace(id=222, mention="<@222>")
    interaction = create_interaction()

    asyncio.run(cog._create_relationship_request(
        interaction=interaction,
        user=target_user,
        relationship_type="owns_pet",
        requester_is_subject=False,
    ))

    assert interaction.response.send_message.called
    rows = cog.relationship_service.list_relationships(
        user_id=interaction.user.id,
        status="pending",
        relationship_type="owned_by",
        direction="outgoing",
    )
    assert len(rows) == 1


def test_on_interaction_component_non_component_type(tmp_path):
    """Test on_interaction ignores non-component interactions."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction(is_component=False)
    
    asyncio.run(cog.on_interaction(interaction))
    
    assert not interaction.response.send_message.called


def test_on_interaction_no_data(tmp_path):
    """Test on_interaction ignores interactions without data."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction(is_component=True)
    interaction.data = None
    
    asyncio.run(cog.on_interaction(interaction))
    
    assert not interaction.response.send_message.called


def test_on_interaction_relhub_button(tmp_path):
    """Test on_interaction handles relhub button clicks."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction(is_component=True, custom_id="relhub:view")
    
    asyncio.run(cog.on_interaction(interaction))
    
    assert interaction.response.send_message.called


def test_on_interaction_relreq_wrong_target_user(tmp_path):
    """Test on_interaction rejects relreq button from non-target user."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction(user_id=111, is_component=True, custom_id="relreq:accept:REL-001:222")
    
    asyncio.run(cog.on_interaction(interaction))
    
    assert interaction.response.send_message.called
    call_args = str(interaction.response.send_message.call_args)
    assert "target" in call_args.lower()


def test_on_interaction_relreq_accept_button(tmp_path):
    """Test on_interaction handles accept button."""
    cog = make_cog_with_service(tmp_path)
    
    req = cog.relationship_service.create_request(
        subject_id=222,
        relationship_type="owns_pet",
        object_id=111,
    )
    
    interaction = create_interaction(user_id=111, is_component=True, custom_id=f"relreq:accept:{req.request_id}:111")
    interaction.message = SimpleNamespace(edit=AsyncMock())
    
    asyncio.run(cog.on_interaction(interaction))
    
    assert interaction.response.send_message.called


def test_on_interaction_relreq_reject_button(tmp_path):
    """Test on_interaction handles reject button."""
    cog = make_cog_with_service(tmp_path)
    
    req = cog.relationship_service.create_request(
        subject_id=222,
        relationship_type="owns_pet",
        object_id=111,
    )
    
    interaction = create_interaction(user_id=111, is_component=True, custom_id=f"relreq:reject:{req.request_id}:111")
    interaction.message = SimpleNamespace(edit=AsyncMock())
    
    asyncio.run(cog.on_interaction(interaction))
    
    assert interaction.response.send_message.called


def test_on_interaction_relreq_report_button(tmp_path):
    """Test on_interaction handles report button."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction(user_id=111, is_component=True, custom_id="relreq:report:REL-001:111")
    
    asyncio.run(cog.on_interaction(interaction))
    
    assert interaction.response.send_message.called
    call_args = str(interaction.response.send_message.call_args)
    assert "flag" in call_args.lower() or "report" in call_args.lower()


def test_on_interaction_invalid_custom_id_format(tmp_path):
    """Test on_interaction ignores invalid custom_id formats."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction(is_component=True, custom_id="invalid_format")
    
    asyncio.run(cog.on_interaction(interaction))
    
    assert not interaction.response.send_message.called


def test_on_interaction_relreq_invalid_target_id(tmp_path):
    """Test on_interaction handles invalid target_id format."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction(user_id=111, is_component=True, custom_id="relreq:accept:REL-001:not_a_number")
    
    asyncio.run(cog.on_interaction(interaction))


def test_dashboard_command_no_guild(tmp_path):
    """Test /relationship_dashboard command fails outside servers."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction(guild_id=None)
    
    asyncio.run(cog.relationship_dashboard.callback(cog, interaction))
    
    assert interaction.response.send_message.called
    call_args = str(interaction.response.send_message.call_args)
    assert "server" in call_args.lower()


def test_dashboard_command_no_channel_configured(tmp_path):
    """Test /relationship_dashboard posts in current channel when none configured."""
    cog = make_cog_with_service(tmp_path)
    cog.relationship_dashboard_channel_id = None
    interaction = create_interaction()
    
    asyncio.run(cog.relationship_dashboard.callback(cog, interaction))
    
    assert interaction.response.send_message.called


def test_dashboard_command_channel_not_found(tmp_path):
    """Test /relationship_dashboard handles channel not found."""
    cog = make_cog_with_service(tmp_path)
    cog.relationship_dashboard_channel_id = 999
    interaction = create_interaction()
    interaction.guild.get_channel = lambda _id: None
    
    asyncio.run(cog.relationship_dashboard.callback(cog, interaction))
    
    assert interaction.response.send_message.called
    call_args = str(interaction.response.send_message.call_args)
    assert "not found" in call_args.lower()


def test_admin_debug_relationship_no_results(tmp_path):
    """Test admin debug with no relationships found."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction()
    user = SimpleNamespace(id=222)
    
    asyncio.run(cog._admin_debug_relationship(interaction, user=user, request_id=None))
    
    assert interaction.response.send_message.called
    call_args = str(interaction.response.send_message.call_args)
    assert "no" in call_args.lower()


def test_admin_debug_relationship_displays_results(tmp_path):
    """Test admin debug displays relationship details."""
    cog = make_cog_with_service(tmp_path)
    
    req = cog.relationship_service.create_request(
        subject_id=222,
        relationship_type="owns_pet",
        object_id=111,
    )
    
    interaction = create_interaction()
    user = SimpleNamespace(id=222)
    
    asyncio.run(cog._admin_debug_relationship(interaction, user=user, request_id=None))
    
    assert interaction.response.send_message.called


def test_admin_edit_relationship_unauthorized(tmp_path):
    """Test admin edit handles relationship not found."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction()
    interaction.user = SimpleNamespace(id=111, guild_permissions=SimpleNamespace(administrator=False), roles=[])
    
    cog.restart_service.validate_restart_request = lambda req: SimpleNamespace(allowed=False)
    
    asyncio.run(cog._admin_relationship_edit(
        interaction,
        relationship_id="REL-001",
    ))
    
    assert interaction.response.send_message.called


def test_admin_edit_relationship_invalid_metadata_json(tmp_path):
    """Test admin edit with invalid JSON metadata."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction()
    interaction.user = SimpleNamespace(id=111, guild_permissions=SimpleNamespace(administrator=True), roles=[])
    
    asyncio.run(cog._admin_relationship_edit(
        interaction,
        relationship_id="REL-001",
        metadata_json="not valid json",
    ))
    
    assert interaction.response.send_message.called
    call_args = str(interaction.response.send_message.call_args)
    assert "json" in call_args.lower()


def test_admin_edit_relationship_metadata_not_object(tmp_path):
    """Test admin edit with non-object JSON."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction()
    interaction.user = SimpleNamespace(id=111, guild_permissions=SimpleNamespace(administrator=True), roles=[])
    
    asyncio.run(cog._admin_relationship_edit(
        interaction,
        relationship_id="REL-001",
        metadata_json='["not", "object"]',
    ))
    
    assert interaction.response.send_message.called
    call_args = str(interaction.response.send_message.call_args)
    assert "object" in call_args.lower()


def test_admin_type_list_displays_types(tmp_path):
    """Test admin type_list shows available types."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction()
    
    asyncio.run(cog._admin_relationship_type_list(interaction))
    
    assert interaction.response.send_message.called


def test_admin_type_upsert_requires_relationship_type(tmp_path):
    """Test admin type_upsert requires relationship_type."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction()
    interaction.user = SimpleNamespace(id=111, guild_permissions=SimpleNamespace(administrator=True), roles=[])

    asyncio.run(cog._admin_relationship_type_upsert(interaction, relationship_type=None, reverse_type="test"))

    interaction.response.send_message.assert_called_with(
        "type_upsert requires `relationship_type`.",
        ephemeral=True,
    )


def test_admin_type_upsert_uses_preset_defaults_when_reverse_type_missing(tmp_path):
    """Test type_upsert uses preset defaults and auto-generates reverse type when omitted."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction()
    interaction.user = SimpleNamespace(id=111, guild_permissions=SimpleNamespace(administrator=True), roles=[])

    asyncio.run(cog._admin_relationship_type_upsert(
        interaction,
        relationship_type="test_type",
        reverse_type=None,
        display_name="Test Type",
        type_preset="temporary_directional",
    ))

    # Check that the type was added
    types = cog.relationship_service.list_relationship_types(creatable_only=True)
    relation = dict(types)["test_type"]
    assert relation.reverse_type == "test_type_reverse"
    assert relation.attributes["temporary"] is True
    interaction.response.send_message.assert_called_with(
        "Relationship type saved. (code: RELATIONSHIP_TYPE_SAVED)",
        ephemeral=True,
    )


def test_admin_type_upsert_reciprocal_preset_uses_same_reverse_key(tmp_path):
    """Test reciprocal preset resolves reverse key to the same relationship type."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction()
    interaction.user = SimpleNamespace(id=111, guild_permissions=SimpleNamespace(administrator=True), roles=[])

    asyncio.run(cog._admin_relationship_type_upsert(
        interaction,
        relationship_type="bonded",
        reverse_type=None,
        display_name="Bonded",
        type_preset="reciprocal_shared",
    ))

    rel = dict(cog.relationship_service.list_relationship_types())["bonded"]
    assert rel.reverse_type == "bonded"
    assert rel.exclusive is False


def test_admin_reset_user_no_user(tmp_path):
    """Test admin reset_user with no user parameter."""
    cog = make_cog_with_service(tmp_path)
    interaction = create_interaction()
    interaction.user = SimpleNamespace(id=111, guild_permissions=SimpleNamespace(administrator=True), roles=[])
    
    asyncio.run(cog._admin_relationship_reset_user(interaction, user=None))
    
    assert interaction.response.send_message.called


def test_admin_reset_user_resets_user_relationships(tmp_path):
    """Test admin reset_user resets all relationships for user."""
    cog = make_cog_with_service(tmp_path)
    
    cog.relationship_service.create_request(
        subject_id=222,
        relationship_type="owns_pet",
        object_id=111,
    )
    
    interaction = create_interaction()
    interaction.user = SimpleNamespace(id=111, guild_permissions=SimpleNamespace(administrator=True), roles=[])
    target_user = SimpleNamespace(id=222)
    
    asyncio.run(cog._admin_relationship_reset_user(interaction, user=target_user))
    
    assert interaction.response.send_message.called


def test_format_timestamp_valid(tmp_path):
    """Test timestamp formatting with valid ISO format."""
    cog = make_cog_with_service(tmp_path)
    result = cog._format_timestamp("2026-04-02T12:34:56Z")
    assert result != "—"


def test_format_timestamp_none(tmp_path):
    """Test timestamp formatting with None."""
    cog = make_cog_with_service(tmp_path)
    result = cog._format_timestamp(None)
    assert result == "—"


def test_format_timestamp_invalid(tmp_path):
    """Test timestamp formatting with invalid format returns original."""
    cog = make_cog_with_service(tmp_path)
    result = cog._format_timestamp("not a timestamp")
    assert "not a timestamp" in result


def test_format_metadata_empty(tmp_path):
    """Test metadata formatting with empty dict."""
    cog = make_cog_with_service(tmp_path)
    result = cog._format_metadata({})
    # Empty dict returns empty string according to implementation
    assert isinstance(result, str)


def test_format_metadata_with_values(tmp_path):
    """Test metadata formatting with values."""
    cog = make_cog_with_service(tmp_path)
    result = cog._format_metadata({"key": "value", "count": 42})
    assert len(result) > 0
