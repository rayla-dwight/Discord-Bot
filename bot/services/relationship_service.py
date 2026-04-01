from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

RelationshipStatus = Literal["pending", "accepted", "rejected"]


@dataclass(frozen=True, slots=True)
class RelationshipTypeDef:
    reverse_type: str
    exclusive: bool = False
    allow_self: bool = False
    creatable: bool = True


RELATIONSHIP_TYPES: dict[str, RelationshipTypeDef] = {
    "owns_pet": RelationshipTypeDef(reverse_type="owned_by", creatable=True),
    "owned_by": RelationshipTypeDef(reverse_type="owns_pet", creatable=False),
    "significant_other": RelationshipTypeDef(
        reverse_type="significant_other",
        exclusive=True,
        allow_self=False,
        creatable=True,
    ),
}


@dataclass(frozen=True, slots=True)
class RelationshipDecision:
    allowed: bool
    reason: str
    reason_code: str
    request_id: str | None = None


@dataclass(frozen=True, slots=True)
class RelationshipRow:
    id: int
    subject_id: int
    relationship_type: str
    object_id: int
    status: RelationshipStatus
    created_at: str
    confirmed_at: str | None
    metadata: dict[str, Any]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class RelationshipService:
    def __init__(self, *, db_path: str = "relationships.sqlite3") -> None:
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _initialize(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS relationships (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    subject_id INTEGER NOT NULL,
                    relationship_type TEXT NOT NULL,
                    object_id INTEGER NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('pending','accepted','rejected')),
                    created_at TEXT NOT NULL,
                    confirmed_at TEXT,
                    metadata TEXT
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_relationships_subject ON relationships(subject_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_relationships_object ON relationships(object_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_relationships_sub_type_status ON relationships(subject_id, relationship_type, status)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_relationships_obj_type_status ON relationships(object_id, relationship_type, status)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_relationships_status ON relationships(status)"
            )

    def create_request(
        self,
        *,
        subject_id: int,
        relationship_type: str,
        object_id: int,
        metadata: dict[str, Any] | None = None,
    ) -> RelationshipDecision:
        rel = RELATIONSHIP_TYPES.get(relationship_type)
        if rel is None:
            return RelationshipDecision(False, "Unknown relationship type.", "UNKNOWN_RELATIONSHIP_TYPE")
        if not rel.creatable:
            return RelationshipDecision(False, "This relationship direction is not creatable.", "INVALID_DIRECTION")
        if subject_id == object_id and not rel.allow_self:
            return RelationshipDecision(False, "Self relationships are not allowed.", "SELF_RELATIONSHIP_INVALID")

        with self._connect() as conn:
            if self._has_duplicate(conn, subject_id, relationship_type, object_id, rel.reverse_type):
                return RelationshipDecision(False, "A pending or accepted relationship already exists.", "DUPLICATE_RELATIONSHIP")

            if rel.exclusive and self._has_conflict_exclusive(conn, subject_id, object_id, relationship_type):
                return RelationshipDecision(False, "This relationship type is exclusive.", "EXCLUSIVE_CONFLICT")

            now = _utc_now_iso()
            request_id = str(uuid.uuid4())
            base_metadata = dict(metadata or {})
            base_metadata["request_id"] = request_id
            base_metadata["initiator_id"] = subject_id
            serialized = json.dumps(base_metadata, sort_keys=True)

            conn.execute("BEGIN")
            conn.execute(
                """
                INSERT INTO relationships
                (subject_id, relationship_type, object_id, status, created_at, confirmed_at, metadata)
                VALUES (?, ?, ?, 'pending', ?, NULL, ?)
                """,
                (subject_id, relationship_type, object_id, now, serialized),
            )
            conn.execute(
                """
                INSERT INTO relationships
                (subject_id, relationship_type, object_id, status, created_at, confirmed_at, metadata)
                VALUES (?, ?, ?, 'pending', ?, NULL, ?)
                """,
                (object_id, rel.reverse_type, subject_id, now, serialized),
            )
            conn.commit()
            return RelationshipDecision(True, "Relationship request created.", "REQUEST_CREATED", request_id=request_id)

    def accept_request(self, *, request_id: str, confirmer_id: int) -> RelationshipDecision:
        return self._finalize_request(request_id=request_id, confirmer_id=confirmer_id, decision="accepted")

    def reject_request(self, *, request_id: str, confirmer_id: int) -> RelationshipDecision:
        return self._finalize_request(request_id=request_id, confirmer_id=confirmer_id, decision="rejected")

    def _finalize_request(self, *, request_id: str, confirmer_id: int, decision: RelationshipStatus) -> RelationshipDecision:
        with self._connect() as conn:
            rows = self._find_by_request_id(conn, request_id)
            if len(rows) != 2:
                return RelationshipDecision(False, "Relationship pair could not be found.", "PAIR_NOT_FOUND")
            if any(row["status"] != "pending" for row in rows):
                return RelationshipDecision(False, "Relationship is not pending.", "NOT_PENDING")

            initiator_id = self._metadata_from_row(rows[0]).get("initiator_id")
            if confirmer_id == initiator_id:
                return RelationshipDecision(False, "Initiator cannot confirm their own request.", "CONFIRMATION_NOT_ALLOWED")

            if confirmer_id not in {rows[0]["subject_id"], rows[0]["object_id"]}:
                return RelationshipDecision(False, "You are not part of this relationship.", "NOT_PARTICIPANT")

            confirmed_at = _utc_now_iso() if decision == "accepted" else None
            conn.execute("BEGIN")
            conn.execute(
                "UPDATE relationships SET status=?, confirmed_at=? WHERE id IN (?, ?)",
                (decision, confirmed_at, rows[0]["id"], rows[1]["id"]),
            )
            conn.commit()
            return RelationshipDecision(True, f"Relationship {decision}.", "REQUEST_FINALIZED", request_id=request_id)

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
            clauses.append("status = ?")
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
            clauses.append("metadata LIKE ?")
            params.append(f'%"request_id": "{request_id}"%')

        where_sql = ""
        if clauses:
            where_sql = " WHERE " + " AND ".join(clauses)

        with self._connect() as conn:
            rows = conn.execute(f"SELECT * FROM relationships{where_sql} ORDER BY id ASC", params).fetchall()
        return [self._to_row(row) for row in rows]

    def _has_duplicate(
        self,
        conn: sqlite3.Connection,
        subject_id: int,
        relationship_type: str,
        object_id: int,
        reverse_type: str,
    ) -> bool:
        existing = conn.execute(
            """
            SELECT 1
            FROM relationships
            WHERE status IN ('pending','accepted')
              AND (
                (subject_id = ? AND relationship_type = ? AND object_id = ?)
                OR
                (subject_id = ? AND relationship_type = ? AND object_id = ?)
              )
            LIMIT 1
            """,
            (subject_id, relationship_type, object_id, object_id, reverse_type, subject_id),
        ).fetchone()
        return existing is not None

    def _has_conflict_exclusive(
        self,
        conn: sqlite3.Connection,
        subject_id: int,
        object_id: int,
        relationship_type: str,
    ) -> bool:
        existing = conn.execute(
            """
            SELECT 1
            FROM relationships
            WHERE status = 'accepted'
              AND relationship_type = ?
              AND (
                (subject_id = ? AND object_id != ?)
                OR
                (subject_id = ? AND object_id != ?)
              )
            LIMIT 1
            """,
            (relationship_type, subject_id, object_id, object_id, subject_id),
        ).fetchone()
        return existing is not None

    def _find_by_request_id(self, conn: sqlite3.Connection, request_id: str) -> list[sqlite3.Row]:
        return conn.execute(
            "SELECT * FROM relationships WHERE metadata LIKE ? ORDER BY id ASC",
            (f'%"request_id": "{request_id}"%',),
        ).fetchall()

    def _metadata_from_row(self, row: sqlite3.Row) -> dict[str, Any]:
        raw = row["metadata"]
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}

    def _to_row(self, row: sqlite3.Row) -> RelationshipRow:
        return RelationshipRow(
            id=int(row["id"]),
            subject_id=int(row["subject_id"]),
            relationship_type=str(row["relationship_type"]),
            object_id=int(row["object_id"]),
            status=row["status"],
            created_at=str(row["created_at"]),
            confirmed_at=row["confirmed_at"],
            metadata=self._metadata_from_row(row),
        )
