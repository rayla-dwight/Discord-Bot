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


def test_accept_request_for_users_transitions_both_rows(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=100, relationship_type="owns_pet", object_id=200)
    assert create.allowed is True

    accepted = service.accept_request_for_users(initiator_id=100, target_id=200)

    assert accepted.allowed is True
    rows = service.debug_relationships(request_id=create.request_id)
    assert {row.status for row in rows} == {"accepted"}


def test_reject_request_for_users_handles_missing_pending(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    rejected = service.reject_request_for_users(initiator_id=100, target_id=200)

    assert rejected.allowed is False
    assert rejected.reason_code == "PENDING_REQUEST_NOT_FOUND"


def test_accept_request_for_users_requires_unique_pending_request(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    first = service.create_request(subject_id=100, relationship_type="owns_pet", object_id=200)
    second = service.create_request(subject_id=100, relationship_type="significant_other", object_id=200)
    assert first.allowed is True
    assert second.allowed is True

    accepted = service.accept_request_for_users(initiator_id=100, target_id=200)

    assert accepted.allowed is False
    assert accepted.reason_code == "MULTIPLE_PENDING_REQUESTS"


def test_cancel_request_for_users_marks_pending_as_rejected(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=100, relationship_type="owns_pet", object_id=200)
    assert create.allowed is True

    cancelled = service.cancel_request_for_users(initiator_id=100, target_id=200)

    assert cancelled.allowed is True
    assert cancelled.reason_code == "REQUEST_CANCELLED"
    rows = service.debug_relationships(request_id=create.request_id)
    assert {row.status for row in rows} == {"rejected"}


def test_admin_update_request_updates_core_fields_for_pair(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=10, relationship_type="owns_pet", object_id=20)
    assert create.allowed is True

    updated = service.admin_update_request(
        request_id=create.request_id or "",
        subject_id=11,
        object_id=22,
        relationship_type="significant_other",
        status="accepted",
        created_at="2026-01-01T00:00:00+00:00",
        confirmed_at="2026-01-01T01:00:00+00:00",
        metadata={"note": "admin edit"},
    )

    assert updated.allowed is True
    rows = service.debug_relationships(request_id=create.request_id)
    assert len(rows) == 2
    assert {row.subject_id for row in rows} == {11, 22}
    assert {row.object_id for row in rows} == {11, 22}
    assert {row.relationship_type for row in rows} == {"significant_other"}
    assert {row.status for row in rows} == {"accepted"}
    assert {row.created_at for row in rows} == {"2026-01-01T00:00:00+00:00"}
    assert {row.confirmed_at for row in rows} == {"2026-01-01T01:00:00+00:00"}
    assert all(row.metadata["note"] == "admin edit" for row in rows)
