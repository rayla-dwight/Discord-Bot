"""End-to-end tests for complete relationship lifecycle flows."""

import asyncio
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord

from bot.cogs.relationship_cog import RelationshipCog
from bot.services.relationship_service import RelationshipService


def create_interaction(user_id=111, guild_id=999, channel_id=888, updates_channel_id=777):
    """Helper to create mock Discord interaction with updates channel."""
    interaction = SimpleNamespace()
    interaction.type = discord.InteractionType.application_command
    interaction.user = SimpleNamespace(id=user_id, mention=f"<@{user_id}>", display_name=f"User{user_id}", roles=[])
    interaction.guild = SimpleNamespace(id=guild_id) if guild_id else None
    if interaction.guild:
        # Mock the get_channel method to return a channel for updates
        updates_channel = SimpleNamespace(
            send=AsyncMock(),
            id=updates_channel_id,
        )
        interaction.guild.get_channel = lambda ch_id: updates_channel if ch_id == updates_channel_id else None
    interaction.channel = SimpleNamespace(id=channel_id) if channel_id else None
    interaction.response = SimpleNamespace(
        send_message=AsyncMock(),
        edit_message=AsyncMock(),
    )
    interaction.message = None
    interaction.data = None
    return interaction


def make_cog(tmp_path, updates_channel_id=777):
    """Create RelationshipCog with temp database and configured channels."""
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    # Create mock settings with role requirements (None = no restrictions)
    settings = SimpleNamespace(
        relationship_required_roles_create=None,
        relationship_required_roles_accept=None,
        relationship_required_roles_end=None,
    )
    bot = SimpleNamespace(
        relationship_updates_channel_id=updates_channel_id,
        settings=settings
    )
    restart_service = SimpleNamespace(
        validate_restart_request=lambda req: SimpleNamespace(allowed=True)
    )
    cog = RelationshipCog(bot=bot, relationship_service=service, restart_service=restart_service)
    cog.relationship_updates_channel_id = updates_channel_id
    return cog


# ====== END-TO-END LIFECYCLE TESTS ======

def test_full_adoption_lifecycle(tmp_path):
    """Test complete adoption flow: create -> accept -> view -> end."""
    cog = make_cog(tmp_path)
    user1_id = 111
    user2_id = 222
    user1_interaction = create_interaction(user_id=user1_id)
    user2_interaction = create_interaction(user_id=user2_id)

    # Step 1: User 1 creates a pet adoption request for User 2
    user2_obj = SimpleNamespace(id=user2_id, display_name="User222")
    asyncio.run(cog._create_relationship_request(
        interaction=user1_interaction,
        user=user2_obj,
        relationship_type="owns_pet",
    ))

    # Verify request was created
    assert user1_interaction.response.send_message.called
    
    # Get the request ID from service
    requests = cog.relationship_service.list_relationships(
        user_id=user1_id,
        status="pending",
        direction="outgoing",
    )
    assert len(requests) > 0
    request_id = requests[0].metadata.get("request_id")
    assert request_id is not None

    # Step 2: User 2 accepts the request
    user2_interaction.response.send_message.reset_mock()
    asyncio.run(cog._run_relationship_action(
        user2_interaction,
        action="accept",
        user=SimpleNamespace(id=user1_id, display_name="User111"),
    ))

    # Verify acceptance was confirmed
    assert user2_interaction.response.send_message.called

    # Step 3: Both users view their relationships
    user1_interaction.response.send_message.reset_mock()
    asyncio.run(cog._run_relationship_action(user1_interaction, action="view", user=None))
    
    # Verify active relationship is visible
    assert user1_interaction.response.send_message.called

    # Step 4: Verify relationship is now accepted
    active_rels = cog.relationship_service.list_relationships(
        user_id=user1_id,
        status="accepted",
        direction="all",
    )
    assert len(active_rels) > 0
    assert active_rels[0].status == "accepted"

    # Step 5: User 1 ends the relationship
    user1_interaction.response.send_message.reset_mock()
    asyncio.run(cog._run_relationship_action(
        user1_interaction,
        action="end",
        user=SimpleNamespace(id=user2_id, display_name="User222"),
    ))

    # Verify end was confirmed
    assert user1_interaction.response.send_message.called
    
    # Step 6: Verify relationship is now ended
    ended_rels = cog.relationship_service.list_relationships(
        user_id=user1_id,
        status="accepted",
        direction="all",
    )
    assert len(ended_rels) == 0  # Should have no active relationships


def test_request_rejection_flow(tmp_path):
    """Test rejection flow: create -> reject."""
    cog = make_cog(tmp_path)
    user1_id = 111
    user2_id = 222
    user1_interaction = create_interaction(user_id=user1_id)
    user2_interaction = create_interaction(user_id=user2_id)

    # User 1 creates a request
    user2_obj = SimpleNamespace(id=user2_id, display_name="User222")
    asyncio.run(cog._create_relationship_request(
        interaction=user1_interaction,
        user=user2_obj,
        relationship_type="significant_other",
    ))

    # Verify pending request exists
    pending = cog.relationship_service.list_relationships(
        user_id=user2_id,
        status="pending",
        direction="incoming",
    )
    assert len(pending) > 0

    # User 2 rejects the request
    user2_interaction.response.send_message.reset_mock()
    asyncio.run(cog._run_relationship_action(
        user2_interaction,
        action="reject",
        user=SimpleNamespace(id=user1_id, display_name="User111"),
    ))

    # Verify rejection was confirmed
    assert user2_interaction.response.send_message.called

    # Verify relationship status changed to rejected
    all_rels = cog.relationship_service.list_relationships(
        user_id=user2_id,
        status="rejected",
        direction="incoming",
    )
    assert any(r.status == "rejected" for r in all_rels)


def test_request_cancellation_flow(tmp_path):
    """Test cancellation flow: create -> cancel before acceptance."""
    cog = make_cog(tmp_path)
    user1_id = 111
    user2_id = 222
    user1_interaction = create_interaction(user_id=user1_id)

    # User 1 creates a request
    user2_obj = SimpleNamespace(id=user2_id, display_name="User222")
    asyncio.run(cog._create_relationship_request(
        interaction=user1_interaction,
        user=user2_obj,
        relationship_type="owns_pet",
    ))

    # Verify pending request exists
    pending_before = cog.relationship_service.list_relationships(
        user_id=user1_id,
        status="pending",
        direction="outgoing",
    )
    assert len(pending_before) > 0

    # User 1 cancels their own request
    user1_interaction.response.send_message.reset_mock()
    asyncio.run(cog._run_relationship_action(
        user1_interaction,
        action="cancel_request",
        user=SimpleNamespace(id=user2_id, display_name="User222"),
    ))

    # Verify cancellation was confirmed
    assert user1_interaction.response.send_message.called


def test_multiple_relationships(tmp_path):
    """Test user can have multiple relationships."""
    cog = make_cog(tmp_path)
    user1_id = 111
    user2_id = 222
    user3_id = 333
    user1_interaction = create_interaction(user_id=user1_id)

    # Create first relationship
    user2_obj = SimpleNamespace(id=user2_id, display_name="User222")
    asyncio.run(cog._create_relationship_request(
        interaction=user1_interaction,
        user=user2_obj,
        relationship_type="owns_pet",
    ))

    # Accept first relationship
    request_id_1 = cog.relationship_service.list_relationships(
        user_id=user1_id,
        status="pending",
    )[0].metadata.get("request_id")
    cog.relationship_service.accept_request(
        request_id=request_id_1,
        confirmer_id=user2_id,
    )

    # Create second relationship
    user1_interaction.response.send_message.reset_mock()
    user3_obj = SimpleNamespace(id=user3_id, display_name="User333")
    asyncio.run(cog._create_relationship_request(
        interaction=user1_interaction,
        user=user3_obj,
        relationship_type="significant_other",
    ))

    # Accept second relationship
    request_id_2 = cog.relationship_service.list_relationships(
        user_id=user1_id,
        status="pending",
    )[0].metadata.get("request_id")
    cog.relationship_service.accept_request(
        request_id=request_id_2,
        confirmer_id=user3_id,
    )

    # View all relationships
    user1_interaction.response.send_message.reset_mock()
    asyncio.run(cog._run_relationship_action(user1_interaction, action="view", user=None))

    # Verify user has 2 active relationships (both directions count)
    active = cog.relationship_service.list_relationships(
        user_id=user1_id,
        status="accepted",
    )
    assert len(active) >= 2

    # Verify view call was made
    assert user1_interaction.response.send_message.called


def test_announcement_generation(tmp_path):
    """Test that celebratory announcements are generated correctly."""
    cog = make_cog(tmp_path)

    # Test pet adoption announcement
    title, desc, color = cog._generate_creation_announcement(111, 222, "owns_pet")
    assert "adoption" in title.lower() or "paw" in title
    assert "111" in desc or "222" in desc

    # Test partnership announcement
    title, desc, color = cog._generate_creation_announcement(111, 222, "significant_other")
    assert "partner" in title.lower() or "partnership" in title.lower()

    # Test generic announcement
    title, desc, color = cog._generate_creation_announcement(111, 222, "other_type")
    assert "relationship" in title.lower()

    # Test ended announcement
    title, desc, color = cog._generate_ending_announcement(111, 222, "owns_pet")
    assert "update" in title.lower() or "💔" in title
