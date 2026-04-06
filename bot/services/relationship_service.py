from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

LegacyRelationshipStatus = Literal["pending", "accepted", "rejected"]
RelationshipStatus = Literal["pending", "accepted", "rejected", "cancelled", "ended", "expired"]

logger = logging.getLogger(__name__)

RELATIONSHIP_INDEX_STATEMENTS: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_relationships_subject ON relationships(subject_id)",
    "CREATE INDEX IF NOT EXISTS idx_relationships_object ON relationships(object_id)",
    "CREATE INDEX IF NOT EXISTS idx_relationships_sub_type_status ON relationships(subject_id, relationship_type, status)",
    "CREATE INDEX IF NOT EXISTS idx_relationships_obj_type_status ON relationships(object_id, relationship_type, status)",
    "CREATE INDEX IF NOT EXISTS idx_relationships_status ON relationships(status)",
    "CREATE INDEX IF NOT EXISTS idx_relationships_request_id ON relationships(request_id)",
)


@dataclass(frozen=True, slots=True)
class RelationshipTypeConfig:
    temporary: bool = False
    active: bool = True
    visible_in_view: bool = True
    announce_on_create: bool = True
    announce_on_end: bool = True
    default_expiration_days: int | None = None
    extra_flags: dict[str, bool] = field(default_factory=dict)

    @classmethod
    def from_value(cls, value: "RelationshipTypeConfig | dict[str, Any] | None") -> "RelationshipTypeConfig":
        if isinstance(value, RelationshipTypeConfig):
            return value
        if not isinstance(value, dict):
            return cls()
        default_expiration_days = value.get("default_expiration_days")
        try:
            normalized_expiration_days = int(default_expiration_days) if default_expiration_days is not None else None
        except (TypeError, ValueError):
            normalized_expiration_days = None
        known_keys = {
            "temporary",
            "active",
            "visible_in_view",
            "announce_on_create",
            "announce_on_end",
            "default_expiration_days",
        }
        extra_flags = {
            key.strip().lower(): bool(flag_value)
            for key, flag_value in value.items()
            if isinstance(key, str) and key.strip().lower() not in known_keys
        }
        return cls(
            temporary=bool(value.get("temporary", False)),
            active=bool(value.get("active", True)),
            visible_in_view=bool(value.get("visible_in_view", True)),
            announce_on_create=bool(value.get("announce_on_create", True)),
            announce_on_end=bool(value.get("announce_on_end", True)),
            default_expiration_days=normalized_expiration_days if normalized_expiration_days and normalized_expiration_days > 0 else None,
            extra_flags=extra_flags,
        )

    def to_storage_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "temporary": self.temporary,
            "active": self.active,
            "visible_in_view": self.visible_in_view,
            "announce_on_create": self.announce_on_create,
            "announce_on_end": self.announce_on_end,
        }
        if self.default_expiration_days is not None:
            data["default_expiration_days"] = self.default_expiration_days
        data.update(dict(sorted(self.extra_flags.items())))
        return data

    def to_legacy_attributes(self) -> dict[str, bool]:
        data: dict[str, bool] = {
            "temporary": self.temporary,
            "active": self.active,
        }
        data.update(dict(sorted(self.extra_flags.items())))
        return data


@dataclass(frozen=True, slots=True)
class RelationshipTypeDef:
    reverse_type: str
    exclusive: bool = False
    allow_self: bool = False
    creatable: bool = True
    display_name: str | None = None
    config: RelationshipTypeConfig = field(default_factory=RelationshipTypeConfig)

    @property
    def attributes(self) -> dict[str, bool]:
        return self.config.to_legacy_attributes()


DEFAULT_RELATIONSHIP_TYPES: dict[str, RelationshipTypeDef] = {
    "owns_pet": RelationshipTypeDef(
        reverse_type="owned_by",
        creatable=True,
        display_name="Pet/Owner",
        config=RelationshipTypeConfig(),
    ),
    "owned_by": RelationshipTypeDef(
        reverse_type="owns_pet",
        creatable=False,
        display_name="Owner/Pet",
        config=RelationshipTypeConfig(),
    ),
    "significant_other": RelationshipTypeDef(
        reverse_type="significant_other",
        exclusive=False,
        allow_self=False,
        creatable=True,
        display_name="Significant Other",
        config=RelationshipTypeConfig(),
    ),
    "exclusive_significant_other": RelationshipTypeDef(
        reverse_type="exclusive_significant_other",
        exclusive=True,
        allow_self=False,
        creatable=True,
        display_name="Exclusive Significant Other",
        config=RelationshipTypeConfig(),
    ),
    "family": RelationshipTypeDef(
        reverse_type="family",
        exclusive=False,
        allow_self=False,
        creatable=True,
        display_name="Family",
        config=RelationshipTypeConfig(),
    ),
    "trial": RelationshipTypeDef(
        reverse_type="trial",
        exclusive=False,
        allow_self=False,
        creatable=True,
        display_name="Trial",
        config=RelationshipTypeConfig(temporary=True, default_expiration_days=7),
    ),
}

DEFAULT_TEMPORARY_EXPIRATION_DAYS = 30
DEFAULT_TRIAL_EXPIRATION_DAYS = 7


def build_relationship_type_pair(
    *,
    forward_type: str,
    reverse_type: str,
    display_name: str | None = None,
    creatable: bool = True,
    exclusive: bool = False,
    allow_self: bool = False,
    attributes: dict[str, bool] | None = None,
    config: RelationshipTypeConfig | dict[str, Any] | None = None,
) -> dict[str, RelationshipTypeDef]:
    """Build a forward/reverse pair that can be merged into DEFAULT_RELATIONSHIP_TYPES."""
    normalized_config = RelationshipTypeConfig.from_value(config if config is not None else attributes)
    return {
        forward_type: RelationshipTypeDef(
            reverse_type=reverse_type,
            creatable=creatable,
            exclusive=exclusive,
            allow_self=allow_self,
            display_name=display_name,
            config=normalized_config,
        ),
        reverse_type: RelationshipTypeDef(
            reverse_type=forward_type,
            creatable=False if forward_type != reverse_type else creatable,
            exclusive=exclusive,
            allow_self=allow_self,
            display_name=display_name,
            config=normalized_config,
        ),
    }


@dataclass(frozen=True, slots=True)
class RelationshipDecision:
    allowed: bool
    reason: str
    reason_code: str
    request_id: str | None = None


@dataclass(frozen=True, slots=True)
class LegacyImportResult:
    scanned_rows: int
    imported_pairs: int
    skipped_rows: int


@dataclass(frozen=True, slots=True)
class RelationshipBulkEndResult:
    ended_pairs: int
    request_ids: list[str]


@dataclass(frozen=True, slots=True)
class RelationshipRow:
    id: int
    subject_id: int
    relationship_type: str
    object_id: int
    request_id: str | None
    initiator_id: int | None
    status: RelationshipStatus
    created_at: str
    confirmed_at: str | None
    confirmed_by_user_id: int | None
    rejected_at: str | None
    rejected_by_user_id: int | None
    cancelled_at: str | None
    cancelled_by_user_id: int | None
    ended_at: str | None
    ended_by_user_id: int | None
    expired_at: str | None
    expires_at: str | None
    metadata: dict[str, Any]


@dataclass(frozen=True, slots=True)
class RelationshipRecord:
    id: int
    request_id: str | None
    initiator_id: int | None
    status: RelationshipStatus
    created_at: str
    confirmed_at: str | None
    confirmed_by_user_id: int | None
    rejected_at: str | None
    rejected_by_user_id: int | None
    cancelled_at: str | None
    cancelled_by_user_id: int | None
    ended_at: str | None
    ended_by_user_id: int | None
    expired_at: str | None
    expires_at: str | None
    subject_id: int
    relationship_type: str
    object_id: int
    reverse_relationship_type: str | None
    metadata: dict[str, Any]
    row_ids: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class FamilyTreeEntry:
    depth: int
    source_user_id: int
    target_user_id: int
    relationship_type: str
    reverse_relationship_type: str | None
    status: RelationshipStatus
    request_id: str | None
    created_at: str


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso_timestamp(value: str, *, field_name: str) -> datetime:
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid ISO-8601 timestamp.") from exc


class RelationshipService:
    def __init__(self, *, db_path: str = "relationships.sqlite3") -> None:
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        try:
            conn.row_factory = sqlite3.Row
            yield conn
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _initialize(self) -> None:
        with self._connect() as conn:
            conn.execute(self._relationship_type_defs_ddl())
            columns = {str(row["name"]) for row in conn.execute("PRAGMA table_info(relationship_type_defs)").fetchall()}
            if "attributes_json" not in columns:
                conn.execute("ALTER TABLE relationship_type_defs ADD COLUMN attributes_json TEXT")
            conn.execute(self._relationships_ddl())
            relationship_columns = {str(row["name"]) for row in conn.execute("PRAGMA table_info(relationships)").fetchall()}
            if "expires_at" not in relationship_columns:
                conn.execute("ALTER TABLE relationships ADD COLUMN expires_at TEXT")
            if "lifecycle_status" not in relationship_columns:
                conn.execute("ALTER TABLE relationships ADD COLUMN lifecycle_status TEXT")
            if "confirmed_by_user_id" not in relationship_columns:
                conn.execute("ALTER TABLE relationships ADD COLUMN confirmed_by_user_id INTEGER")
            if "rejected_at" not in relationship_columns:
                conn.execute("ALTER TABLE relationships ADD COLUMN rejected_at TEXT")
            if "rejected_by_user_id" not in relationship_columns:
                conn.execute("ALTER TABLE relationships ADD COLUMN rejected_by_user_id INTEGER")
            if "cancelled_at" not in relationship_columns:
                conn.execute("ALTER TABLE relationships ADD COLUMN cancelled_at TEXT")
            if "cancelled_by_user_id" not in relationship_columns:
                conn.execute("ALTER TABLE relationships ADD COLUMN cancelled_by_user_id INTEGER")
            if "ended_at" not in relationship_columns:
                conn.execute("ALTER TABLE relationships ADD COLUMN ended_at TEXT")
            if "ended_by_user_id" not in relationship_columns:
                conn.execute("ALTER TABLE relationships ADD COLUMN ended_by_user_id INTEGER")
            if "expired_at" not in relationship_columns:
                conn.execute("ALTER TABLE relationships ADD COLUMN expired_at TEXT")
            if "request_id" not in relationship_columns:
                conn.execute("ALTER TABLE relationships ADD COLUMN request_id TEXT")
            if "initiator_id" not in relationship_columns:
                conn.execute("ALTER TABLE relationships ADD COLUMN initiator_id INTEGER")
            for statement in RELATIONSHIP_INDEX_STATEMENTS:
                conn.execute(statement)
            conn.execute(self._relationship_request_ids_ddl())
            conn.execute(self._relationship_request_ids_index_ddl())
            conn.execute(self._user_cache_ddl())
            self._backfill_lifecycle_status_column(conn)
            self._backfill_request_identity_columns(conn)
            for relationship_type, rel in DEFAULT_RELATIONSHIP_TYPES.items():
                conn.execute(
                    """
                    INSERT OR IGNORE INTO relationship_type_defs
                    (relationship_type, reverse_type, creatable, exclusive, allow_self, display_name, attributes_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        relationship_type,
                        rel.reverse_type,
                        1 if rel.creatable else 0,
                        1 if rel.exclusive else 0,
                        1 if rel.allow_self else 0,
                        rel.display_name,
                        json.dumps(rel.config.to_storage_dict(), sort_keys=True),
                    ),
                )
            # Migrate legacy default behavior: significant_other used to be exclusive,
            # but should now allow multiple concurrent partners by default.
            conn.execute(
                """
                UPDATE relationship_type_defs
                SET exclusive = 0
                WHERE relationship_type = 'significant_other'
                """
            )
            conn.commit()
        self.relationship_types = self._load_relationship_types()

    @staticmethod
    def _relationship_type_defs_ddl() -> str:
        return """
            CREATE TABLE IF NOT EXISTS relationship_type_defs (
                relationship_type TEXT PRIMARY KEY,
                reverse_type TEXT NOT NULL,
                creatable INTEGER NOT NULL DEFAULT 1,
                exclusive INTEGER NOT NULL DEFAULT 0,
                allow_self INTEGER NOT NULL DEFAULT 0,
                display_name TEXT,
                attributes_json TEXT
            )
            """

    @staticmethod
    def _relationships_ddl() -> str:
        return """
            CREATE TABLE IF NOT EXISTS relationships (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER NOT NULL,
                relationship_type TEXT NOT NULL,
                object_id INTEGER NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending','accepted','rejected')),
                created_at TEXT NOT NULL,
                confirmed_at TEXT,
                confirmed_by_user_id INTEGER,
                rejected_at TEXT,
                rejected_by_user_id INTEGER,
                cancelled_at TEXT,
                cancelled_by_user_id INTEGER,
                ended_at TEXT,
                ended_by_user_id INTEGER,
                expired_at TEXT,
                expires_at TEXT,
                lifecycle_status TEXT,
                request_id TEXT,
                initiator_id INTEGER,
                metadata TEXT
            )
            """

    @staticmethod
    def _relationship_request_ids_ddl() -> str:
        return """
            CREATE TABLE IF NOT EXISTS relationship_request_ids (
                sequence_id INTEGER PRIMARY KEY AUTOINCREMENT,
                relationship_id TEXT UNIQUE,
                created_at TEXT NOT NULL
            )
            """

    @staticmethod
    def _relationship_request_ids_index_ddl() -> str:
        return (
            "CREATE INDEX IF NOT EXISTS idx_relationship_request_ids_relationship_id "
            "ON relationship_request_ids(relationship_id)"
        )

    @staticmethod
    def _user_cache_ddl() -> str:
        return """
            CREATE TABLE IF NOT EXISTS user_cache (
                user_id INTEGER PRIMARY KEY,
                display_name TEXT NOT NULL,
                last_updated TEXT NOT NULL
            )
            """

    def _load_relationship_types(self) -> dict[str, RelationshipTypeDef]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT relationship_type, reverse_type, creatable, exclusive, allow_self, display_name, attributes_json
                FROM relationship_type_defs
                ORDER BY relationship_type ASC
                """
            ).fetchall()
        return {
            str(row["relationship_type"]): RelationshipTypeDef(
                reverse_type=str(row["reverse_type"]),
                creatable=bool(row["creatable"]),
                exclusive=bool(row["exclusive"]),
                allow_self=bool(row["allow_self"]),
                display_name=str(row["display_name"]) if row["display_name"] else None,
                config=RelationshipTypeConfig.from_value(self._metadata_from_raw(row["attributes_json"])),
            )
            for row in rows
        }

    def list_relationship_types(self, *, creatable_only: bool = False) -> list[tuple[str, RelationshipTypeDef]]:
        type_defs = self.relationship_types.items()
        if creatable_only:
            return [(name, rel) for name, rel in type_defs if rel.creatable]
        return list(type_defs)

    def update_user_display_name(self, *, user_id: int, display_name: str) -> None:
        """Cache the user's display name for offline access."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO user_cache (user_id, display_name, last_updated)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    display_name = excluded.display_name,
                    last_updated = excluded.last_updated
                """,
                (user_id, display_name, _utc_now_iso()),
            )
            conn.commit()

    def get_user_display_name(self, *, user_id: int) -> str | None:
        """Retrieve cached display name for a user."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT display_name FROM user_cache WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            return row["display_name"] if row else None

    def get_relationship_display_name(self, relationship_type: str) -> str:
        rel = self.relationship_types.get(relationship_type)
        if rel is None:
            return relationship_type
        return rel.display_name or relationship_type

    def admin_upsert_relationship_type(
        self,
        *,
        relationship_type: str,
        reverse_type: str,
        display_name: str | None = None,
        creatable: bool = True,
        exclusive: bool = False,
        allow_self: bool = False,
        attributes: dict[str, Any] | None = None,
        config: RelationshipTypeConfig | dict[str, Any] | None = None,
    ) -> RelationshipDecision:
        with self._connect() as conn:
            normalized_config = self._normalize_type_config(config if config is not None else attributes)
            conn.execute(
                """
                INSERT INTO relationship_type_defs
                (relationship_type, reverse_type, creatable, exclusive, allow_self, display_name, attributes_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(relationship_type) DO UPDATE SET
                    reverse_type=excluded.reverse_type,
                    creatable=excluded.creatable,
                    exclusive=excluded.exclusive,
                    allow_self=excluded.allow_self,
                    display_name=excluded.display_name,
                    attributes_json=excluded.attributes_json
                """,
                (
                    relationship_type,
                    reverse_type,
                    1 if creatable else 0,
                    1 if exclusive else 0,
                    1 if allow_self else 0,
                    display_name,
                    json.dumps(normalized_config.to_storage_dict(), sort_keys=True),
                ),
            )
            conn.commit()
        self.relationship_types = self._load_relationship_types()
        return RelationshipDecision(True, "Relationship type saved.", "RELATIONSHIP_TYPE_SAVED")

    def admin_remove_relationship_type(self, *, relationship_type: str) -> RelationshipDecision:
        with self._connect() as conn:
            rowcount = conn.execute(
                "DELETE FROM relationship_type_defs WHERE relationship_type = ?",
                (relationship_type,),
            ).rowcount
            conn.commit()
        self.relationship_types = self._load_relationship_types()
        if rowcount <= 0:
            return RelationshipDecision(False, "Relationship type not found.", "RELATIONSHIP_TYPE_NOT_FOUND")
        return RelationshipDecision(True, "Relationship type removed.", "RELATIONSHIP_TYPE_REMOVED")

    def create_request(
        self,
        *,
        subject_id: int,
        relationship_type: str,
        object_id: int,
        metadata: dict[str, Any] | None = None,
        allow_reverse_request: bool = False,
    ) -> RelationshipDecision:
        rel = self.relationship_types.get(relationship_type)
        if rel is None:
            return RelationshipDecision(False, "Unknown relationship type.", "UNKNOWN_RELATIONSHIP_TYPE")
        if not rel.creatable:
            reverse_def = self.relationship_types.get(rel.reverse_type)
            can_create_reverse = bool(reverse_def and reverse_def.creatable)
            if not (allow_reverse_request and can_create_reverse):
                return RelationshipDecision(False, "This relationship direction is not creatable.", "INVALID_DIRECTION")
        if subject_id == object_id and not rel.allow_self:
            return RelationshipDecision(False, "Self relationships are not allowed.", "SELF_RELATIONSHIP_INVALID")

        with self._connect() as conn:
            if self._has_duplicate(conn, subject_id, relationship_type, object_id, rel.reverse_type):
                return RelationshipDecision(False, "A pending or accepted relationship already exists.", "DUPLICATE_RELATIONSHIP")

            if rel.exclusive and self._has_conflict_exclusive(conn, subject_id, object_id, relationship_type):
                return RelationshipDecision(False, "This relationship type is exclusive.", "EXCLUSIVE_CONFLICT")

            now = _utc_now_iso()
            request_id = self._generate_relationship_id(conn)
            base_metadata = dict(metadata or {})
            metadata_type_config = (
                base_metadata.get("type_config")
                if isinstance(base_metadata.get("type_config"), dict)
                else base_metadata.get("attributes")
                if isinstance(base_metadata.get("attributes"), dict)
                else rel.config
            )
            normalized_type_config = self._normalize_type_config(metadata_type_config)
            base_metadata["request_id"] = request_id
            base_metadata["initiator_id"] = subject_id
            base_metadata["type_config"] = normalized_type_config.to_storage_dict()
            base_metadata["attributes"] = normalized_type_config.to_legacy_attributes()
            serialized = json.dumps(base_metadata, sort_keys=True)

            # Calculate expiration for temporary relationships
            expires_at = None
            if normalized_type_config.temporary:
                expiration_days = self._resolve_expiration_days(
                    relationship_type=relationship_type,
                    metadata=base_metadata,
                )
                expires_at = (datetime.now(timezone.utc) + timedelta(days=expiration_days)).isoformat()

            conn.execute(
                """
                INSERT INTO relationships
                (subject_id, relationship_type, object_id, status, created_at, confirmed_at, expires_at, lifecycle_status, request_id, initiator_id, metadata)
                VALUES (?, ?, ?, 'pending', ?, NULL, ?, 'pending', ?, ?, ?)
                """,
                (subject_id, relationship_type, object_id, now, expires_at, request_id, subject_id, serialized),
            )
            conn.execute(
                """
                INSERT INTO relationships
                (subject_id, relationship_type, object_id, status, created_at, confirmed_at, expires_at, lifecycle_status, request_id, initiator_id, metadata)
                VALUES (?, ?, ?, 'pending', ?, NULL, ?, 'pending', ?, ?, ?)
                """,
                (object_id, rel.reverse_type, subject_id, now, expires_at, request_id, subject_id, serialized),
            )
            conn.commit()
            return RelationshipDecision(True, "Relationship request created.", "REQUEST_CREATED", request_id=request_id)

    def _resolve_expiration_days(self, *, relationship_type: str, metadata: dict[str, Any]) -> int:
        rel = self.relationship_types.get(relationship_type)
        configured_default_days = rel.config.default_expiration_days if rel is not None else None
        default_days = configured_default_days or (
            DEFAULT_TRIAL_EXPIRATION_DAYS if relationship_type == "trial" else DEFAULT_TEMPORARY_EXPIRATION_DAYS
        )
        raw_days = metadata.get("expires_in_days")
        if raw_days is None:
            return default_days
        try:
            value = int(raw_days)
        except (TypeError, ValueError):
            return default_days
        return value if value > 0 else default_days

    def accept_request(self, *, request_id: str, confirmer_id: int) -> RelationshipDecision:
        return self._finalize_request(request_id=request_id, confirmer_id=confirmer_id, decision="accepted")

    def reject_request(self, *, request_id: str, confirmer_id: int) -> RelationshipDecision:
        return self._finalize_request(request_id=request_id, confirmer_id=confirmer_id, decision="rejected")

    def accept_request_for_users(self, *, initiator_id: int, target_id: int) -> RelationshipDecision:
        return self._finalize_request_for_users(initiator_id=initiator_id, target_id=target_id, decision="accepted")

    def reject_request_for_users(self, *, initiator_id: int, target_id: int) -> RelationshipDecision:
        return self._finalize_request_for_users(initiator_id=initiator_id, target_id=target_id, decision="rejected")

    def cancel_request_for_users(self, *, initiator_id: int, target_id: int) -> RelationshipDecision:
        with self._connect() as conn:
            pairs = self._find_pending_pairs_for_users(conn, initiator_id=initiator_id, target_id=target_id)
            if not pairs:
                return RelationshipDecision(False, "No pending outgoing request found for that user.", "PENDING_REQUEST_NOT_FOUND")
            conn.execute("BEGIN")
            request_ids: list[str] = []
            row_ids: list[int] = []
            for request_id, rows in pairs:
                request_ids.append(request_id)
                row_ids.extend([int(rows[0]["id"]), int(rows[1]["id"])])
            placeholders = ", ".join("?" for _ in row_ids)
            now = _utc_now_iso()
            conn.execute(
                f"""
                UPDATE relationships
                SET status='rejected',
                    lifecycle_status='cancelled',
                    confirmed_at=NULL,
                    confirmed_by_user_id=NULL,
                    cancelled_at=?,
                    cancelled_by_user_id=?,
                    ended_at=NULL,
                    ended_by_user_id=NULL,
                    rejected_at=NULL,
                    rejected_by_user_id=NULL,
                    expired_at=NULL
                WHERE id IN ({placeholders})
                """,
                [now, initiator_id, *row_ids],
            )
            conn.commit()
            if len(request_ids) == 1:
                return RelationshipDecision(True, "Relationship request cancelled.", "REQUEST_CANCELLED", request_id=request_ids[0])
            return RelationshipDecision(
                True,
                f"Cancelled {len(request_ids)} pending relationship requests for that user.",
                "REQUESTS_CANCELLED",
            )

    def end_relationship_for_users(
        self,
        *,
        user_id: int,
        partner_id: int,
        relationship_type: str | None = None,
    ) -> RelationshipDecision:
        with self._connect() as conn:
            pairs = self._find_pairs_for_users_by_status(
                conn,
                initiator_id=user_id,
                target_id=partner_id,
                status="accepted",
                relationship_type=relationship_type,
            )
            if not pairs:
                return RelationshipDecision(False, "No active relationship found for that user.", "ACTIVE_RELATIONSHIP_NOT_FOUND")
            if len(pairs) > 1:
                return RelationshipDecision(
                    False,
                    "Multiple active relationships found for that user. Provide relationship_type to disambiguate.",
                    "MULTIPLE_ACTIVE_RELATIONSHIPS",
                )

            request_id, rows = pairs[0]
            conn.execute("BEGIN")
            now = _utc_now_iso()
            conn.execute(
                """
                UPDATE relationships
                SET status='rejected',
                    lifecycle_status='ended',
                    confirmed_at=NULL,
                    confirmed_by_user_id=NULL,
                    ended_at=?,
                    ended_by_user_id=?,
                    cancelled_at=NULL,
                    cancelled_by_user_id=NULL,
                    rejected_at=NULL,
                    rejected_by_user_id=NULL,
                    expired_at=NULL
                WHERE id IN (?, ?)
                """,
                (now, user_id, rows[0]["id"], rows[1]["id"]),
            )
            conn.commit()
            return RelationshipDecision(True, "Relationship ended.", "RELATIONSHIP_ENDED", request_id=request_id)

    def get_pending_request_id_for_users(self, *, initiator_id: int, target_id: int) -> RelationshipDecision:
        with self._connect() as conn:
            pairs = self._find_pending_pairs_for_users(conn, initiator_id=initiator_id, target_id=target_id)
            if not pairs:
                return RelationshipDecision(False, "No pending request found for that user.", "PENDING_REQUEST_NOT_FOUND")
            if len(pairs) > 1:
                return RelationshipDecision(
                    False,
                    "Multiple pending requests found for that user. Use relationship ID to disambiguate.",
                    "MULTIPLE_PENDING_REQUESTS",
                )

            request_id, _rows = pairs[0]
            return RelationshipDecision(True, "Pending relationship request found.", "REQUEST_FOUND", request_id=request_id)

    def admin_update_request(
        self,
        *,
        request_id: str,
        subject_id: int | None = None,
        relationship_type: str | None = None,
        object_id: int | None = None,
        status: RelationshipStatus | None = None,
        created_at: str | None = None,
        confirmed_at: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> RelationshipDecision:
        with self._connect() as conn:
            rows = self._find_by_request_id(conn, request_id)
            if len(rows) != 2:
                return RelationshipDecision(False, "Relationship pair could not be found.", "PAIR_NOT_FOUND")

            initiator_id = self._initiator_id_from_row(rows[0])
            ordered_rows = sorted(rows, key=lambda row: 0 if row["subject_id"] == initiator_id else 1)
            forward_row = ordered_rows[0]
            reverse_row = ordered_rows[1]

            new_subject_id = int(subject_id if subject_id is not None else forward_row["subject_id"])
            new_object_id = int(object_id if object_id is not None else forward_row["object_id"])
            new_relationship_type = str(relationship_type or forward_row["relationship_type"])
            rel_def = self.relationship_types.get(new_relationship_type)
            if rel_def is None:
                return RelationshipDecision(False, "Unknown relationship type.", "UNKNOWN_RELATIONSHIP_TYPE")
            if not rel_def.creatable:
                return RelationshipDecision(False, "This relationship direction is not creatable.", "INVALID_DIRECTION")
            if new_subject_id == new_object_id and not rel_def.allow_self:
                return RelationshipDecision(False, "Self relationships are not allowed.", "SELF_RELATIONSHIP_INVALID")

            current_status = self._status_from_row(forward_row)
            new_status = status or current_status
            if new_status not in {"pending", "accepted", "rejected", "cancelled", "ended", "expired"}:
                return RelationshipDecision(False, "Unknown status.", "UNKNOWN_STATUS")

            if new_status in {"pending", "accepted"} and self._has_duplicate(
                conn,
                new_subject_id,
                new_relationship_type,
                new_object_id,
                rel_def.reverse_type,
                exclude_request_id=request_id,
            ):
                return RelationshipDecision(
                    False,
                    "A pending or accepted relationship already exists.",
                    "DUPLICATE_RELATIONSHIP",
                )

            if new_status == "accepted" and rel_def.exclusive and self._has_conflict_exclusive(
                conn,
                new_subject_id,
                new_object_id,
                new_relationship_type,
                exclude_request_id=request_id,
            ):
                return RelationshipDecision(
                    False,
                    "This relationship type is exclusive.",
                    "EXCLUSIVE_CONFLICT",
                )

            new_created_at = created_at if created_at is not None else str(forward_row["created_at"])
            if confirmed_at is not None:
                new_confirmed_at = confirmed_at or None
            elif new_status == "accepted":
                new_confirmed_at = str(forward_row["confirmed_at"] or _utc_now_iso())
            elif new_status in {"ended", "expired"}:
                new_confirmed_at = str(forward_row["confirmed_at"]) if forward_row["confirmed_at"] else None
            else:
                new_confirmed_at = None
            new_confirmed_by_user_id = int(forward_row["confirmed_by_user_id"]) if forward_row["confirmed_by_user_id"] is not None else None
            new_rejected_at = str(forward_row["rejected_at"]) if forward_row["rejected_at"] else None
            new_rejected_by_user_id = int(forward_row["rejected_by_user_id"]) if forward_row["rejected_by_user_id"] is not None else None
            new_cancelled_at = str(forward_row["cancelled_at"]) if forward_row["cancelled_at"] else None
            new_cancelled_by_user_id = int(forward_row["cancelled_by_user_id"]) if forward_row["cancelled_by_user_id"] is not None else None
            new_ended_at = str(forward_row["ended_at"]) if forward_row["ended_at"] else None
            new_ended_by_user_id = int(forward_row["ended_by_user_id"]) if forward_row["ended_by_user_id"] is not None else None
            new_expired_at = str(forward_row["expired_at"]) if forward_row["expired_at"] else None

            if new_status == "accepted":
                new_confirmed_by_user_id = new_confirmed_by_user_id
                new_rejected_at = None
                new_rejected_by_user_id = None
                new_cancelled_at = None
                new_cancelled_by_user_id = None
                new_ended_at = None
                new_ended_by_user_id = None
                new_expired_at = None
            elif new_status == "rejected":
                new_rejected_at = new_rejected_at or _utc_now_iso()
                new_cancelled_at = None
                new_cancelled_by_user_id = None
                new_ended_at = None
                new_ended_by_user_id = None
                new_expired_at = None
                new_confirmed_by_user_id = None
            elif new_status == "cancelled":
                new_cancelled_at = new_cancelled_at or _utc_now_iso()
                new_rejected_at = None
                new_rejected_by_user_id = None
                new_ended_at = None
                new_ended_by_user_id = None
                new_expired_at = None
                new_confirmed_by_user_id = None
            elif new_status == "ended":
                new_ended_at = new_ended_at or _utc_now_iso()
                new_rejected_at = None
                new_rejected_by_user_id = None
                new_cancelled_at = None
                new_cancelled_by_user_id = None
                new_expired_at = None
            elif new_status == "expired":
                new_expired_at = new_expired_at or _utc_now_iso()
                new_rejected_at = None
                new_rejected_by_user_id = None
                new_cancelled_at = None
                new_cancelled_by_user_id = None
                new_ended_at = None
                new_ended_by_user_id = None
            else:
                new_confirmed_by_user_id = None
                new_rejected_at = None
                new_rejected_by_user_id = None
                new_cancelled_at = None
                new_cancelled_by_user_id = None
                new_ended_at = None
                new_ended_by_user_id = None
                new_expired_at = None

            try:
                created_dt = _parse_iso_timestamp(new_created_at, field_name="created_at")
                confirmed_dt = (
                    _parse_iso_timestamp(new_confirmed_at, field_name="confirmed_at")
                    if new_confirmed_at
                    else None
                )
                rejected_dt = (
                    _parse_iso_timestamp(new_rejected_at, field_name="rejected_at")
                    if new_rejected_at
                    else None
                )
                cancelled_dt = (
                    _parse_iso_timestamp(new_cancelled_at, field_name="cancelled_at")
                    if new_cancelled_at
                    else None
                )
                ended_dt = (
                    _parse_iso_timestamp(new_ended_at, field_name="ended_at")
                    if new_ended_at
                    else None
                )
                expired_dt = (
                    _parse_iso_timestamp(new_expired_at, field_name="expired_at")
                    if new_expired_at
                    else None
                )
            except ValueError as exc:
                return RelationshipDecision(False, str(exc), "INVALID_TIMESTAMP")

            if confirmed_dt is not None and confirmed_dt < created_dt:
                return RelationshipDecision(
                    False,
                    "confirmed_at cannot be earlier than created_at.",
                    "INVALID_LIFECYCLE_TIMESTAMPS",
                )
            if rejected_dt is not None and rejected_dt < created_dt:
                return RelationshipDecision(
                    False,
                    "rejected_at cannot be earlier than created_at.",
                    "INVALID_LIFECYCLE_TIMESTAMPS",
                )
            if cancelled_dt is not None and cancelled_dt < created_dt:
                return RelationshipDecision(
                    False,
                    "cancelled_at cannot be earlier than created_at.",
                    "INVALID_LIFECYCLE_TIMESTAMPS",
                )
            if ended_dt is not None and ended_dt < created_dt:
                return RelationshipDecision(
                    False,
                    "ended_at cannot be earlier than created_at.",
                    "INVALID_LIFECYCLE_TIMESTAMPS",
                )
            if expired_dt is not None and expired_dt < created_dt:
                return RelationshipDecision(
                    False,
                    "expired_at cannot be earlier than created_at.",
                    "INVALID_LIFECYCLE_TIMESTAMPS",
                )
            if new_status == "accepted" and confirmed_dt is None:
                return RelationshipDecision(
                    False,
                    "Accepted relationships must include confirmed_at.",
                    "INVALID_LIFECYCLE_TIMESTAMPS",
                )
            if new_status == "ended":
                if current_status == "pending":
                    return RelationshipDecision(
                        False,
                        "Pending requests cannot be ended before they are accepted.",
                        "INVALID_STATUS_TRANSITION",
                    )
                if confirmed_dt is None:
                    return RelationshipDecision(
                        False,
                        "Ended relationships must preserve a confirmation timestamp.",
                        "INVALID_LIFECYCLE_TIMESTAMPS",
                    )
                if ended_dt is not None and ended_dt < confirmed_dt:
                    return RelationshipDecision(
                        False,
                        "ended_at cannot be earlier than confirmed_at.",
                        "INVALID_LIFECYCLE_TIMESTAMPS",
                    )
            if new_status == "expired" and confirmed_dt is not None and expired_dt is not None and expired_dt < confirmed_dt:
                return RelationshipDecision(
                    False,
                    "expired_at cannot be earlier than confirmed_at.",
                    "INVALID_LIFECYCLE_TIMESTAMPS",
                )

            base_metadata = self._metadata_from_row(forward_row)
            if metadata is not None:
                base_metadata = metadata
            base_metadata["request_id"] = request_id
            base_metadata["initiator_id"] = new_subject_id
            metadata_type_config = (
                base_metadata.get("type_config")
                if isinstance(base_metadata.get("type_config"), dict)
                else base_metadata.get("attributes")
                if isinstance(base_metadata.get("attributes"), dict)
                else rel_def.config
            )
            normalized_type_config = self._normalize_type_config(metadata_type_config)
            base_metadata["type_config"] = normalized_type_config.to_storage_dict()
            base_metadata["attributes"] = normalized_type_config.to_legacy_attributes()
            serialized_metadata = json.dumps(base_metadata, sort_keys=True)

            conn.execute("BEGIN")
            conn.execute(
                """
                UPDATE relationships
                SET subject_id=?, relationship_type=?, object_id=?, status=?, created_at=?, confirmed_at=?, confirmed_by_user_id=?, rejected_at=?, rejected_by_user_id=?, cancelled_at=?, cancelled_by_user_id=?, ended_at=?, ended_by_user_id=?, expired_at=?, lifecycle_status=?, request_id=?, initiator_id=?, metadata=?
                WHERE id=?
                """,
                (
                    new_subject_id,
                    new_relationship_type,
                    new_object_id,
                    self._legacy_status_for(new_status),
                    new_created_at,
                    new_confirmed_at,
                    new_confirmed_by_user_id,
                    new_rejected_at,
                    new_rejected_by_user_id,
                    new_cancelled_at,
                    new_cancelled_by_user_id,
                    new_ended_at,
                    new_ended_by_user_id,
                    new_expired_at,
                    new_status,
                    request_id,
                    new_subject_id,
                    serialized_metadata,
                    forward_row["id"],
                ),
            )
            conn.execute(
                """
                UPDATE relationships
                SET subject_id=?, relationship_type=?, object_id=?, status=?, created_at=?, confirmed_at=?, confirmed_by_user_id=?, rejected_at=?, rejected_by_user_id=?, cancelled_at=?, cancelled_by_user_id=?, ended_at=?, ended_by_user_id=?, expired_at=?, lifecycle_status=?, request_id=?, initiator_id=?, metadata=?
                WHERE id=?
                """,
                (
                    new_object_id,
                    rel_def.reverse_type,
                    new_subject_id,
                    self._legacy_status_for(new_status),
                    new_created_at,
                    new_confirmed_at,
                    new_confirmed_by_user_id,
                    new_rejected_at,
                    new_rejected_by_user_id,
                    new_cancelled_at,
                    new_cancelled_by_user_id,
                    new_ended_at,
                    new_ended_by_user_id,
                    new_expired_at,
                    new_status,
                    request_id,
                    new_subject_id,
                    serialized_metadata,
                    reverse_row["id"],
                ),
            )
            conn.commit()
            return RelationshipDecision(True, "Relationship request updated.", "REQUEST_UPDATED", request_id=request_id)

    def admin_reset_relationship_history_for_user(self, *, user_id: int) -> RelationshipDecision:
        with self._connect() as conn:
            rows_deleted = conn.execute(
                "DELETE FROM relationships WHERE subject_id = ? OR object_id = ?",
                (user_id, user_id),
            ).rowcount
            conn.commit()

        if rows_deleted <= 0:
            return RelationshipDecision(
                True,
                "No relationship history was found for that user.",
                "NO_HISTORY_FOUND",
            )

        return RelationshipDecision(
            True,
            f"Deleted {rows_deleted} relationship rows for the selected user.",
            "HISTORY_RESET",
        )

    def end_all_relationships_for_user(self, *, user_id: int) -> RelationshipBulkEndResult:
        with self._connect() as conn:
            pairs = self._find_pairs_for_user_by_status(conn, user_id=user_id, status="accepted")
            if not pairs:
                return RelationshipBulkEndResult(ended_pairs=0, request_ids=[])

            request_ids: list[str] = []
            conn.execute("BEGIN")
            now = _utc_now_iso()
            for request_id, rows in pairs:
                conn.execute(
                    """
                    UPDATE relationships
                    SET status='rejected',
                        lifecycle_status='ended',
                        confirmed_at=NULL,
                        confirmed_by_user_id=NULL,
                        ended_at=?,
                        ended_by_user_id=?,
                        cancelled_at=NULL,
                        cancelled_by_user_id=NULL,
                        rejected_at=NULL,
                        rejected_by_user_id=NULL,
                        expired_at=NULL
                    WHERE id IN (?, ?)
                    """,
                    (now, user_id, rows[0]["id"], rows[1]["id"]),
                )
                request_ids.append(request_id)
            conn.commit()
        return RelationshipBulkEndResult(ended_pairs=len(request_ids), request_ids=request_ids)

    def _finalize_request(self, *, request_id: str, confirmer_id: int, decision: RelationshipStatus) -> RelationshipDecision:
        with self._connect() as conn:
            rows = self._find_by_request_id(conn, request_id)
            if len(rows) != 2:
                return RelationshipDecision(False, "Relationship pair could not be found.", "PAIR_NOT_FOUND")
            if any(self._status_from_row(row) != "pending" for row in rows):
                return RelationshipDecision(False, "Relationship is not pending.", "NOT_PENDING")

            initiator_id = self._initiator_id_from_row(rows[0])
            if confirmer_id == initiator_id:
                return RelationshipDecision(False, "Initiator cannot confirm their own request.", "CONFIRMATION_NOT_ALLOWED")

            if confirmer_id not in {rows[0]["subject_id"], rows[0]["object_id"]}:
                return RelationshipDecision(False, "You are not part of this relationship.", "NOT_PARTICIPANT")

            confirmed_at = _utc_now_iso() if decision == "accepted" else None
            rejected_at = _utc_now_iso() if decision == "rejected" else None
            conn.execute("BEGIN")
            conn.execute(
                """
                UPDATE relationships
                SET status=?,
                    lifecycle_status=?,
                    confirmed_at=?,
                    confirmed_by_user_id=?,
                    rejected_at=?,
                    rejected_by_user_id=?,
                    cancelled_at=NULL,
                    cancelled_by_user_id=NULL,
                    ended_at=NULL,
                    ended_by_user_id=NULL,
                    expired_at=NULL
                WHERE id IN (?, ?)
                """,
                (
                    self._legacy_status_for(decision),
                    decision,
                    confirmed_at,
                    confirmer_id if decision == "accepted" else None,
                    rejected_at,
                    confirmer_id if decision == "rejected" else None,
                    rows[0]["id"],
                    rows[1]["id"],
                ),
            )
            conn.commit()
            return RelationshipDecision(True, f"Relationship {decision}.", "REQUEST_FINALIZED", request_id=request_id)

    def _finalize_request_for_users(
        self,
        *,
        initiator_id: int,
        target_id: int,
        decision: RelationshipStatus,
    ) -> RelationshipDecision:
        with self._connect() as conn:
            pairs = self._find_pending_pairs_for_users(conn, initiator_id=initiator_id, target_id=target_id)
            if not pairs:
                return RelationshipDecision(False, "No pending request found for that user.", "PENDING_REQUEST_NOT_FOUND")
            if len(pairs) > 1:
                return RelationshipDecision(
                    False,
                    "Multiple pending requests found for that user. Use relationship ID to disambiguate.",
                    "MULTIPLE_PENDING_REQUESTS",
                )

            request_id, _rows = pairs[0]
            return self._finalize_request(request_id=request_id, confirmer_id=target_id, decision=decision)

    def list_relationships(
        self,
        *,
        user_id: int,
        status: RelationshipStatus | None = None,
        relationship_type: str | None = None,
        direction: Literal["outgoing", "incoming", "all"] = "all",
    ) -> list[RelationshipRow]:
        clauses: list[str] = []
        params: list[Any] = []

        if direction == "outgoing":
            clauses.append("subject_id = ?")
            params.append(user_id)
        elif direction == "incoming":
            clauses.append("object_id = ?")
            params.append(user_id)
        else:
            clauses.append("(subject_id = ? OR object_id = ?)")
            params.extend([user_id, user_id])

        if status is not None:
            clauses.append(f"{self._effective_status_sql()} = ?")
            params.append(status)
        if relationship_type is not None:
            clauses.append("relationship_type = ?")
            params.append(relationship_type)

        query = "SELECT * FROM relationships WHERE " + " AND ".join(clauses) + " ORDER BY created_at DESC"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._to_row(row) for row in rows]

    def debug_relationships(
        self,
        *,
        user_id: int | None = None,
        request_id: str | None = None,
    ) -> list[RelationshipRow]:
        clauses: list[str] = []
        params: list[Any] = []

        if user_id is not None:
            clauses.append("(subject_id = ? OR object_id = ?)")
            params.extend([user_id, user_id])

        if request_id is not None:
            clauses.append("request_id = ?")
            params.append(request_id)

        where_sql = ""
        if clauses:
            where_sql = " WHERE " + " AND ".join(clauses)

        with self._connect() as conn:
            rows = conn.execute(f"SELECT * FROM relationships{where_sql} ORDER BY id ASC", params).fetchall()
        return [self._to_row(row) for row in rows]

    def list_relationship_records(
        self,
        *,
        user_id: int | None = None,
        request_id: str | None = None,
        status: RelationshipStatus | None = None,
        relationship_type: str | None = None,
    ) -> list[RelationshipRecord]:
        if request_id is not None:
            rows = self.debug_relationships(request_id=request_id)
            perspective_user_id = user_id
        elif user_id is not None:
            rows = self.list_relationships(
                user_id=user_id,
                status=status,
                relationship_type=relationship_type,
                direction="all",
            )
            perspective_user_id = user_id
        else:
            rows = self.debug_relationships()
            if status is not None:
                rows = [row for row in rows if row.status == status]
            if relationship_type is not None:
                rows = [row for row in rows if row.relationship_type == relationship_type]
            perspective_user_id = None
        return self._build_relationship_records(rows=rows, perspective_user_id=perspective_user_id)

    def build_family_tree(self, *, user_id: int, max_depth: int = 3) -> list[FamilyTreeEntry]:
        normalized_depth = max(1, min(max_depth, 5))
        entries: list[FamilyTreeEntry] = []
        queued_users: list[tuple[int, int]] = [(user_id, 0)]
        visited_users: set[int] = {user_id}
        seen_request_ids: set[str] = set()

        while queued_users:
            current_user_id, current_depth = queued_users.pop(0)
            if current_depth >= normalized_depth:
                continue

            records = self.list_relationship_records(user_id=current_user_id, status="accepted")
            for record in records:
                request_id = record.request_id
                if isinstance(request_id, str) and request_id:
                    if request_id in seen_request_ids:
                        continue
                    seen_request_ids.add(request_id)

                partner_id = record.object_id if record.subject_id == current_user_id else record.subject_id
                entries.append(
                    FamilyTreeEntry(
                        depth=current_depth + 1,
                        source_user_id=current_user_id,
                        target_user_id=partner_id,
                        relationship_type=record.relationship_type,
                        reverse_relationship_type=record.reverse_relationship_type,
                        status=record.status,
                        request_id=record.request_id,
                        created_at=record.created_at,
                    )
                )

                if partner_id not in visited_users:
                    visited_users.add(partner_id)
                    queued_users.append((partner_id, current_depth + 1))

        entries.sort(key=lambda entry: (entry.depth, entry.created_at, entry.request_id or ""))
        return entries

    def import_legacy_adoption_relationships(self, *, legacy_db_path: str) -> LegacyImportResult:
        scanned_rows = 0
        imported_pairs = 0
        skipped_rows = 0
        skipped_ended = 0
        skipped_inactive_status = 0
        skipped_duplicate = 0
        type_def = self.relationship_types["owns_pet"]

        logger.info("Starting legacy adoption import from %s into %s", legacy_db_path, self.db_path)
        with sqlite3.connect(str(legacy_db_path)) as legacy_conn, self._connect() as conn:
            legacy_conn.row_factory = sqlite3.Row
            legacy_rows = legacy_conn.execute(
                """
                SELECT id, owner_id, pet_id, start_time, end_time, status
                FROM adoption_relationships
                ORDER BY id ASC
                """
            ).fetchall()
            logger.info("Loaded %s legacy adoption rows for import processing", len(legacy_rows))

            for row in legacy_rows:
                scanned_rows += 1
                legacy_id = int(row["id"])
                legacy_status = str(row["status"] or "").strip().lower()
                if row["end_time"] is not None:
                    skipped_rows += 1
                    skipped_ended += 1
                    logger.info(
                        "Skipping legacy row id=%s owner_id=%s pet_id=%s reason=end_time_set end_time=%s",
                        legacy_id,
                        row["owner_id"],
                        row["pet_id"],
                        row["end_time"],
                    )
                    continue

                if legacy_status in {"ended", "deleted", "rejected"}:
                    skipped_rows += 1
                    skipped_inactive_status += 1
                    logger.info(
                        "Skipping legacy row id=%s owner_id=%s pet_id=%s reason=inactive_status status=%s",
                        legacy_id,
                        row["owner_id"],
                        row["pet_id"],
                        legacy_status,
                    )
                    continue

                owner_id = int(row["owner_id"])
                pet_id = int(row["pet_id"])

                if self._has_duplicate(conn, owner_id, "owns_pet", pet_id, type_def.reverse_type):
                    skipped_rows += 1
                    skipped_duplicate += 1
                    logger.info(
                        "Skipping legacy row id=%s owner_id=%s pet_id=%s reason=duplicate",
                        legacy_id,
                        owner_id,
                        pet_id,
                    )
                    continue

                request_id = self._generate_relationship_id(conn)
                created_at = datetime.fromtimestamp(int(row["start_time"]), tz=timezone.utc).isoformat()
                metadata = json.dumps(
                    {
                        "request_id": request_id,
                        "initiator_id": owner_id,
                        "import_source": "legacy_adoption_relationships",
                        "legacy_relationship_id": legacy_id,
                        "type_config": type_def.config.to_storage_dict(),
                        "attributes": {"temporary": False, "active": True},
                    },
                    sort_keys=True,
                )

                conn.execute(
                    """
                    INSERT INTO relationships
                    (subject_id, relationship_type, object_id, status, created_at, confirmed_at, lifecycle_status, request_id, initiator_id, metadata)
                    VALUES (?, ?, ?, 'accepted', ?, ?, 'accepted', ?, ?, ?)
                    """,
                    (owner_id, "owns_pet", pet_id, created_at, created_at, request_id, owner_id, metadata),
                )
                conn.execute(
                    """
                    INSERT INTO relationships
                    (subject_id, relationship_type, object_id, status, created_at, confirmed_at, lifecycle_status, request_id, initiator_id, metadata)
                    VALUES (?, ?, ?, 'accepted', ?, ?, 'accepted', ?, ?, ?)
                    """,
                    (pet_id, type_def.reverse_type, owner_id, created_at, created_at, request_id, owner_id, metadata),
                )
                imported_pairs += 1
                logger.info(
                    "Imported legacy row id=%s owner_id=%s pet_id=%s request_id=%s",
                    legacy_id,
                    owner_id,
                    pet_id,
                    request_id,
                )

            conn.commit()

        logger.info(
            "Legacy adoption import complete: scanned_rows=%s imported_pairs=%s skipped_rows=%s skipped_end_time=%s skipped_inactive_status=%s skipped_duplicate=%s",
            scanned_rows,
            imported_pairs,
            skipped_rows,
            skipped_ended,
            skipped_inactive_status,
            skipped_duplicate,
        )
        return LegacyImportResult(scanned_rows=scanned_rows, imported_pairs=imported_pairs, skipped_rows=skipped_rows)

    def _has_duplicate(
        self,
        conn: sqlite3.Connection,
        subject_id: int,
        relationship_type: str,
        object_id: int,
        reverse_type: str,
        *,
        exclude_request_id: str | None = None,
    ) -> bool:
        now = _utc_now_iso()
        sql = """
            SELECT 1
            FROM relationships
            WHERE COALESCE(lifecycle_status, status) IN ('pending','accepted')
              AND (expires_at IS NULL OR expires_at >= ?)
        """
        params: list[Any] = [now]
        if exclude_request_id is not None:
            sql += " AND request_id != ?"
            params.append(exclude_request_id)
        sql += """
              AND (
                (subject_id = ? AND relationship_type = ? AND object_id = ?)
                OR
                (subject_id = ? AND relationship_type = ? AND object_id = ?)
              )
            LIMIT 1
            """
        params.extend([subject_id, relationship_type, object_id, object_id, reverse_type, subject_id])
        existing = conn.execute(sql, params).fetchone()
        return existing is not None

    def _has_conflict_exclusive(
        self,
        conn: sqlite3.Connection,
        subject_id: int,
        object_id: int,
        relationship_type: str,
        *,
        exclude_request_id: str | None = None,
    ) -> bool:
        sql = """
            SELECT 1
            FROM relationships
            WHERE COALESCE(lifecycle_status, status) = 'accepted'
              AND relationship_type = ?
        """
        params: list[Any] = [relationship_type]
        if exclude_request_id is not None:
            sql += " AND request_id != ?"
            params.append(exclude_request_id)
        sql += """
              AND (
                (subject_id = ? AND object_id != ?)
                OR
                (subject_id = ? AND object_id != ?)
              )
            LIMIT 1
            """
        params.extend([subject_id, object_id, object_id, subject_id])
        existing = conn.execute(sql, params).fetchone()
        return existing is not None

    def _find_by_request_id(self, conn: sqlite3.Connection, request_id: str) -> list[sqlite3.Row]:
        return conn.execute(
            "SELECT * FROM relationships WHERE request_id = ? ORDER BY id ASC",
            (request_id,),
        ).fetchall()

    def _generate_relationship_id(self, conn: sqlite3.Connection) -> str:
        row_id = conn.execute(
            "INSERT INTO relationship_request_ids (relationship_id, created_at) VALUES (NULL, ?)",
            (_utc_now_iso(),),
        ).lastrowid
        relationship_id = f"REL-{int(row_id):06d}"
        conn.execute(
            "UPDATE relationship_request_ids SET relationship_id = ? WHERE sequence_id = ?",
            (relationship_id, row_id),
        )
        return relationship_id

    def _find_pending_pairs_for_users(
        self,
        conn: sqlite3.Connection,
        *,
        initiator_id: int,
        target_id: int,
    ) -> list[tuple[str, list[sqlite3.Row]]]:
        return self._find_pairs_for_users_by_status(
            conn,
            initiator_id=initiator_id,
            target_id=target_id,
            status="pending",
        )

    def _find_pairs_for_users_by_status(
        self,
        conn: sqlite3.Connection,
        *,
        initiator_id: int,
        target_id: int,
        status: RelationshipStatus,
        relationship_type: str | None = None,
    ) -> list[tuple[str, list[sqlite3.Row]]]:
        params: list[Any] = [status, initiator_id, target_id, target_id, initiator_id]
        rows = conn.execute(
            f"""
            SELECT * FROM relationships
            WHERE {self._effective_status_sql()} = ?
              AND (
                (subject_id = ? AND object_id = ?)
                OR
                (subject_id = ? AND object_id = ?)
              )
            ORDER BY created_at DESC, id DESC
            """,
            params,
        ).fetchall()

        by_request_id: dict[str, list[sqlite3.Row]] = {}
        for row in rows:
            request_id = self._request_id_from_row(row)
            if not isinstance(request_id, str) or not request_id:
                continue
            by_request_id.setdefault(request_id, []).append(row)

        valid_pairs: list[tuple[str, list[sqlite3.Row]]] = []
        for request_id, pair_rows in by_request_id.items():
            if len(pair_rows) != 2:
                continue
            initiator = self._initiator_id_from_row(pair_rows[0])
            if initiator != initiator_id:
                continue
            if relationship_type and relationship_type not in {str(pair_rows[0]["relationship_type"]), str(pair_rows[1]["relationship_type"])}:
                continue
            valid_pairs.append((request_id, pair_rows))
        return valid_pairs

    def _find_pairs_for_user_by_status(
        self,
        conn: sqlite3.Connection,
        *,
        user_id: int,
        status: RelationshipStatus,
    ) -> list[tuple[str, list[sqlite3.Row]]]:
        rows = conn.execute(
            """
            SELECT * FROM relationships
            WHERE COALESCE(lifecycle_status, status) = ?
              AND (subject_id = ? OR object_id = ?)
            ORDER BY created_at DESC, id DESC
            """,
            (status, user_id, user_id),
        ).fetchall()

        by_request_id: dict[str, list[sqlite3.Row]] = {}
        for row in rows:
            request_id = self._request_id_from_row(row)
            if not isinstance(request_id, str) or not request_id:
                continue
            by_request_id.setdefault(request_id, []).append(row)

        return [(request_id, pair_rows) for request_id, pair_rows in by_request_id.items() if len(pair_rows) == 2]

    def _build_relationship_records(
        self,
        *,
        rows: list[RelationshipRow],
        perspective_user_id: int | None,
    ) -> list[RelationshipRecord]:
        grouped: dict[str, list[RelationshipRow]] = {}
        ungrouped: list[RelationshipRow] = []

        for row in rows:
            if row.request_id:
                grouped.setdefault(row.request_id, []).append(row)
            else:
                ungrouped.append(row)

        records: list[RelationshipRecord] = []
        for request_id, pair_rows in grouped.items():
            oriented_row = self._select_record_orientation(pair_rows, perspective_user_id=perspective_user_id)
            counterpart_row = next((row for row in pair_rows if row.id != oriented_row.id), None)
            records.append(
                RelationshipRecord(
                    id=min(row.id for row in pair_rows),
                    request_id=request_id,
                    initiator_id=oriented_row.initiator_id,
                    status=oriented_row.status,
                    created_at=oriented_row.created_at,
                    confirmed_at=oriented_row.confirmed_at,
                    confirmed_by_user_id=oriented_row.confirmed_by_user_id,
                    rejected_at=oriented_row.rejected_at,
                    rejected_by_user_id=oriented_row.rejected_by_user_id,
                    cancelled_at=oriented_row.cancelled_at,
                    cancelled_by_user_id=oriented_row.cancelled_by_user_id,
                    ended_at=oriented_row.ended_at,
                    ended_by_user_id=oriented_row.ended_by_user_id,
                    expired_at=oriented_row.expired_at,
                    expires_at=oriented_row.expires_at,
                    subject_id=oriented_row.subject_id,
                    relationship_type=oriented_row.relationship_type,
                    object_id=oriented_row.object_id,
                    reverse_relationship_type=counterpart_row.relationship_type if counterpart_row is not None else None,
                    metadata=oriented_row.metadata,
                    row_ids=tuple(sorted(row.id for row in pair_rows)),
                )
            )

        for row in ungrouped:
            records.append(
                RelationshipRecord(
                    id=row.id,
                    request_id=None,
                    initiator_id=row.initiator_id,
                    status=row.status,
                    created_at=row.created_at,
                    confirmed_at=row.confirmed_at,
                    confirmed_by_user_id=row.confirmed_by_user_id,
                    rejected_at=row.rejected_at,
                    rejected_by_user_id=row.rejected_by_user_id,
                    cancelled_at=row.cancelled_at,
                    cancelled_by_user_id=row.cancelled_by_user_id,
                    ended_at=row.ended_at,
                    ended_by_user_id=row.ended_by_user_id,
                    expired_at=row.expired_at,
                    expires_at=row.expires_at,
                    subject_id=row.subject_id,
                    relationship_type=row.relationship_type,
                    object_id=row.object_id,
                    reverse_relationship_type=None,
                    metadata=row.metadata,
                    row_ids=(row.id,),
                )
            )

        records.sort(key=lambda row: (row.created_at, row.row_ids[0]), reverse=True)
        return records

    @staticmethod
    def _select_record_orientation(rows: list[RelationshipRow], *, perspective_user_id: int | None) -> RelationshipRow:
        if perspective_user_id is not None:
            perspective_row = next((row for row in rows if row.subject_id == perspective_user_id), None)
            if perspective_row is not None:
                return perspective_row

        initiator_row = next(
            (row for row in rows if row.initiator_id is not None and row.subject_id == row.initiator_id),
            None,
        )
        if initiator_row is not None:
            return initiator_row

        return sorted(rows, key=lambda row: row.id)[0]

    def _metadata_from_row(self, row: sqlite3.Row) -> dict[str, Any]:
        return self._metadata_from_raw(row["metadata"])

    @staticmethod
    def _effective_status_sql() -> str:
        return "COALESCE(lifecycle_status, status)"

    @staticmethod
    def _legacy_status_for(status: RelationshipStatus) -> LegacyRelationshipStatus:
        if status == "pending":
            return "pending"
        if status == "accepted":
            return "accepted"
        return "rejected"

    def _status_from_row(self, row: sqlite3.Row) -> RelationshipStatus:
        lifecycle_status = row["lifecycle_status"] if "lifecycle_status" in row.keys() else None
        if isinstance(lifecycle_status, str) and lifecycle_status:
            return lifecycle_status  # type: ignore[return-value]
        return row["status"]  # type: ignore[return-value]

    def _request_id_from_row(self, row: sqlite3.Row) -> str | None:
        value = row["request_id"] if "request_id" in row.keys() else None
        if isinstance(value, str) and value:
            return value
        metadata_request_id = self._metadata_from_row(row).get("request_id")
        return metadata_request_id if isinstance(metadata_request_id, str) and metadata_request_id else None

    def _initiator_id_from_row(self, row: sqlite3.Row) -> int | None:
        value = row["initiator_id"] if "initiator_id" in row.keys() else None
        if value is not None:
            try:
                return int(value)
            except (TypeError, ValueError):
                pass
        metadata_initiator_id = self._metadata_from_row(row).get("initiator_id")
        try:
            return int(metadata_initiator_id) if metadata_initiator_id is not None else None
        except (TypeError, ValueError):
            return None

    def _metadata_from_raw(self, raw: Any) -> dict[str, Any]:
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}

    def _normalize_type_config(
        self,
        config: RelationshipTypeConfig | dict[str, Any] | None,
    ) -> RelationshipTypeConfig:
        return RelationshipTypeConfig.from_value(config)

    def _normalize_type_attributes(self, attributes: dict[str, Any] | None) -> dict[str, bool]:
        return self._normalize_type_config(attributes).to_legacy_attributes()

    def _to_row(self, row: sqlite3.Row) -> RelationshipRow:
        return RelationshipRow(
            id=int(row["id"]),
            subject_id=int(row["subject_id"]),
            relationship_type=str(row["relationship_type"]),
            object_id=int(row["object_id"]),
            request_id=self._request_id_from_row(row),
            initiator_id=self._initiator_id_from_row(row),
            status=self._status_from_row(row),
            created_at=str(row["created_at"]),
            confirmed_at=row["confirmed_at"],
            confirmed_by_user_id=int(row["confirmed_by_user_id"]) if row["confirmed_by_user_id"] is not None else None,
            rejected_at=str(row["rejected_at"]) if row["rejected_at"] else None,
            rejected_by_user_id=int(row["rejected_by_user_id"]) if row["rejected_by_user_id"] is not None else None,
            cancelled_at=str(row["cancelled_at"]) if row["cancelled_at"] else None,
            cancelled_by_user_id=int(row["cancelled_by_user_id"]) if row["cancelled_by_user_id"] is not None else None,
            ended_at=str(row["ended_at"]) if row["ended_at"] else None,
            ended_by_user_id=int(row["ended_by_user_id"]) if row["ended_by_user_id"] is not None else None,
            expired_at=str(row["expired_at"]) if row["expired_at"] else None,
            expires_at=str(row["expires_at"]) if row["expires_at"] else None,
            metadata=self._metadata_from_row(row),
        )

    def _backfill_lifecycle_status_column(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            UPDATE relationships
            SET lifecycle_status = status
            WHERE lifecycle_status IS NULL OR lifecycle_status = ''
            """
        )

    def _backfill_request_identity_columns(self, conn: sqlite3.Connection) -> None:
        rows = conn.execute(
            """
            SELECT id, request_id, initiator_id, metadata
            FROM relationships
            WHERE request_id IS NULL OR initiator_id IS NULL
            """
        ).fetchall()
        for row in rows:
            metadata = self._metadata_from_row(row)
            request_id = row["request_id"] if row["request_id"] else metadata.get("request_id")
            initiator_id = row["initiator_id"] if row["initiator_id"] is not None else metadata.get("initiator_id")
            if request_id is None and initiator_id is None:
                continue
            conn.execute(
                "UPDATE relationships SET request_id = COALESCE(request_id, ?), initiator_id = COALESCE(initiator_id, ?) WHERE id = ?",
                (request_id, initiator_id, row["id"]),
            )

    def cleanup_expired_relationships(self) -> int:
        """Mark expired temporary relationships in place.

        Expired rows remain in history with lifecycle_status='expired' so audit/read paths
        can still inspect them later. Returns the number of directional rows transitioned.
        """
        now = _utc_now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                UPDATE relationships
                SET status = 'rejected',
                    lifecycle_status = 'expired',
                    expired_at = ?,
                    rejected_at = NULL,
                    rejected_by_user_id = NULL,
                    cancelled_at = NULL,
                    cancelled_by_user_id = NULL,
                    ended_at = NULL,
                    ended_by_user_id = NULL
                WHERE expires_at IS NOT NULL
                  AND expires_at < ?
                  AND COALESCE(lifecycle_status, status) != 'expired'
                """,
                (now, now),
            )
            count = cursor.rowcount
            conn.commit()
            return count
