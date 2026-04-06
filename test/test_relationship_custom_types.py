import pytest

from bot.services.relationship_service import RelationshipService


def test_create_custom_relationship_type_allows_new_relationships(tmp_path):
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    
    # Create a custom relationship type
    saved = service.admin_upsert_relationship_type(
        relationship_type="mentor_of",
        reverse_type="mentee_of",
        display_name="Mentor/Mentee",
        creatable=True,
        exclusive=False,
        allow_self=False,
        config={"active": True, "formal": True, "visible_in_view": True},
    )
    
    assert saved.allowed is True
    assert saved.reason_code == "RELATIONSHIP_TYPE_SAVED"
    
    # Create a relationship using the custom type
    created = service.create_request(subject_id=100, relationship_type="mentor_of", object_id=200)
    assert created.allowed is True
    assert created.request_id is not None
    
    # Verify both edges exist with typed config plus legacy compatibility metadata
    rows = service.debug_relationships(request_id=created.request_id)
    assert len(rows) == 2
    assert {row.relationship_type for row in rows} == {"mentor_of", "mentee_of"}
    assert all(row.metadata["type_config"]["formal"] is True for row in rows)
    assert all(row.metadata["attributes"]["formal"] is True for row in rows)


def test_custom_type_with_exclusive_constraint(tmp_path):
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    
    # Add exclusive custom type
    service.admin_upsert_relationship_type(
        relationship_type="band_of",
        reverse_type="bandmate_of",
        display_name="Band",
        creatable=True,
        exclusive=True,
    )
    
    # Create first band relationship (accepted)
    first = service.create_request(subject_id=1, relationship_type="band_of", object_id=2)
    assert first.allowed is True
    service.accept_request(request_id=first.request_id or "", confirmer_id=2)
    
    # Attempt to create second band relationship (should fail due to exclusivity)
    second = service.create_request(subject_id=1, relationship_type="band_of", object_id=3)
    assert second.allowed is False
    assert second.reason_code == "EXCLUSIVE_CONFLICT"


def test_custom_type_with_self_relationship_allowed(tmp_path):
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    
    # Add type that allows self-relationships
    service.admin_upsert_relationship_type(
        relationship_type="related_to",
        reverse_type="related_to",
        display_name="Related",
        creatable=True,
        allow_self=True,
    )
    
    # Create self-relationship
    created = service.create_request(subject_id=100, relationship_type="related_to", object_id=100)
    assert created.allowed is True
    rows = service.debug_relationships(request_id=created.request_id)
    assert len(rows) == 2


def test_update_custom_type_config(tmp_path):
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    
    # Create custom type with initial config
    service.admin_upsert_relationship_type(
        relationship_type="sponsor_of",
        reverse_type="sponsored_by",
        config={"paid": False, "active": True, "visible_in_view": True},
    )
    
    # Upsert same type with updated config
    updated = service.admin_upsert_relationship_type(
        relationship_type="sponsor_of",
        reverse_type="sponsored_by",
        config={"paid": True, "active": False, "visible_in_view": False},
    )
    
    assert updated.allowed is True
    rel_def = dict(service.list_relationship_types())["sponsor_of"]
    assert rel_def.config.active is False
    assert rel_def.config.visible_in_view is False
    assert rel_def.config.extra_flags["paid"] is True
    assert rel_def.attributes["paid"] is True
    assert rel_def.attributes["active"] is False


def test_custom_type_display_name_in_listing(tmp_path):
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    
    service.admin_upsert_relationship_type(
        relationship_type="coach_of",
        reverse_type="coached_by",
        display_name="Coach/Athlete",
    )
    
    assert service.get_relationship_display_name("coach_of") == "Coach/Athlete"
    assert service.get_relationship_display_name("coached_by") == "coached_by"  # No explicit display name


def test_list_relationship_types_includes_custom_types(tmp_path):
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    
    # Should have default types
    defaults = dict(service.list_relationship_types())
    assert "owns_pet" in defaults
    assert "significant_other" in defaults
    assert "exclusive_significant_other" in defaults
    assert defaults["exclusive_significant_other"].exclusive is True
    assert "family" in defaults
    
    # Add custom type
    service.admin_upsert_relationship_type(
        relationship_type="friend_of",
        reverse_type="friend_of",
        creatable=True,
    )
    
    all_types = dict(service.list_relationship_types())
    assert "friend_of" in all_types


def test_list_creatable_types_filters_correctly(tmp_path):
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    
    creatable_only = service.list_relationship_types(creatable_only=True)
    creatable_names = {name for name, _ in creatable_only}
    
    # "owns_pet" is creatable, "owned_by" is not
    assert "owns_pet" in creatable_names
    assert "owned_by" not in creatable_names


def test_remove_custom_type_prevents_new_requests(tmp_path):
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    
    # Add custom type
    service.admin_upsert_relationship_type(
        relationship_type="ally_of",
        reverse_type="ally_of",
        creatable=True,
    )
    
    # Verify it works
    created = service.create_request(subject_id=1, relationship_type="ally_of", object_id=2)
    assert created.allowed is True
    
    # Remove the type
    removed = service.admin_remove_relationship_type(relationship_type="ally_of")
    assert removed.allowed is True
    
    # Attempt to create new relationship should fail
    rejected = service.create_request(subject_id=3, relationship_type="ally_of", object_id=4)
    assert rejected.allowed is False
    assert rejected.reason_code == "UNKNOWN_RELATIONSHIP_TYPE"


def test_comprehensive_relationship_lifecycle_with_custom_type(tmp_path):
    """Test full lifecycle: create custom type, build relationships, manage them"""
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    
    # 1. Create custom relationship type
    service.admin_upsert_relationship_type(
        relationship_type="assistant_of",
        reverse_type="has_assistant",
        display_name="Assistant",
        creatable=True,
        config={"salaried": False, "part_time": True, "active": True},
    )
    
    # 2. Create request
    req1 = service.create_request(subject_id=10, relationship_type="assistant_of", object_id=20)
    assert req1.allowed is True
    
    # 3. Verify pending state
    pending = service.list_relationships(user_id=10, status="pending", direction="outgoing")
    assert len(pending) == 1
    assert pending[0].relationship_type == "assistant_of"
    
    # 4. Accept request
    accepted = service.accept_request(request_id=req1.request_id or "", confirmer_id=20)
    assert accepted.allowed is True
    
    # 5. Verify accepted state
    active = service.list_relationships(user_id=10, status="accepted", direction="outgoing")
    assert len(active) == 1
    assert active[0].confirmed_at is not None
    
    # 6. Create another relationship
    req2 = service.create_request(subject_id=10, relationship_type="assistant_of", object_id=30)
    assert req2.allowed is True
    
    # 7. End first relationship
    ended = service.end_relationship_for_users(user_id=10, partner_id=20, relationship_type="assistant_of")
    assert ended.allowed is True
    
    # 8. Verify first is now rejected, second is still pending
    final_list_10 = service.list_relationships(user_id=10)
    assert len(final_list_10) == 4  # 2 for first rel (forward+reverse), 2 for second
