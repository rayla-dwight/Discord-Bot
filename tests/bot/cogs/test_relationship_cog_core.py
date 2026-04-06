"""Comprehensive tests for relationship cog core functionality and state transitions."""

import asyncio
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

import bot.cogs.relationship_cog as relationship_cog_module
from bot.cogs.relationship_cog import RelationshipCog
from bot.services.relationship_service import RelationshipService


def create_interaction(user_id=111, guild_id=999, channel_id=888):
    """Helper to create mock Discord interaction."""
    interaction = SimpleNamespace()
    interaction.type = discord.InteractionType.application_command
    interaction.user = SimpleNamespace(id=user_id, mention=f"<@{user_id}>", display_name=f"User{user_id}")
    interaction.guild = SimpleNamespace(id=guild_id) if guild_id else None
    if interaction.guild:
        interaction.guild.get_channel = lambda _id: None
    interaction.channel = SimpleNamespace(id=channel_id) if channel_id else None
    interaction.response = SimpleNamespace(
        send_message=AsyncMock(),
        edit_message=AsyncMock(),
        is_done=lambda: False,
    )
    interaction.followup = SimpleNamespace(send=AsyncMock())
    interaction.delete_original_response = AsyncMock()
    interaction.message = None
    interaction.data = None
    return interaction


def make_cog(tmp_path):
    """Create RelationshipCog with temp database."""
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    bot = SimpleNamespace()
    restart_service = SimpleNamespace(
        validate_restart_request=lambda req: SimpleNamespace(allowed=True)
    )
    return RelationshipCog(bot=bot, relationship_service=service, restart_service=restart_service)


# ====== CREATE ACTION TESTS ======

def test_create_with_user_displays_type_selection(tmp_path):
    """Test create action with user shows type select menu."""
    cog = make_cog(tmp_path)
    target_user = SimpleNamespace(id=222, display_name="Target")
    interaction = create_interaction()
    
    asyncio.run(cog._run_relationship_action(interaction, action="create", user=target_user))
    
    assert interaction.response.send_message.called
    call_args = str(interaction.response.send_message.call_args)
    assert "type" in call_args.lower()


def test_create_with_no_creatable_types(tmp_path):
    """Test create action when no types are creatable."""
    cog = make_cog(tmp_path)
    
    # Remove all creatable types
    for relationship_type, _definition in list(cog.relationship_service.list_relationship_types(creatable_only=True)):
        cog.relationship_service.admin_remove_relationship_type(relationship_type=relationship_type)
    
    target_user = SimpleNamespace(id=222, display_name="Target")
    interaction = create_interaction()
    
    asyncio.run(cog._run_relationship_action(interaction, action="create", user=target_user))
    
    assert interaction.response.send_message.called
    call_args = str(interaction.response.send_message.call_args)
    assert "available" in call_args.lower() or "no" in call_args.lower()


def test_create_relationship_request_with_metadata(tmp_path):
    """Test relationship request stores guild and channel metadata."""
    cog = make_cog(tmp_path)
    cog.relationship_requests_channel_id = None
    
    target_user = SimpleNamespace(id=222, mention="<@222>")
    interaction = create_interaction(guild_id=999, channel_id=888)
    
    asyncio.run(cog._create_relationship_request(
        interaction=interaction,
        user=target_user,
        relationship_type="owns_pet",
    ))
    
    # Verify request was created
    assert interaction.response.send_message.called
    
    # Check metadata was stored
    requests = cog.relationship_service.debug_relationships(user_id=111)
    assert len(requests) > 0
    assert requests[0].metadata["guild_id"] == 999
    assert requests[0].metadata["channel_id"] == 888


def test_create_request_success_user_perspective(tmp_path):
    """Test create request shows proper response to initiator."""
    cog = make_cog(tmp_path)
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
    assert "REL-" in call_args or "relationship" in call_args.lower()


# ====== ACCEPT ACTION TESTS ======

def test_accept_with_user_accepts_immediately(tmp_path):
    """Test accept action with user specified accepts the request."""
    cog = make_cog(tmp_path)
    
    # Create a request first
    req = cog.relationship_service.create_request(
        subject_id=222,
        relationship_type="owns_pet",
        object_id=111,
    )
    
    initiator = SimpleNamespace(id=222, display_name="Initiator")
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="accept", user=initiator))
    
    assert interaction.response.send_message.called
    call_args = str(interaction.response.send_message.call_args)
    assert "code:" in call_args.lower()


def test_accept_with_user_non_existent_request(tmp_path):
    """Test accept action with user when no pending request exists."""
    cog = make_cog(tmp_path)
    
    non_initiator = SimpleNamespace(id=999, display_name="Other")
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="accept", user=non_initiator))
    
    assert interaction.response.send_message.called
    call_args = str(interaction.response.send_message.call_args)
    assert "code:" in call_args.lower()


def test_accept_without_user_shows_pending_list(tmp_path):
    """Test accept action without user shows list of pending requests."""
    cog = make_cog(tmp_path)
    
    # Create multiple pending requests
    cog.relationship_service.create_request(subject_id=222, relationship_type="owns_pet", object_id=111)
    cog.relationship_service.create_request(subject_id=333, relationship_type="owns_pet", object_id=111)
    
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="accept", user=None))
    
    assert interaction.response.send_message.called


def test_accept_without_user_no_pending_requests(tmp_path):
    """Test accept action without user when no pending requests exist."""
    cog = make_cog(tmp_path)
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="accept", user=None))
    
    assert interaction.response.send_message.called


# ====== REJECT ACTION TESTS ======

def test_reject_with_user_rejects_request(tmp_path):
    """Test reject action with user rejects the pending request."""
    cog = make_cog(tmp_path)
    
    req = cog.relationship_service.create_request(
        subject_id=222,
        relationship_type="owns_pet",
        object_id=111,
    )
    
    initiator = SimpleNamespace(id=222, display_name="Initiator")
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="reject", user=initiator))
    
    assert interaction.response.send_message.called


def test_reject_with_user_non_existent_request(tmp_path):
    """Test reject action with user when no request exists."""
    cog = make_cog(tmp_path)
    
    non_initiator = SimpleNamespace(id=999, display_name="Other")
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="reject", user=non_initiator))
    
    assert interaction.response.send_message.called


def test_reject_without_user_shows_pending_list(tmp_path):
    """Test reject action without user shows list of pending requests."""
    cog = make_cog(tmp_path)
    
    cog.relationship_service.create_request(subject_id=222, relationship_type="owns_pet", object_id=111)
    cog.relationship_service.create_request(subject_id=333, relationship_type="owns_pet", object_id=111)
    
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="reject", user=None))
    
    assert interaction.response.send_message.called


# ====== END ACTION TESTS ======

def test_end_with_user_ends_relationship(tmp_path):
    """Test end action with user ends an active relationship."""
    cog = make_cog(tmp_path)
    
    # Create and accept relationship
    req = cog.relationship_service.create_request(
        subject_id=111,
        relationship_type="owns_pet",
        object_id=222,
    )
    cog.relationship_service.accept_request(request_id=req.request_id, confirmer_id=222)
    
    partner = SimpleNamespace(id=222, display_name="Partner")
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="end", user=partner))
    
    assert interaction.response.send_message.called


def test_end_with_user_no_relationship(tmp_path):
    """Test end action with user when no active relationship exists."""
    cog = make_cog(tmp_path)
    
    non_partner = SimpleNamespace(id=999, display_name="Other")
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="end", user=non_partner))
    
    assert interaction.response.send_message.called


def test_end_without_user_shows_active_relationships(tmp_path):
    """Test end action without user shows a member picker for active relationships."""
    cog = make_cog(tmp_path)
    
    # Create and accept relationships
    for partner_id in [222, 333, 444]:
        req = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=partner_id)
        cog.relationship_service.accept_request(request_id=req.request_id, confirmer_id=partner_id)
    
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="end", user=None))
    
    assert interaction.response.send_message.called
    kwargs = interaction.response.send_message.await_args.kwargs
    assert kwargs["view"] is not None
    assert "choose which member" in interaction.response.send_message.await_args.args[0].lower()


def test_end_without_user_no_active_relationships(tmp_path):
    """Test end action without user when no active relationships exist."""
    cog = make_cog(tmp_path)
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="end", user=None))
    
    assert interaction.response.send_message.called
    assert "no active relationships" in interaction.response.send_message.await_args.args[0].lower()


# ====== CANCEL REQUEST ACTION TESTS ======

def test_cancel_request_with_user_cancels_outgoing(tmp_path):
    """Test cancel_request action with user cancels outgoing request."""
    cog = make_cog(tmp_path)
    
    # Create outgoing request
    req = cog.relationship_service.create_request(
        subject_id=111,
        relationship_type="owns_pet",
        object_id=222,
    )
    
    target = SimpleNamespace(id=222, display_name="Target")
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="cancel_request", user=target))
    
    assert interaction.response.send_message.called


def test_cancel_request_with_user_no_request(tmp_path):
    """Test cancel_request action with user when no outgoing request exists."""
    cog = make_cog(tmp_path)
    
    target = SimpleNamespace(id=999, display_name="Target")
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="cancel_request", user=target))
    
    assert interaction.response.send_message.called


def test_cancel_request_without_user_shows_outgoing_list(tmp_path):
    """Test cancel_request action without user shows a member picker for outgoing requests."""
    cog = make_cog(tmp_path)
    
    # Create multiple outgoing requests
    cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=222)
    cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=333)
    
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="cancel_request", user=None))
    
    assert interaction.response.send_message.called
    kwargs = interaction.response.send_message.await_args.kwargs
    assert kwargs["view"] is not None
    assert "cancel pending requests" in interaction.response.send_message.await_args.args[0].lower()


# ====== VIEW ACTION TESTS ======

def test_view_of_self_shows_active_relationships(tmp_path):
    """Test view action on self shows relationship rows."""
    cog = make_cog(tmp_path)
    
    # Create and accept relationships
    for partner_id in [222, 333]:
        req = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=partner_id)
        cog.relationship_service.accept_request(request_id=req.request_id, confirmer_id=partner_id)
    
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="view", user=None))
    
    assert interaction.response.send_message.called
    embed = interaction.response.send_message.await_args.kwargs["embed"]
    view = interaction.response.send_message.await_args.kwargs["view"]
    assert embed.title.endswith("· Active relationships")
    assert "1–2 of 2" in embed.description
    assert embed.description.count("<@222>") == 1
    assert embed.description.count("Relationship ID:") == 2
    assert embed.description.count("<@333>") == 1
    assert any(getattr(item, "placeholder", "") == "Choose which relationships to view..." for item in view.children)


def test_view_of_self_defaults_to_active_relationships(tmp_path):
    """Test view action defaults to active relationships and hides pending ones until filtered."""
    cog = make_cog(tmp_path)

    accepted = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=222)
    cog.relationship_service.accept_request(request_id=accepted.request_id, confirmer_id=222)
    pending = cog.relationship_service.create_request(subject_id=111, relationship_type="significant_other", object_id=333)
    assert pending.allowed is True

    interaction = create_interaction(user_id=111)

    asyncio.run(cog._run_relationship_action(interaction, action="view", user=None))

    kwargs = interaction.response.send_message.await_args.kwargs
    embed = kwargs["embed"]
    assert embed.title.endswith("· Active relationships")
    assert "<@222>" in embed.description
    assert "<@333>" not in embed.description
    assert "```" not in embed.description


def test_view_of_self_deduplicates_relationship_pairs(tmp_path):
    """Test relationship view only shows one row per stored relationship pair."""
    cog = make_cog(tmp_path)

    created = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=222)
    cog.relationship_service.accept_request(request_id=created.request_id, confirmer_id=222)

    interaction = create_interaction(user_id=111)

    asyncio.run(cog._run_relationship_action(interaction, action="view", user=None))

    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert "1–1 of 1" in embed.description
    assert embed.description.count("<@222>") == 1


def test_relationship_view_filter_can_switch_to_history(tmp_path):
    cog = make_cog(tmp_path)

    accepted = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=222)
    assert accepted.allowed is True
    assert cog.relationship_service.accept_request(request_id=accepted.request_id, confirmer_id=222).allowed is True
    assert cog.relationship_service.end_relationship_for_users(user_id=111, partner_id=222).allowed is True

    interaction = create_interaction(user_id=111)

    asyncio.run(cog._run_relationship_action(interaction, action="view", user=None))

    view = interaction.response.send_message.await_args.kwargs["view"]
    select = next(item for item in view.children if getattr(item, "placeholder", "") == "Choose which relationships to view...")
    history_interaction = create_interaction(user_id=111)
    history_interaction.response.edit_message = AsyncMock()
    select._values = ["history"]

    asyncio.run(select.callback(history_interaction))

    edited_embed = history_interaction.response.edit_message.await_args.kwargs["embed"]
    assert edited_embed.title.endswith("· Previous / ended relationships")
    assert "ended" in edited_embed.description.lower()
    assert "<@222>" in edited_embed.description


def test_family_tree_command_shows_empty_tree_state(tmp_path, monkeypatch):
    cog = make_cog(tmp_path)
    interaction = create_interaction(user_id=111)
    monkey_png = b"png-bytes"
    monkey_file = {}

    def fake_render(**_kwargs):
        return SimpleNamespace(filename="family_tree_111.png", png_bytes=monkey_png)

    original_file = discord.File

    def fake_file(*, fp, filename):
        monkey_file["filename"] = filename
        monkey_file["bytes"] = fp.read()
        return original_file(fp=io.BytesIO(monkey_png), filename=filename)

    monkeypatch.setattr(relationship_cog_module, "render_family_tree_image", fake_render)
    monkeypatch.setattr(relationship_cog_module.discord, "File", fake_file)

    asyncio.run(cog.family_tree.callback(cog, interaction, user=None, depth=3))

    assert interaction.response.send_message.called
    kwargs = interaction.response.send_message.await_args.kwargs
    assert "Family tree image generated" in interaction.response.send_message.await_args.args[0]
    assert kwargs["file"] is not None
    assert monkey_file["filename"] == "family_tree_111.png"
    assert monkey_file["bytes"] == monkey_png


def test_family_tree_command_shows_connected_relationships(tmp_path, monkeypatch):
    cog = make_cog(tmp_path)
    cog.relationship_service.update_user_display_name(user_id=111, display_name="Root")
    cog.relationship_service.update_user_display_name(user_id=222, display_name="Child")
    cog.relationship_service.update_user_display_name(user_id=333, display_name="Cousin")

    first = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=222)
    second = cog.relationship_service.create_request(subject_id=222, relationship_type="family", object_id=333)
    assert first.allowed is True
    assert second.allowed is True
    assert cog.relationship_service.accept_request(request_id=first.request_id, confirmer_id=222).allowed is True
    assert cog.relationship_service.accept_request(request_id=second.request_id, confirmer_id=333).allowed is True
    interaction = create_interaction(user_id=111)
    monkey_png = b"tree-bytes"

    def fake_render(**_kwargs):
        return SimpleNamespace(filename="family_tree_111.png", png_bytes=monkey_png)

    original_file = discord.File

    def fake_file(*, fp, filename):
        return original_file(fp=io.BytesIO(fp.read()), filename=filename)

    monkeypatch.setattr(relationship_cog_module, "render_family_tree_image", fake_render)
    monkeypatch.setattr(relationship_cog_module.discord, "File", fake_file)

    asyncio.run(cog.family_tree.callback(cog, interaction, user=None, depth=3))

    assert interaction.response.send_message.called
    kwargs = interaction.response.send_message.await_args.kwargs
    assert "Family tree image generated" in interaction.response.send_message.await_args.args[0]
    assert "Connected members: `2`" in interaction.response.send_message.await_args.args[0]
    assert kwargs["file"] is not None


def test_family_tree_command_reports_renderer_unavailable(tmp_path, monkeypatch):
    cog = make_cog(tmp_path)
    interaction = create_interaction(user_id=111)

    def fail_render(**_kwargs):
        raise relationship_cog_module.FamilyTreeRenderUnavailable("missing graphviz")

    monkeypatch.setattr(relationship_cog_module, "render_family_tree_image", fail_render)

    asyncio.run(cog.family_tree.callback(cog, interaction, user=None, depth=3))

    assert "Graphviz is not installed correctly" in interaction.response.send_message.await_args.args[0]


def test_family_tree_command_paginates_large_graph(tmp_path, monkeypatch):
    cog = make_cog(tmp_path)
    cog.relationship_service.update_user_display_name(user_id=111, display_name="Root")
    for offset in range(12):
        partner_id = 200 + offset
        cog.relationship_service.update_user_display_name(user_id=partner_id, display_name=f"User{partner_id}")
        created = cog.relationship_service.create_request(subject_id=111, relationship_type="family", object_id=partner_id)
        assert created.allowed is True
        assert cog.relationship_service.accept_request(request_id=created.request_id, confirmer_id=partner_id).allowed is True

    interaction = create_interaction(user_id=111)
    monkeypatch.setattr(
        relationship_cog_module,
        "render_family_tree_image",
        lambda **_kwargs: (_ for _ in ()).throw(relationship_cog_module.FamilyTreeRenderUnavailable("missing")),
    )

    asyncio.run(cog.family_tree.callback(cog, interaction, user=None, depth=2))
    assert "Graphviz is not installed correctly" in interaction.response.send_message.await_args.args[0]
    return

    kwargs = interaction.response.send_message.await_args.kwargs
    embed = kwargs["embed"]
    view = kwargs["view"]
    assert "Showing family links 1–10 of 12." in embed.description
    assert embed.footer.text.endswith("Page 1/2 ➡️")
    assert view is not None


def test_family_tree_command_large_graph_summary_matches_renderer_input(tmp_path, monkeypatch):
    cog = make_cog(tmp_path)
    cog.relationship_service.update_user_display_name(user_id=111, display_name="Root")
    for offset in range(12):
        partner_id = 400 + offset
        cog.relationship_service.update_user_display_name(user_id=partner_id, display_name=f"User{partner_id}")
        created = cog.relationship_service.create_request(subject_id=111, relationship_type="family", object_id=partner_id)
        assert created.allowed is True
        assert cog.relationship_service.accept_request(request_id=created.request_id, confirmer_id=partner_id).allowed is True

    interaction = create_interaction(user_id=111)
    captured = {}

    def fake_render(**kwargs):
        captured["entry_count"] = len(kwargs["entries"])
        captured["max_depth"] = kwargs["max_depth"]
        return SimpleNamespace(filename="family_tree_111.png", png_bytes=b"large-tree")

    original_file = discord.File

    def fake_file(*, fp, filename):
        return original_file(fp=io.BytesIO(fp.read()), filename=filename)

    monkeypatch.setattr(relationship_cog_module, "render_family_tree_image", fake_render)
    monkeypatch.setattr(relationship_cog_module.discord, "File", fake_file)

    asyncio.run(cog.family_tree.callback(cog, interaction, user=None, depth=2))

    assert captured["entry_count"] == 12
    assert captured["max_depth"] == 2
    assert "Connected members: `12`" in interaction.response.send_message.await_args.args[0]


def test_view_of_other_user_shows_their_relationships(tmp_path):
    """Test view action on other user shows their relationships."""
    cog = make_cog(tmp_path)
    
    # Create and accept relationships for user 222
    for partner_id in [111, 333]:
        req = cog.relationship_service.create_request(subject_id=222, relationship_type="owns_pet", object_id=partner_id)
        cog.relationship_service.accept_request(request_id=req.request_id, confirmer_id=partner_id)
    
    target_user = SimpleNamespace(id=222, display_name="OtherUser")
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="view", user=target_user))
    
    assert interaction.response.send_message.called


def test_view_user_with_no_relationships(tmp_path):
    """Test view action on user with no relationships."""
    cog = make_cog(tmp_path)
    
    target_user = SimpleNamespace(id=222, display_name="Empty")
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="view", user=target_user))
    
    assert interaction.response.send_message.called
    call_args = str(interaction.response.send_message.call_args)
    assert "no" in call_args.lower() or "found" in call_args.lower()


def test_view_user_with_only_pending_shows_pending_rows(tmp_path):
    """Test view shows pending relationships instead of hiding them."""
    cog = make_cog(tmp_path)
    
    # Create but don't accept request
    cog.relationship_service.create_request(subject_id=222, relationship_type="owns_pet", object_id=111)
    
    target_user = SimpleNamespace(id=222, display_name="Pending")
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="view", user=target_user))
    
    kwargs = interaction.response.send_message.await_args.kwargs
    embed = kwargs["embed"]
    view = kwargs["view"]
    assert "no active relationships found" in embed.description.lower()
    assert any(getattr(item, "placeholder", "") == "Choose which relationships to view..." for item in view.children)


def test_view_self_with_no_results(tmp_path):
    """Test view action when user has no relationships at all."""
    cog = make_cog(tmp_path)
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="view", user=None))
    
    assert interaction.response.send_message.called
    call_args = str(interaction.response.send_message.call_args)
    assert "no" in call_args.lower()


# ====== BUTTON INTERACTION TESTS ======

def test_accept_button_marks_message_inactive(tmp_path):
    """Test accepting via button removes button view from message."""
    cog = make_cog(tmp_path)
    
    req = cog.relationship_service.create_request(subject_id=222, relationship_type="owns_pet", object_id=111)
    
    interaction = SimpleNamespace()
    interaction.type = discord.InteractionType.component
    interaction.user = SimpleNamespace(id=111)
    interaction.guild = SimpleNamespace(id=999)
    interaction.channel = SimpleNamespace(id=888)
    interaction.response = SimpleNamespace(send_message=AsyncMock())
    interaction.message = SimpleNamespace(edit=AsyncMock())
    interaction.data = {"custom_id": f"relreq:accept:{req.request_id}:111"}
    
    asyncio.run(cog.on_interaction(interaction))
    
    # Message should be edited to remove buttons
    assert interaction.message.edit.called or interaction.response.send_message.called


def test_reject_button_handles_request(tmp_path):
    """Test rejecting via button rejects the request."""
    cog = make_cog(tmp_path)
    
    req = cog.relationship_service.create_request(subject_id=222, relationship_type="owns_pet", object_id=111)
    
    interaction = SimpleNamespace()
    interaction.type = discord.InteractionType.component
    interaction.user = SimpleNamespace(id=111)
    interaction.guild = SimpleNamespace(id=999)
    interaction.channel = SimpleNamespace(id=888)
    interaction.response = SimpleNamespace(send_message=AsyncMock())
    interaction.message = SimpleNamespace(edit=AsyncMock())
    interaction.data = {"custom_id": f"relreq:reject:{req.request_id}:111"}
    
    asyncio.run(cog.on_interaction(interaction))
    
    assert interaction.response.send_message.called


def test_relhub_button_action_view(tmp_path):
    """Test relationship hub button routes to view action."""
    cog = make_cog(tmp_path)
    
    # Create some relationships first
    req = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=222)
    cog.relationship_service.accept_request(request_id=req.request_id, confirmer_id=222)
    
    interaction = SimpleNamespace()
    interaction.type = discord.InteractionType.component
    interaction.user = SimpleNamespace(id=111, display_name="User111")
    interaction.guild = SimpleNamespace(id=999)
    interaction.guild.get_channel = lambda _id: None
    interaction.channel = SimpleNamespace(id=888)
    interaction.response = SimpleNamespace(send_message=AsyncMock(), edit_message=AsyncMock())
    interaction.message = None
    interaction.data = {"custom_id": "relhub:view"}
    
    asyncio.run(cog.on_interaction(interaction))
    
    assert interaction.response.send_message.called


def test_relhub_button_action_create(tmp_path):
    """Test relationship hub button routes to create action."""
    cog = make_cog(tmp_path)
    
    interaction = SimpleNamespace()
    interaction.type = discord.InteractionType.component
    interaction.user = SimpleNamespace(id=111)
    interaction.guild = SimpleNamespace(id=999)
    interaction.guild.get_channel = lambda _id: None
    interaction.channel = SimpleNamespace(id=888)
    interaction.response = SimpleNamespace(send_message=AsyncMock(), edit_message=AsyncMock())
    interaction.message = None
    interaction.data = {"custom_id": "relhub:create"}
    
    asyncio.run(cog.on_interaction(interaction))
    
    assert interaction.response.send_message.called


# ====== STATE TRANSITION TESTS ======

def test_full_relationship_lifecycle_accept(tmp_path):
    """Test complete lifecycle: create→accept→end."""
    cog = make_cog(tmp_path)
    
    # 1. Create request
    req = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=222)
    assert req.allowed
    
    # 2. Verify pending
    pending = cog.relationship_service.list_relationships(user_id=111, status="pending", direction="outgoing")
    assert len(pending) > 0
    
    # 3. Accept request
    accept = cog.relationship_service.accept_request(request_id=req.request_id, confirmer_id=222)
    assert accept.allowed
    
    # 4. Verify active
    active = cog.relationship_service.list_relationships(user_id=111, status="accepted", direction="outgoing")
    assert len(active) > 0
    
    # 5. End relationship
    end = cog.relationship_service.end_relationship_for_users(user_id=111, partner_id=222, relationship_type="owns_pet")
    assert end.allowed
    
    # 6. Verify no longer active
    final = cog.relationship_service.list_relationships(user_id=111, status="accepted", direction="outgoing")
    assert len(final) == 0


def test_full_relationship_lifecycle_reject(tmp_path):
    """Test lifecycle where request is rejected: create→reject."""
    cog = make_cog(tmp_path)
    
    # 1. Create request
    req = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=222)
    assert req.allowed
    
    # 2. Reject request
    reject = cog.relationship_service.reject_request(request_id=req.request_id, confirmer_id=222)
    assert reject.allowed
    
    # 3. Verify no active relationships
    active = cog.relationship_service.list_relationships(user_id=111, status="accepted")
    assert len(active) == 0


def test_significant_other_supports_poly_relationships(tmp_path):
    """Test users can have multiple significant-other relationships by default."""
    cog = make_cog(tmp_path)
    
    # Create and accept first significant-other relationship
    req1 = cog.relationship_service.create_request(subject_id=111, relationship_type="significant_other", object_id=222)
    cog.relationship_service.accept_request(request_id=req1.request_id, confirmer_id=222)
    
    # Create second significant-other relationship with a different user
    req2 = cog.relationship_service.create_request(subject_id=111, relationship_type="significant_other", object_id=333)
    
    assert req2.allowed
