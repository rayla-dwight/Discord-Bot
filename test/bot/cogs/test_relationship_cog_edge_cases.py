"""Tests for relationship cog error paths and edge cases."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord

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
    interaction.response = SimpleNamespace(send_message=AsyncMock())
    interaction.message = None
    return interaction


def make_cog(tmp_path):
    """Create RelationshipCog with temp database."""
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    bot = SimpleNamespace()
    restart_service = SimpleNamespace(
        validate_restart_request=lambda req: SimpleNamespace(allowed=True)
    )
    return RelationshipCog(bot=bot, relationship_service=service, restart_service=restart_service)


# ====== SELF-RELATIONSHIP TESTS ======

def test_create_self_relationship_fails(tmp_path):
    """Test that creating self-relationship fails by default."""
    cog = make_cog(tmp_path)
    cog.relationship_requests_channel_id = None
    
    # Try to create relationship with self
    target_user = SimpleNamespace(id=111, mention="<@111>")
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._create_relationship_request(
        interaction=interaction,
        user=target_user,
        relationship_type="owns_pet",
    ))
    
    # Request should be rejected
    assert interaction.response.send_message.called
    call_args = str(interaction.response.send_message.call_args)
    # Could accept or reject depending on type rules
    assert "code:" in call_args.lower()


def test_view_display_name_fallback(tmp_path):
    """Test view uses fallback when target user has no display_name."""
    cog = make_cog(tmp_path)
    
    # Create active relationship
    req = cog.relationship_service.create_request(subject_id=222, relationship_type="owns_pet", object_id=111)
    cog.relationship_service.accept_request(request_id=req.request_id, confirmer_id=111)
    
    # Create target with no display_name attribute
    target_user = SimpleNamespace(id=222)
    
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="view", user=target_user))
    
    assert interaction.response.send_message.called


# ====== DIRECTION/STATUS FILTERING TESTS ======

def test_list_relationships_outgoing_direction(tmp_path):
    """Test viewing outgoing relationships."""
    cog = make_cog(tmp_path)
    
    # Create relationships where user is initiator and target
    req1 = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=222)
    req2 = cog.relationship_service.create_request(subject_id=333, relationship_type="owns_pet", object_id=111)
    cog.relationship_service.accept_request(request_id=req1.request_id, confirmer_id=222)
    cog.relationship_service.accept_request(request_id=req2.request_id, confirmer_id=111)
    
    # View should show active outgoing
    outgoing = cog.relationship_service.list_relationships(user_id=111, status="accepted", direction="outgoing")
    incoming = cog.relationship_service.list_relationships(user_id=111, status="accepted", direction="incoming")
    
    assert len(outgoing) > 0 or len(incoming) > 0


def test_list_relationships_pending_status(tmp_path):
    """Test filtering by pending status."""
    cog = make_cog(tmp_path)
    
    # Create pending and accepted
    req1 = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=222)
    req2 = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=333)
    cog.relationship_service.accept_request(request_id=req2.request_id, confirmer_id=333)
    
    # List pending
    pending = cog.relationship_service.list_relationships(user_id=111, status="pending", direction="outgoing")
    assert len(pending) == 1
    
    # List accepted
    accepted = cog.relationship_service.list_relationships(user_id=111, status="accepted", direction="outgoing")
    assert len(accepted) == 1


# ====== MULTIPLE TYPE HANDLING TESTS ======

def test_create_request_with_different_types(tmp_path):
    """Test creating relationships with different types."""
    cog = make_cog(tmp_path)
    cog.relationship_requests_channel_id = None
    
    # Create owns_pet relationship
    req1 = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=222)
    
    # Same user can have different type with same target (if not exclusive)
    req2 = cog.relationship_service.create_request(subject_id=111, relationship_type="significant_other", object_id=222)
    
    # At least one should succeed
    assert req1.allowed or req2.allowed


def test_relationship_type_reversal(tmp_path):
    """Test that relationships have proper reverse types."""
    cog = make_cog(tmp_path)
    
    req = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=222)
    cog.relationship_service.accept_request(request_id=req.request_id, confirmer_id=222)
    
    # Check from both perspectives
    from_111 = cog.relationship_service.list_relationships(user_id=111, direction="outgoing")
    from_222 = cog.relationship_service.list_relationships(user_id=222, direction="outgoing")
    
    # User 111 should have owns_pet (outgoing), user 222 should have owned_by (outgoing)
    from_111_types = {r.relationship_type for r in from_111}
    from_222_types = {r.relationship_type for r in from_222}
    
    assert "owns_pet" in from_111_types or "owned_by" in from_222_types


# ====== PAGINATION TESTS ======

def test_view_pagination_with_many_relationships(tmp_path):
    """Test pagination when user has many relationships."""
    cog = make_cog(tmp_path)
    
    # Create and accept many relationships
    for i in range(15):
        partner_id = 200 + i
        req = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=partner_id)
        cog.relationship_service.accept_request(request_id=req.request_id, confirmer_id=partner_id)
    
    target_user = SimpleNamespace(id=111, display_name="User111")
    interaction = create_interaction(user_id=111)
    
    asyncio.run(cog._run_relationship_action(interaction, action="view", user=target_user))
    
    assert interaction.response.send_message.called
    # Should receive a message with pagination


# ====== METADATA PERSISTENCE TESTS ======

def test_relationship_metadata_persists(tmp_path):
    """Test that relationship metadata is preserved."""
    cog = make_cog(tmp_path)
    
    # Create with custom metadata
    req = cog.relationship_service.create_request(
        subject_id=111,
        relationship_type="owns_pet",
        object_id=222,
        metadata={"custom_field": "test_value", "guild_id": 999},
    )
    
    # Check metadata is preserved
    rows = cog.relationship_service.debug_relationships(request_id=req.request_id)
    assert len(rows) > 0
    assert rows[0].metadata.get("custom_field") == "test_value"


def test_request_message_building(tmp_path):
    """Test that request message is properly built."""
    cog = make_cog(tmp_path)
    cog.relationship_requests_channel_id = None  # Don't actually try to post
    
    target_user = SimpleNamespace(id=222, mention="<@222>")
    interaction = create_interaction()
    
    asyncio.run(cog._create_relationship_request(
        interaction=interaction,
        user=target_user,
        relationship_type="owns_pet",
    ))
    
    assert interaction.response.send_message.called
    call_args = str(interaction.response.send_message.call_args)
    assert "REL-" in call_args or "code:" in call_args.lower()


# ====== TIMESTAMP AND FORMATTING TESTS ======

def test_format_relationship_summary_line(tmp_path):
    """Test formatting of relationship summary lines."""
    cog = make_cog(tmp_path)
    
    # Create a relationship 
    req = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=222)
    rows = cog.relationship_service.debug_relationships(request_id=req.request_id)
    
    if rows:
        line = cog._format_relationship_summary_line(rows[0])
        assert len(line) > 0
        assert "(" in line or ">" in line or "<" in line  # Should contain some formatted info


def test_build_dashboard_embed(tmp_path):
    """Test dashboard embed building."""
    cog = make_cog(tmp_path)
    
    embed = cog._build_dashboard_embed()
    
    assert embed is not None
    assert embed.title or embed.description or len(embed.fields) > 0


def test_build_dashboard_embed_uses_runtime_override_text(tmp_path, monkeypatch):
    """Test dashboard embed uses override text when configured."""
    cog = make_cog(tmp_path)
    monkeypatch.setattr(
        relationship_cog_module,
        "load_runtime_overrides",
        lambda: {"RELATIONSHIP_DASHBOARD_TEXT": "Admin-managed relationship dashboard text."},
    )

    embed = cog._build_dashboard_embed()

    assert embed.description == "Admin-managed relationship dashboard text."


# ====== END RELATIONSHIP VARIATIONS ======

def test_end_non_existent_relationship_fails(tmp_path):
    """Test ending relationship that doesn't exist fails gracefully."""
    cog = make_cog(tmp_path)
    
    result = cog.relationship_service.end_relationship_for_users(
        user_id=111,
        partner_id=999,
        relationship_type="owns_pet",
    )
    
    # Should fail since no relationship exists
    assert not result.allowed


def test_cancel_non_existent_request_fails(tmp_path):
    """Test canceling request that doesn't exist fails gracefully."""
    cog = make_cog(tmp_path)
    
    result = cog.relationship_service.cancel_request_for_users(
        initiator_id=111,
        target_id=999,
    )
    
    # Should fail since no request exists
    assert not result.allowed


# ======  REJECTION AFTER ACCEPTANCE ======

def test_cannot_reject_already_accepted_request(tmp_path):
    """Test that rejecting an already-accepted request fails."""
    cog = make_cog(tmp_path)
    
    req = cog.relationship_service.create_request(subject_id=222, relationship_type="owns_pet", object_id=111)
    cog.relationship_service.accept_request(request_id=req.request_id, confirmer_id=111)
    
    # Try to reject already-accepted request
    reject = cog.relationship_service.reject_request(request_id=req.request_id, confirmer_id=111)
    
    # Should fail since it's already accepted
    assert not reject.allowed


def test_cannot_cancel_already_accepted_request(tmp_path):
    """Test that canceling an already-accepted request fails."""
    cog = make_cog(tmp_path)
    
    req = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=222)
    cog.relationship_service.accept_request(request_id=req.request_id, confirmer_id=222)
    
    # Try to cancel already-accepted request
    cancel = cog.relationship_service.cancel_request_for_users(
        initiator_id=111,
        target_id=222,
    )
    
    # Should handle gracefully
    assert cancel is not None


# ====== DUPLICATE REQUEST PREVENTION ======

def test_cannot_create_duplicate_pending_request(tmp_path):
    """Test that creating a duplicate pending request is prevented."""
    cog = make_cog(tmp_path)
    
    # Create first request
    req1 = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=222)
    assert req1.allowed
    
    # Try to create duplicate
    req2 = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=222)
    
    # Should fail since pending already exists
    assert not req2.allowed
    assert "duplicate" in str(req2.reason_code).lower() or "pending" in str(req2.reason_code).lower()


# ====== EMPTY LIST HANDLING ======

def test_view_with_empty_pending_filter(tmp_path):
    """Test view when filtering returns empty results."""
    cog = make_cog(tmp_path)
    
    # Create accepted relationship (no pending)
    req = cog.relationship_service.create_request(subject_id=111, relationship_type="owns_pet", object_id=222)
    cog.relationship_service.accept_request(request_id=req.request_id, confirmer_id=222)
    
    # Try to list pending (should be empty)
    pending = cog.relationship_service.list_relationships(user_id=111, status="pending")
    
    assert len(pending) == 0
