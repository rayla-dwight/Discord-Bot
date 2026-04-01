from bot.services.relationship_service import RelationshipService


def test_create_request_creates_forward_and_reverse_rows(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    decision = service.create_request(subject_id=10, relationship_type="owns_pet", object_id=20)

    assert decision.allowed is True
    rows = service.debug_relationships(request_id=decision.request_id)
    assert len(rows) == 2
    assert {row.relationship_type for row in rows} == {"owns_pet", "owned_by"}
    assert {row.status for row in rows} == {"pending"}


def test_accept_request_transitions_both_rows(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=100, relationship_type="owns_pet", object_id=200)

    accepted = service.accept_request(request_id=create.request_id or "", confirmer_id=200)

    assert accepted.allowed is True
    rows = service.debug_relationships(request_id=create.request_id)
    assert {row.status for row in rows} == {"accepted"}
    assert all(row.confirmed_at is not None for row in rows)


def test_reject_request_transitions_both_rows(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=100, relationship_type="owns_pet", object_id=200)

    rejected = service.reject_request(request_id=create.request_id or "", confirmer_id=200)

    assert rejected.allowed is True
    rows = service.debug_relationships(request_id=create.request_id)
    assert {row.status for row in rows} == {"rejected"}


def test_duplicate_request_blocked(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    first = service.create_request(subject_id=1, relationship_type="owns_pet", object_id=2)
    second = service.create_request(subject_id=1, relationship_type="owns_pet", object_id=2)

    assert first.allowed is True
    assert second.allowed is False
    assert second.reason_code == "DUPLICATE_RELATIONSHIP"


def test_exclusive_relationship_conflict(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    first = service.create_request(subject_id=1, relationship_type="significant_other", object_id=2)
    assert first.allowed is True
    assert service.accept_request(request_id=first.request_id or "", confirmer_id=2).allowed is True

    second = service.create_request(subject_id=1, relationship_type="significant_other", object_id=3)
    assert second.allowed is False
    assert second.reason_code == "EXCLUSIVE_CONFLICT"
