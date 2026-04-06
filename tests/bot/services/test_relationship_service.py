import sqlite3
from datetime import datetime, timedelta, timezone

from bot.services.relationship_service import RelationshipService


def test_create_request_creates_forward_and_reverse_rows(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    decision = service.create_request(subject_id=10, relationship_type="owns_pet", object_id=20)

    assert decision.allowed is True
    assert decision.request_id is not None
    assert decision.request_id.startswith("REL-")
    rows = service.debug_relationships(request_id=decision.request_id)
    assert len(rows) == 2
    assert {row.relationship_type for row in rows} == {"owns_pet", "owned_by"}
    assert {row.status for row in rows} == {"pending"}
    assert {row.request_id for row in rows} == {decision.request_id}
    assert {row.initiator_id for row in rows} == {10}
    assert all(
        row.metadata["type_config"]
        == {
            "temporary": False,
            "active": True,
            "visible_in_view": True,
            "announce_on_create": True,
            "announce_on_end": True,
        }
        for row in rows
    )
    assert all(row.metadata["attributes"] == {"temporary": False, "active": True} for row in rows)


def test_initialize_backfills_lifecycle_status_from_legacy_status(tmp_path) -> None:
    db_path = tmp_path / "relationships.sqlite3"
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """
            CREATE TABLE relationships (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER NOT NULL,
                relationship_type TEXT NOT NULL,
                object_id INTEGER NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending','accepted','rejected')),
                created_at TEXT NOT NULL,
                confirmed_at TEXT,
                expires_at TEXT,
                metadata TEXT
            )
            """
        )
        conn.execute(
            """
            INSERT INTO relationships
            (subject_id, relationship_type, object_id, status, created_at, confirmed_at, expires_at, metadata)
            VALUES (1, 'owns_pet', 2, 'rejected', '2026-01-01T00:00:00+00:00', NULL, NULL, '{}')
            """
        )
        conn.commit()

    service = RelationshipService(db_path=str(db_path))

    rows = service.debug_relationships(user_id=1)
    assert len(rows) == 1
    assert rows[0].status == "rejected"

    with service._connect() as conn:
        reloaded = conn.execute("SELECT lifecycle_status FROM relationships WHERE id = 1").fetchone()
    assert reloaded["lifecycle_status"] == "rejected"


def test_accept_request_transitions_both_rows(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=100, relationship_type="owns_pet", object_id=200)

    accepted = service.accept_request(request_id=create.request_id or "", confirmer_id=200)

    assert accepted.allowed is True
    rows = service.debug_relationships(request_id=create.request_id)
    assert {row.status for row in rows} == {"accepted"}
    assert all(row.confirmed_at is not None for row in rows)
    assert all(row.confirmed_by_user_id == 200 for row in rows)


def test_reject_request_transitions_both_rows(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=100, relationship_type="owns_pet", object_id=200)

    rejected = service.reject_request(request_id=create.request_id or "", confirmer_id=200)

    assert rejected.allowed is True
    rows = service.debug_relationships(request_id=create.request_id)
    assert {row.status for row in rows} == {"rejected"}
    assert all(row.rejected_at is not None for row in rows)
    assert all(row.rejected_by_user_id == 200 for row in rows)


def test_duplicate_request_blocked(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    first = service.create_request(subject_id=1, relationship_type="owns_pet", object_id=2)
    second = service.create_request(subject_id=1, relationship_type="owns_pet", object_id=2)

    assert first.allowed is True
    assert second.allowed is False
    assert second.reason_code == "DUPLICATE_RELATIONSHIP"


def test_significant_other_allows_multiple_partners_by_default(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    first = service.create_request(subject_id=1, relationship_type="significant_other", object_id=2)
    assert first.allowed is True
    assert service.accept_request(request_id=first.request_id or "", confirmer_id=2).allowed is True

    second = service.create_request(subject_id=1, relationship_type="significant_other", object_id=3)
    assert second.allowed is True


def test_exclusive_significant_other_blocks_second_partner(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    first = service.create_request(subject_id=1, relationship_type="exclusive_significant_other", object_id=2)
    assert first.allowed is True
    assert service.accept_request(request_id=first.request_id or "", confirmer_id=2).allowed is True

    second = service.create_request(subject_id=1, relationship_type="exclusive_significant_other", object_id=3)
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


def test_cancel_request_for_users_marks_pending_as_cancelled(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=100, relationship_type="owns_pet", object_id=200)
    assert create.allowed is True

    cancelled = service.cancel_request_for_users(initiator_id=100, target_id=200)

    assert cancelled.allowed is True
    assert cancelled.reason_code == "REQUEST_CANCELLED"
    rows = service.debug_relationships(request_id=create.request_id)
    assert {row.status for row in rows} == {"cancelled"}


def test_cancel_request_for_users_preserves_request_id_and_clears_confirmation(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=100, relationship_type="owns_pet", object_id=200)

    cancelled = service.cancel_request_for_users(initiator_id=100, target_id=200)

    assert cancelled.allowed is True
    assert cancelled.request_id == create.request_id
    rows = service.debug_relationships(request_id=create.request_id)
    assert all(row.confirmed_at is None for row in rows)
    assert all(row.request_id == create.request_id for row in rows)
    assert all(row.initiator_id == 100 for row in rows)
    assert all(row.cancelled_at is not None for row in rows)
    assert all(row.cancelled_by_user_id == 100 for row in rows)
    assert all(row.metadata["request_id"] == create.request_id for row in rows)
    assert all(row.metadata["initiator_id"] == 100 for row in rows)


def test_cancel_request_for_users_cancels_all_pending_pairs_for_target(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    first = service.create_request(subject_id=100, relationship_type="owns_pet", object_id=200)
    second = service.create_request(subject_id=100, relationship_type="significant_other", object_id=200)
    assert first.allowed is True
    assert second.allowed is True

    cancelled = service.cancel_request_for_users(initiator_id=100, target_id=200)

    assert cancelled.allowed is True
    assert cancelled.reason_code == "REQUESTS_CANCELLED"
    assert cancelled.request_id is None
    first_rows = service.debug_relationships(request_id=first.request_id)
    second_rows = service.debug_relationships(request_id=second.request_id)
    assert {row.status for row in first_rows} == {"cancelled"}
    assert {row.status for row in second_rows} == {"cancelled"}


def test_get_pending_request_id_for_users_returns_request_id(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=100, relationship_type="owns_pet", object_id=200)
    assert create.allowed is True

    result = service.get_pending_request_id_for_users(initiator_id=100, target_id=200)

    assert result.allowed is True
    assert result.reason_code == "REQUEST_FOUND"
    assert result.request_id == create.request_id


def test_end_relationship_for_users_marks_accepted_as_ended(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=100, relationship_type="owns_pet", object_id=200)
    assert create.allowed is True
    assert service.accept_request(request_id=create.request_id or "", confirmer_id=200).allowed is True

    ended = service.end_relationship_for_users(user_id=100, partner_id=200)

    assert ended.allowed is True
    assert ended.reason_code == "RELATIONSHIP_ENDED"
    rows = service.debug_relationships(request_id=create.request_id)
    assert {row.status for row in rows} == {"ended"}


def test_end_relationship_for_users_clears_confirmation_but_keeps_request_identity(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=100, relationship_type="owns_pet", object_id=200)
    assert service.accept_request(request_id=create.request_id or "", confirmer_id=200).allowed is True

    ended = service.end_relationship_for_users(user_id=100, partner_id=200)

    assert ended.allowed is True
    assert ended.request_id == create.request_id
    rows = service.debug_relationships(request_id=create.request_id)
    assert all(row.confirmed_at is None for row in rows)
    assert all(row.request_id == create.request_id for row in rows)
    assert all(row.initiator_id == 100 for row in rows)
    assert all(row.ended_at is not None for row in rows)
    assert all(row.ended_by_user_id == 100 for row in rows)
    assert all(row.metadata["request_id"] == create.request_id for row in rows)
    assert all(row.metadata["initiator_id"] == 100 for row in rows)


def test_end_relationship_for_users_requires_active_relationship(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    ended = service.end_relationship_for_users(user_id=100, partner_id=200)

    assert ended.allowed is False
    assert ended.reason_code == "ACTIVE_RELATIONSHIP_NOT_FOUND"


def test_end_relationship_for_users_can_disambiguate_by_relationship_type(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    owns_pet = service.create_request(subject_id=100, relationship_type="owns_pet", object_id=200)
    significant = service.create_request(subject_id=100, relationship_type="significant_other", object_id=200)
    assert owns_pet.allowed is True
    assert significant.allowed is True
    assert service.accept_request(request_id=owns_pet.request_id or "", confirmer_id=200).allowed is True
    assert service.accept_request(request_id=significant.request_id or "", confirmer_id=200).allowed is True

    ambiguous = service.end_relationship_for_users(user_id=100, partner_id=200)
    assert ambiguous.allowed is False
    assert ambiguous.reason_code == "MULTIPLE_ACTIVE_RELATIONSHIPS"

    ended = service.end_relationship_for_users(user_id=100, partner_id=200, relationship_type="owns_pet")
    assert ended.allowed is True
    assert ended.request_id == owns_pet.request_id


def test_end_all_relationships_for_user_marks_all_active_as_ended(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    a = service.create_request(subject_id=100, relationship_type="owns_pet", object_id=200)
    b = service.create_request(subject_id=100, relationship_type="significant_other", object_id=300)
    assert service.accept_request(request_id=a.request_id or "", confirmer_id=200).allowed is True
    assert service.accept_request(request_id=b.request_id or "", confirmer_id=300).allowed is True

    result = service.end_all_relationships_for_user(user_id=100)
    assert result.ended_pairs == 2
    rows_a = service.debug_relationships(request_id=a.request_id)
    rows_b = service.debug_relationships(request_id=b.request_id)
    assert {row.status for row in rows_a} == {"ended"}
    assert {row.status for row in rows_b} == {"ended"}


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


def test_admin_update_request_rewrites_initiator_to_new_subject_and_preserves_request_id(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=10, relationship_type="owns_pet", object_id=20)

    updated = service.admin_update_request(
        request_id=create.request_id or "",
        subject_id=11,
        object_id=22,
        metadata={"note": "admin edit"},
    )

    assert updated.allowed is True
    rows = service.debug_relationships(request_id=create.request_id)
    assert len(rows) == 2
    assert all(row.request_id == create.request_id for row in rows)
    assert all(row.initiator_id == 11 for row in rows)
    assert all(row.metadata["request_id"] == create.request_id for row in rows)
    assert all(row.metadata["initiator_id"] == 11 for row in rows)


def test_initialize_backfills_request_identity_columns_from_metadata(tmp_path) -> None:
    db_path = tmp_path / "relationships.sqlite3"
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """
            CREATE TABLE relationships (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER NOT NULL,
                relationship_type TEXT NOT NULL,
                object_id INTEGER NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending','accepted','rejected')),
                created_at TEXT NOT NULL,
                confirmed_at TEXT,
                expires_at TEXT,
                metadata TEXT
            )
            """
        )
        metadata = (
            '{"request_id": "REL-000123", "initiator_id": 42, '
            '"type_config": {"temporary": false, "active": true, "visible_in_view": true, '
            '"announce_on_create": true, "announce_on_end": true}, '
            '"attributes": {"temporary": false, "active": true}}'
        )
        conn.execute(
            """
            INSERT INTO relationships
            (subject_id, relationship_type, object_id, status, created_at, confirmed_at, expires_at, metadata)
            VALUES (42, 'owns_pet', 99, 'pending', '2026-01-01T00:00:00+00:00', NULL, NULL, ?)
            """,
            (metadata,),
        )
        conn.commit()

    service = RelationshipService(db_path=str(db_path))

    rows = service.debug_relationships(request_id="REL-000123")
    assert len(rows) == 1
    assert rows[0].request_id == "REL-000123"
    assert rows[0].initiator_id == 42
    assert rows[0].metadata["request_id"] == "REL-000123"
    assert rows[0].metadata["initiator_id"] == 42

    with service._connect() as conn:
        reloaded = conn.execute(
            "SELECT request_id, initiator_id FROM relationships WHERE id = 1"
        ).fetchone()
    assert reloaded["request_id"] == "REL-000123"
    assert reloaded["initiator_id"] == 42


def test_create_request_rejects_unknown_relationship_type(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    decision = service.create_request(subject_id=1, relationship_type="not_real", object_id=2)

    assert decision.allowed is False
    assert decision.reason_code == "UNKNOWN_RELATIONSHIP_TYPE"


def test_create_request_rejects_non_creatable_direction(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    decision = service.create_request(subject_id=1, relationship_type="owned_by", object_id=2)

    assert decision.allowed is False
    assert decision.reason_code == "INVALID_DIRECTION"


def test_create_request_allows_non_creatable_direction_when_reverse_is_creatable(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    decision = service.create_request(
        subject_id=1,
        relationship_type="owned_by",
        object_id=2,
        allow_reverse_request=True,
    )

    assert decision.allowed is True
    rows = service.debug_relationships(request_id=decision.request_id)
    assert {row.relationship_type for row in rows} == {"owned_by", "owns_pet"}


def test_create_request_rejects_self_relationship_for_non_self_allowed_type(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    decision = service.create_request(subject_id=1, relationship_type="significant_other", object_id=1)

    assert decision.allowed is False
    assert decision.reason_code == "SELF_RELATIONSHIP_INVALID"


def test_accept_request_rejects_non_participant(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=10, relationship_type="owns_pet", object_id=20)

    decision = service.accept_request(request_id=create.request_id or "", confirmer_id=30)

    assert decision.allowed is False
    assert decision.reason_code == "NOT_PARTICIPANT"


def test_import_legacy_adoption_relationships_imports_active_only(tmp_path) -> None:
    legacy_db = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(str(legacy_db)) as conn:
        conn.execute(
            """
            CREATE TABLE adoption_relationships (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL,
                pet_id INTEGER NOT NULL,
                start_time INTEGER NOT NULL,
                end_time INTEGER,
                status TEXT,
                reminder_sent INTEGER DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            INSERT INTO adoption_relationships (owner_id, pet_id, start_time, end_time, status)
            VALUES (10, 20, 1711929600, NULL, 'active')
            """
        )
        conn.execute(
            """
            INSERT INTO adoption_relationships (owner_id, pet_id, start_time, end_time, status)
            VALUES (30, 40, 1711929600, 1712016000, 'ended')
            """
        )
        conn.commit()

    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    result = service.import_legacy_adoption_relationships(legacy_db_path=str(legacy_db))

    assert result.scanned_rows == 2
    assert result.imported_pairs == 1
    assert result.skipped_rows == 1

    rows = service.list_relationships(user_id=10, status="accepted", direction="outgoing")
    assert len(rows) == 1
    assert rows[0].relationship_type == "owns_pet"
    assert rows[0].object_id == 20
    assert rows[0].metadata["import_source"] == "legacy_adoption_relationships"


def test_accept_request_rejects_initiator_confirmation(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=10, relationship_type="owns_pet", object_id=20)

    decision = service.accept_request(request_id=create.request_id or "", confirmer_id=10)

    assert decision.allowed is False
    assert decision.reason_code == "CONFIRMATION_NOT_ALLOWED"


def test_accept_request_rejects_when_pair_not_found(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    decision = service.accept_request(request_id="missing-request-id", confirmer_id=20)

    assert decision.allowed is False
    assert decision.reason_code == "PAIR_NOT_FOUND"


def test_reject_request_rejects_when_not_pending(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=10, relationship_type="owns_pet", object_id=20)
    assert service.reject_request(request_id=create.request_id or "", confirmer_id=20).allowed is True

    second_reject = service.reject_request(request_id=create.request_id or "", confirmer_id=20)

    assert second_reject.allowed is False
    assert second_reject.reason_code == "NOT_PENDING"


def test_admin_update_request_rejects_unknown_request_id(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    decision = service.admin_update_request(request_id="missing-request-id", status="accepted")

    assert decision.allowed is False
    assert decision.reason_code == "PAIR_NOT_FOUND"


def test_admin_update_request_rejects_unknown_relationship_type(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=1, relationship_type="owns_pet", object_id=2)

    decision = service.admin_update_request(
        request_id=create.request_id or "",
        relationship_type="not_real",
    )

    assert decision.allowed is False
    assert decision.reason_code == "UNKNOWN_RELATIONSHIP_TYPE"


def test_admin_update_request_rejects_non_creatable_direction(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=1, relationship_type="owns_pet", object_id=2)

    decision = service.admin_update_request(
        request_id=create.request_id or "",
        relationship_type="owned_by",
    )

    assert decision.allowed is False
    assert decision.reason_code == "INVALID_DIRECTION"


def test_admin_update_request_rejects_self_relationship_when_type_disallows_it(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=1, relationship_type="owns_pet", object_id=2)

    decision = service.admin_update_request(
        request_id=create.request_id or "",
        object_id=1,
    )

    assert decision.allowed is False
    assert decision.reason_code == "SELF_RELATIONSHIP_INVALID"


def test_admin_update_request_rejects_duplicate_pending_pair_when_retargeted(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    first = service.create_request(subject_id=1, relationship_type="owns_pet", object_id=2)
    second = service.create_request(subject_id=1, relationship_type="owns_pet", object_id=3)

    assert first.allowed is True
    assert second.allowed is True

    decision = service.admin_update_request(
        request_id=second.request_id or "",
        object_id=2,
    )

    assert decision.allowed is False
    assert decision.reason_code == "DUPLICATE_RELATIONSHIP"


def test_admin_update_request_rejects_exclusive_conflict_when_accepting(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    first = service.create_request(subject_id=1, relationship_type="exclusive_significant_other", object_id=2)
    second = service.create_request(subject_id=1, relationship_type="exclusive_significant_other", object_id=3)

    assert first.allowed is True
    assert second.allowed is True
    assert service.accept_request(request_id=first.request_id or "", confirmer_id=2).allowed is True

    decision = service.admin_update_request(
        request_id=second.request_id or "",
        status="accepted",
    )

    assert decision.allowed is False
    assert decision.reason_code == "EXCLUSIVE_CONFLICT"


def test_admin_update_request_normalizes_typed_config_metadata(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=1, relationship_type="owns_pet", object_id=2)

    decision = service.admin_update_request(
        request_id=create.request_id or "",
        metadata={"type_config": {"temporary": True, "announce_on_create": False, "custom_flag": True}},
    )

    assert decision.allowed is True
    rows = service.debug_relationships(request_id=create.request_id)
    assert len(rows) == 2
    for row in rows:
        assert row.metadata["type_config"] == {
            "temporary": True,
            "active": True,
            "visible_in_view": True,
            "announce_on_create": False,
            "announce_on_end": True,
            "custom_flag": True,
        }
        assert row.metadata["attributes"] == {"temporary": True, "active": True, "custom_flag": True}


def test_admin_update_request_rejects_invalid_created_at_timestamp(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=1, relationship_type="owns_pet", object_id=2)

    decision = service.admin_update_request(
        request_id=create.request_id or "",
        created_at="not-a-timestamp",
    )

    assert decision.allowed is False
    assert decision.reason_code == "INVALID_TIMESTAMP"


def test_admin_update_request_rejects_confirmed_before_created(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=1, relationship_type="owns_pet", object_id=2)

    decision = service.admin_update_request(
        request_id=create.request_id or "",
        status="accepted",
        created_at="2026-02-01T02:00:00+00:00",
        confirmed_at="2026-02-01T01:00:00+00:00",
    )

    assert decision.allowed is False
    assert decision.reason_code == "INVALID_LIFECYCLE_TIMESTAMPS"


def test_admin_update_request_rejects_ending_pending_request(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=1, relationship_type="owns_pet", object_id=2)

    decision = service.admin_update_request(
        request_id=create.request_id or "",
        status="ended",
    )

    assert decision.allowed is False
    assert decision.reason_code == "INVALID_STATUS_TRANSITION"


def test_admin_update_request_preserves_confirmation_history_when_ending(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    create = service.create_request(subject_id=1, relationship_type="owns_pet", object_id=2)
    assert service.accept_request(request_id=create.request_id or "", confirmer_id=2).allowed is True

    rows_before = service.debug_relationships(request_id=create.request_id)
    decision = service.admin_update_request(
        request_id=create.request_id or "",
        status="ended",
    )

    assert decision.allowed is True
    rows_after = service.debug_relationships(request_id=create.request_id)
    assert {row.status for row in rows_after} == {"ended"}
    assert {row.confirmed_at for row in rows_after} == {rows_before[0].confirmed_at}
    assert {row.confirmed_by_user_id for row in rows_after} == {rows_before[0].confirmed_by_user_id}
    assert all(row.ended_at is not None for row in rows_after)


def test_list_relationships_filters_by_direction_status_and_relationship_type(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    one = service.create_request(subject_id=100, relationship_type="owns_pet", object_id=200)
    two = service.create_request(subject_id=300, relationship_type="owns_pet", object_id=100)
    assert one.allowed is True
    assert two.allowed is True
    assert service.accept_request(request_id=one.request_id or "", confirmer_id=200).allowed is True

    outgoing = service.list_relationships(user_id=100, direction="outgoing", status="accepted", relationship_type="owns_pet")
    incoming = service.list_relationships(user_id=100, direction="incoming", status="pending", relationship_type="owns_pet")

    assert len(outgoing) == 1
    assert outgoing[0].subject_id == 100
    assert outgoing[0].object_id == 200
    assert outgoing[0].status == "accepted"

    assert len(incoming) == 1
    assert incoming[0].subject_id == 300
    assert incoming[0].object_id == 100
    assert incoming[0].status == "pending"


def test_list_relationship_records_collapses_pair_for_user_perspective(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    decision = service.create_request(subject_id=100, relationship_type="owns_pet", object_id=200)
    assert decision.allowed is True
    assert service.accept_request(request_id=decision.request_id or "", confirmer_id=200).allowed is True

    records = service.list_relationship_records(user_id=100)

    assert len(records) == 1
    assert records[0].request_id == decision.request_id
    assert records[0].subject_id == 100
    assert records[0].object_id == 200
    assert records[0].relationship_type == "owns_pet"
    assert records[0].reverse_relationship_type == "owned_by"
    assert records[0].status == "accepted"


def test_list_relationship_records_orients_to_other_user_perspective(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    decision = service.create_request(subject_id=100, relationship_type="owns_pet", object_id=200)
    assert decision.allowed is True

    records = service.list_relationship_records(user_id=200)

    assert len(records) == 1
    assert records[0].request_id == decision.request_id
    assert records[0].subject_id == 200
    assert records[0].object_id == 100
    assert records[0].relationship_type == "owned_by"
    assert records[0].reverse_relationship_type == "owns_pet"
    assert records[0].status == "pending"


def test_list_relationship_records_orders_newest_first(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    older = service.create_request(subject_id=100, relationship_type="owns_pet", object_id=200)
    newer = service.create_request(subject_id=100, relationship_type="significant_other", object_id=300)

    assert older.allowed is True
    assert newer.allowed is True

    records = service.list_relationship_records(user_id=100)

    assert len(records) == 2
    assert records[0].request_id == newer.request_id
    assert records[1].request_id == older.request_id


def test_build_family_tree_traverses_accepted_relationship_component(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    service.update_user_display_name(user_id=1, display_name="Root")
    service.update_user_display_name(user_id=2, display_name="BranchA")
    service.update_user_display_name(user_id=3, display_name="BranchB")

    first = service.create_request(subject_id=1, relationship_type="owns_pet", object_id=2)
    second = service.create_request(subject_id=2, relationship_type="family", object_id=3)
    assert first.allowed is True
    assert second.allowed is True
    assert service.accept_request(request_id=first.request_id or "", confirmer_id=2).allowed is True
    assert service.accept_request(request_id=second.request_id or "", confirmer_id=3).allowed is True

    entries = service.build_family_tree(user_id=1, max_depth=3)

    assert len(entries) == 2
    assert entries[0].depth == 1
    assert entries[0].source_user_id == 1
    assert entries[0].target_user_id == 2
    assert entries[0].status == "accepted"
    assert entries[1].depth == 2
    assert entries[1].source_user_id == 2
    assert entries[1].target_user_id == 3
    assert entries[1].relationship_type == "family"


def test_build_family_tree_honors_depth_limit(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    first = service.create_request(subject_id=1, relationship_type="owns_pet", object_id=2)
    second = service.create_request(subject_id=2, relationship_type="family", object_id=3)
    assert first.allowed is True
    assert second.allowed is True
    assert service.accept_request(request_id=first.request_id or "", confirmer_id=2).allowed is True
    assert service.accept_request(request_id=second.request_id or "", confirmer_id=3).allowed is True

    entries = service.build_family_tree(user_id=1, max_depth=1)

    assert len(entries) == 1
    assert entries[0].target_user_id == 2


def test_build_family_tree_includes_cross_link_without_infinite_loop(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    ab = service.create_request(subject_id=1, relationship_type="owns_pet", object_id=2)
    ac = service.create_request(subject_id=1, relationship_type="family", object_id=3)
    bc = service.create_request(subject_id=2, relationship_type="significant_other", object_id=3)
    assert ab.allowed is True
    assert ac.allowed is True
    assert bc.allowed is True
    assert service.accept_request(request_id=ab.request_id or "", confirmer_id=2).allowed is True
    assert service.accept_request(request_id=ac.request_id or "", confirmer_id=3).allowed is True
    assert service.accept_request(request_id=bc.request_id or "", confirmer_id=3).allowed is True

    entries = service.build_family_tree(user_id=1, max_depth=3)

    assert len(entries) == 3
    assert {tuple(sorted((entry.source_user_id, entry.target_user_id))) for entry in entries} == {(1, 2), (1, 3), (2, 3)}


def test_debug_relationships_filters_by_user_id(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    first = service.create_request(subject_id=1, relationship_type="owns_pet", object_id=2)
    second = service.create_request(subject_id=3, relationship_type="owns_pet", object_id=4)
    assert first.allowed is True
    assert second.allowed is True

    rows = service.debug_relationships(user_id=1)

    assert len(rows) == 2
    assert {row.subject_id for row in rows} == {1, 2}


def test_debug_relationships_handles_invalid_json_metadata(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    with service._connect() as conn:
        conn.execute(
            """
            INSERT INTO relationships
            (subject_id, relationship_type, object_id, status, created_at, confirmed_at, metadata)
            VALUES (1, 'owns_pet', 2, 'pending', '2026-01-01T00:00:00+00:00', NULL, '{not-valid-json')
            """
        )
        conn.commit()

    rows = service.debug_relationships(user_id=1)

    assert len(rows) == 1
    assert rows[0].metadata == {}


def test_admin_reset_relationship_history_for_user_deletes_all_related_rows(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    first = service.create_request(subject_id=10, relationship_type="owns_pet", object_id=20)
    second = service.create_request(subject_id=30, relationship_type="owns_pet", object_id=10)
    assert first.allowed is True
    assert second.allowed is True

    decision = service.admin_reset_relationship_history_for_user(user_id=10)

    assert decision.allowed is True
    assert decision.reason_code == "HISTORY_RESET"
    assert service.debug_relationships(user_id=10) == []
    assert service.debug_relationships() == []


def test_admin_reset_relationship_history_for_user_handles_missing_history(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    decision = service.admin_reset_relationship_history_for_user(user_id=999)

    assert decision.allowed is True
    assert decision.reason_code == "NO_HISTORY_FOUND"


def test_admin_upsert_relationship_type_allows_new_creatable_type(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    saved = service.admin_upsert_relationship_type(
        relationship_type="caretaker_of",
        reverse_type="cared_for_by",
        display_name="Caretaker/Pet",
        creatable=True,
        attributes={"temporary": True, "active": False, "custom_flag": True},
    )

    assert saved.allowed is True
    create = service.create_request(subject_id=1, relationship_type="caretaker_of", object_id=2)
    assert create.allowed is True
    assert service.get_relationship_display_name("caretaker_of") == "Caretaker/Pet"
    rows = service.debug_relationships(request_id=create.request_id)
    assert len(rows) == 2
    assert rows[0].metadata["type_config"] == {
        "temporary": True,
        "active": False,
        "visible_in_view": True,
        "announce_on_create": True,
        "announce_on_end": True,
        "custom_flag": True,
    }
    assert rows[0].metadata["attributes"] == {"temporary": True, "active": False, "custom_flag": True}


def test_relationship_type_attributes_default_when_not_specified(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    saved = service.admin_upsert_relationship_type(
        relationship_type="handler_of",
        reverse_type="handled_by",
    )

    assert saved.allowed is True
    rel_def = dict(service.list_relationship_types())["handler_of"]
    assert rel_def.attributes == {"temporary": False, "active": True}
    assert rel_def.config.visible_in_view is True
    assert rel_def.config.announce_on_create is True
    assert rel_def.config.announce_on_end is True


def test_admin_upsert_relationship_type_supports_typed_config_fields(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    saved = service.admin_upsert_relationship_type(
        relationship_type="foster_of",
        reverse_type="fostered_by",
        display_name="Foster",
        config={
            "temporary": True,
            "active": True,
            "visible_in_view": False,
            "announce_on_create": False,
            "announce_on_end": True,
            "default_expiration_days": 14,
            "custom_flag": True,
        },
    )

    assert saved.allowed is True
    rel_def = dict(service.list_relationship_types())["foster_of"]
    assert rel_def.config.temporary is True
    assert rel_def.config.visible_in_view is False
    assert rel_def.config.announce_on_create is False
    assert rel_def.config.announce_on_end is True
    assert rel_def.config.default_expiration_days == 14
    assert rel_def.config.extra_flags == {"custom_flag": True}
    assert rel_def.attributes == {"temporary": True, "active": True, "custom_flag": True}


def test_type_config_default_expiration_days_drives_temporary_request_expiration(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    assert service.admin_upsert_relationship_type(
        relationship_type="guest_of",
        reverse_type="hosts_guest",
        config={"temporary": True, "default_expiration_days": 3},
    ).allowed is True

    decision = service.create_request(subject_id=1, relationship_type="guest_of", object_id=2)

    assert decision.allowed is True
    rows = service.debug_relationships(request_id=decision.request_id)
    assert len(rows) == 2
    expected_min = datetime.now(timezone.utc) + timedelta(days=2, hours=23)
    expected_max = datetime.now(timezone.utc) + timedelta(days=3, hours=1)
    for row in rows:
        assert row.expires_at is not None
        expires_at = datetime.fromisoformat(row.expires_at)
        assert expected_min <= expires_at <= expected_max


def test_admin_remove_relationship_type_blocks_new_requests_for_it(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    assert service.admin_upsert_relationship_type(
        relationship_type="trainer_of",
        reverse_type="trained_by",
        creatable=True,
    ).allowed is True

    removed = service.admin_remove_relationship_type(relationship_type="trainer_of")

    assert removed.allowed is True
    create = service.create_request(subject_id=1, relationship_type="trainer_of", object_id=2)
    assert create.allowed is False
    assert create.reason_code == "UNKNOWN_RELATIONSHIP_TYPE"


def test_create_temporary_relationship_sets_expiration(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    decision = service.create_request(
        subject_id=10,
        relationship_type="owns_pet",
        object_id=20,
        metadata={"attributes": {"temporary": True}}
    )

    assert decision.allowed is True
    rows = service.debug_relationships(request_id=decision.request_id)
    assert len(rows) == 2
    for row in rows:
        assert row.expires_at is not None
        assert row.metadata["type_config"]["temporary"] is True
        assert row.metadata["attributes"]["temporary"] is True


def test_create_temporary_relationship_accepts_typed_type_config_metadata(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    decision = service.create_request(
        subject_id=10,
        relationship_type="owns_pet",
        object_id=20,
        metadata={"type_config": {"temporary": True, "visible_in_view": False, "announce_on_create": False}},
    )

    assert decision.allowed is True
    rows = service.debug_relationships(request_id=decision.request_id)
    assert len(rows) == 2
    for row in rows:
        assert row.expires_at is not None
        assert row.metadata["type_config"]["temporary"] is True
        assert row.metadata["type_config"]["visible_in_view"] is False
        assert row.metadata["type_config"]["announce_on_create"] is False
        assert row.metadata["attributes"]["temporary"] is True


def test_cleanup_expired_relationships_removes_expired(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    # Create a temporary relationship
    decision = service.create_request(
        subject_id=10,
        relationship_type="owns_pet",
        object_id=20,
        metadata={"attributes": {"temporary": True}}
    )
    assert decision.allowed is True

    # Manually set expires_at to past
    with service._connect() as conn:
        conn.execute("UPDATE relationships SET expires_at = '2000-01-01T00:00:00'")
        conn.commit()

    # Cleanup should transition them to expired
    removed = service.cleanup_expired_relationships()
    assert removed == 2  # Both rows

    rows = service.debug_relationships(request_id=decision.request_id)
    assert len(rows) == 2
    assert {row.status for row in rows} == {"expired"}
    assert all(row.expired_at is not None for row in rows)


def test_cleanup_expired_relationships_marks_even_accepted_history_as_expired(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))
    decision = service.create_request(
        subject_id=10,
        relationship_type="trial",
        object_id=20,
    )
    assert decision.allowed is True
    assert service.accept_request(request_id=decision.request_id or "", confirmer_id=20).allowed is True
    rows_before = service.debug_relationships(request_id=decision.request_id)

    with service._connect() as conn:
        conn.execute(
            "UPDATE relationships SET expires_at = '2000-01-01T00:00:00+00:00' WHERE metadata LIKE ?",
            (f'%"request_id": "{decision.request_id}"%',),
        )
        conn.commit()

    removed = service.cleanup_expired_relationships()

    assert removed == 2
    rows = service.debug_relationships(request_id=decision.request_id)
    assert len(rows) == 2
    assert {row.status for row in rows} == {"expired"}
    assert all(row.expired_at is not None for row in rows)
    assert {row.confirmed_at for row in rows} == {rows_before[0].confirmed_at}
    assert {row.confirmed_by_user_id for row in rows} == {rows_before[0].confirmed_by_user_id}


def test_trial_relationship_defaults_to_7_day_expiration(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    decision = service.create_request(subject_id=1, relationship_type="trial", object_id=2)

    assert decision.allowed is True
    rows = service.debug_relationships(request_id=decision.request_id)
    assert len(rows) == 2
    expected_min = datetime.now(timezone.utc) + timedelta(days=6, hours=23)
    expected_max = datetime.now(timezone.utc) + timedelta(days=7, hours=1)
    for row in rows:
        assert row.expires_at is not None
        expires_at = datetime.fromisoformat(row.expires_at)
        assert expected_min <= expires_at <= expected_max


def test_trial_relationship_allows_expiration_override(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    decision = service.create_request(
        subject_id=1,
        relationship_type="trial",
        object_id=3,
        metadata={"expires_in_days": 10},
    )

    assert decision.allowed is True
    rows = service.debug_relationships(request_id=decision.request_id)
    assert len(rows) == 2
    expected_min = datetime.now(timezone.utc) + timedelta(days=9, hours=23)
    expected_max = datetime.now(timezone.utc) + timedelta(days=10, hours=1)
    for row in rows:
        assert row.expires_at is not None
        expires_at = datetime.fromisoformat(row.expires_at)
        assert expected_min <= expires_at <= expected_max


def test_trial_relationship_invalid_override_falls_back_to_7_days(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    decision = service.create_request(
        subject_id=1,
        relationship_type="trial",
        object_id=4,
        metadata={"expires_in_days": "not-a-number"},
    )

    assert decision.allowed is True
    rows = service.debug_relationships(request_id=decision.request_id)
    assert len(rows) == 2
    expected_min = datetime.now(timezone.utc) + timedelta(days=6, hours=23)
    expected_max = datetime.now(timezone.utc) + timedelta(days=7, hours=1)
    for row in rows:
        assert row.expires_at is not None
        expires_at = datetime.fromisoformat(row.expires_at)
        assert expected_min <= expires_at <= expected_max


def test_trial_duplicate_check_ignores_expired_relationships(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    first = service.create_request(subject_id=1, relationship_type="trial", object_id=2)
    assert first.allowed is True

    with service._connect() as conn:
        conn.execute(
            "UPDATE relationships SET expires_at = '2000-01-01T00:00:00+00:00' WHERE metadata LIKE ?",
            (f'%"request_id": "{first.request_id}"%',),
        )
        conn.commit()

    second = service.create_request(subject_id=1, relationship_type="trial", object_id=2)
    assert second.allowed is True
    assert second.reason_code == "REQUEST_CREATED"


def test_temporary_non_trial_relationship_uses_30_day_default(tmp_path) -> None:
    service = RelationshipService(db_path=str(tmp_path / "relationships.sqlite3"))

    decision = service.create_request(
        subject_id=10,
        relationship_type="owns_pet",
        object_id=11,
        metadata={"attributes": {"temporary": True}},
    )

    assert decision.allowed is True
    rows = service.debug_relationships(request_id=decision.request_id)
    assert len(rows) == 2
    expected_min = datetime.now(timezone.utc) + timedelta(days=29, hours=23)
    expected_max = datetime.now(timezone.utc) + timedelta(days=30, hours=1)
    for row in rows:
        assert row.expires_at is not None
        expires_at = datetime.fromisoformat(row.expires_at)
        assert expected_min <= expires_at <= expected_max
