# EevieTheFox
#
# Adoption Bot
# Relationship Administration Service
# This module hosts administrative functions to be used by relationship modules

#********** TO DO **********#
# import dependencies
# create data class?

#********** Imports **********#
from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import discord


#********** Response String Arrays **********#
VALID_REQUEST_STATUSES: set[str] = {
    "pending",
    "accepted",
    "rejected",
    "cancelled",
    "ended",
    "expired",
}

VALID_CONFIRMED_AT_MODES: set[str] = {
    "keep",
    "set_now",
    "clear",
}


#********** Data Classes **********#
@dataclass(slots=True)
class AdminActionResult:
    allowed: bool
    reason: str
    reason_code: str


@dataclass(slots=True)
class AdminDebugRelationshipResult:
    allowed: bool
    reason: str
    reason_code: str
    rows: list[object]
    lines: list[str]


@dataclass(slots=True)
class AdminRelationshipUpdateResult:
    allowed: bool
    reason: str
    reason_code: str
    request_id: str | None
    previous_status: str | None


@dataclass(slots=True)
class AdminRelationshipCreateResult:
    allowed: bool
    reason: str
    reason_code: str
    request_id: str | None
    previous_status: str | None


@dataclass(slots=True)
class AdminRelationshipApproveResult:
    allowed: bool
    reason: str
    reason_code: str
    request_id: str | None
    previous_status: str | None
    approver_id: int | None

#********** Class Definition **********#
class RelationshipAdminService:
    """
    Transitional admin workflow service for relationship moderation.

    Responsibilities in this phase:
    - admin-only relationship orchestration
    - request resolution
    - request mutation
    - approval / force-create / reset workflows
    - debug data assembly

    Responsibilities intentionally NOT owned here yet:
    - embed building
    - ephemeral response sending
    - Discord view creation
    - announcement posting side effects
    """

    def __init__(self, relationship_service: Any, relationship_queries: Any) -> None:
        self.relationship_service = relationship_service
        self.relationship_queries = relationship_queries

    # -------------------------------------------------------------------------
    # Small internal helpers
    # -------------------------------------------------------------------------

    @staticmethod
    def _row_request_id(row: object) -> str | None:
        metadata = getattr(row, "metadata", {})
        if isinstance(metadata, dict):
            request_id = metadata.get("request_id")
            if isinstance(request_id, str):
                return request_id
        return None

    @staticmethod
    def _row_initiator_id(row: object) -> int | None:
        metadata = getattr(row, "metadata", {})
        if isinstance(metadata, dict):
            initiator_id = metadata.get("initiator_id")
            if isinstance(initiator_id, int):
                return initiator_id
        return None

    @staticmethod
    def _format_timestamp(raw_timestamp: str | None) -> str:
        if raw_timestamp is None:
            return "—"
        try:
            parsed = discord.utils.parse_time(raw_timestamp)
        except Exception:
            parsed = None
        if parsed is None:
            return raw_timestamp
        return discord.utils.format_dt(parsed, style="f")

    @staticmethod
    def _format_metadata(metadata: dict[str, object] | None) -> str:
        if not metadata:
            return "none"
        return ", ".join(f"{key}={value}" for key, value in sorted(metadata.items()))

    def _format_relationship_record_debug_lines(self, row: object) -> list[str]:
        metadata = getattr(row, "metadata", {})
        request_id = self._row_request_id(row)
        created_at = self._format_timestamp(getattr(row, "created_at", None))
        confirmed_at = self._format_timestamp(getattr(row, "confirmed_at", None))

        lines = [
            (
                f"• row_id={getattr(row, 'id', 'n/a')} "
                f"request_id={request_id or 'n/a'} "
                f"status={getattr(row, 'status', 'unknown')} "
                f"type={getattr(row, 'relationship_type', 'unknown')}"
            ),
            (
                f"  subject={getattr(row, 'subject_id', 'n/a')} "
                f"object={getattr(row, 'object_id', 'n/a')} "
                f"created={created_at} "
                f"confirmed={confirmed_at}"
            ),
            f"  metadata={self._format_metadata(metadata if isinstance(metadata, dict) else None)}",
        ]
        return lines

    def _relationship_type_config_for_display(self, relation_type: object | None) -> dict[str, object]:
        if relation_type is None:
            return {}
        config = getattr(relation_type, "config", None)
        if isinstance(config, dict):
            return dict(config)
        return {}

    def _normalize_status(self, status: str | None) -> str | None:
        if status in VALID_REQUEST_STATUSES:
            return status
        return None

    def _normalize_confirmed_at(self, confirmed_at_mode: str) -> str | None:
        if confirmed_at_mode == "set_now":
            return discord.utils.utcnow().isoformat()
        if confirmed_at_mode == "clear":
            return ""
        return None

    def _resolve_latest_request_id(self, *, request_id: str | None, user_id: int | None) -> str | None:
        if request_id is not None:
            return request_id
        if user_id is None:
            return None
        return self.relationship_queries.latest_request_id_for_user(user_id)

    def _resolve_request_id_from_pair(
        self,
        *,
        relationship_id: str | None,
        initiator_id: int | None,
        target_id: int | None,
    ) -> AdminRelationshipUpdateResult | str:
        resolved_relationship_id = relationship_id

        if resolved_relationship_id is None and initiator_id is not None and target_id is not None:
            pair_decision = self.relationship_service.get_pending_request_id_for_users(
                initiator_id=initiator_id,
                target_id=target_id,
            )

            if pair_decision.reason_code == "PENDING_REQUEST_NOT_FOUND":
                return AdminRelationshipUpdateResult(
                    allowed=False,
                    reason="No pending relationship request was found for that initiator/target pair.",
                    reason_code="PENDING_REQUEST_NOT_FOUND",
                    request_id=None,
                    previous_status=None,
                )

            if pair_decision.reason_code == "MULTIPLE_PENDING_REQUESTS":
                return AdminRelationshipUpdateResult(
                    allowed=False,
                    reason=(
                        "Multiple pending relationship requests were found for that initiator/target pair. "
                        "Please provide `relationship_id`."
                    ),
                    reason_code="MULTIPLE_PENDING_REQUESTS",
                    request_id=None,
                    previous_status=None,
                )

            if pair_decision.request_id is None:
                return AdminRelationshipUpdateResult(
                    allowed=False,
                    reason="Could not resolve a relationship ID for that initiator/target pair.",
                    reason_code="REQUEST_ID_RESOLUTION_FAILED",
                    request_id=None,
                    previous_status=None,
                )

            resolved_relationship_id = pair_decision.request_id

        if resolved_relationship_id is None:
            return AdminRelationshipUpdateResult(
                allowed=False,
                reason="Provide `relationship_id`, or provide both `initiator` and `target` to select by user.",
                reason_code="MISSING_REQUEST_SELECTION",
                request_id=None,
                previous_status=None,
            )

        return resolved_relationship_id

    def _resolve_approver_id(self, *, request_id: str, approver_id: int | None) -> tuple[int | None, AdminActionResult | None]:
        if approver_id is not None:
            return approver_id, None

        rows = self.relationship_queries.list_relationship_records(request_id=request_id)
        if not rows:
            return None, AdminActionResult(
                allowed=False,
                reason="No relationship rows were found for that request ID.",
                reason_code="REQUEST_NOT_FOUND",
            )

        initiator_id = self._row_initiator_id(rows[0])
        participant_ids: list[int] = []
        for row in rows:
            for participant_id in (getattr(row, "subject_id", None), getattr(row, "object_id", None)):
                if isinstance(participant_id, int) and participant_id not in participant_ids:
                    participant_ids.append(participant_id)

        resolved_approver_id = next(
            (participant_id for participant_id in participant_ids if participant_id != initiator_id),
            None,
        )
        if resolved_approver_id is None:
            return None, AdminActionResult(
                allowed=False,
                reason="Could not infer which user should approve that request. Provide `user` explicitly.",
                reason_code="APPROVER_RESOLUTION_FAILED",
            )

        return resolved_approver_id, None

    # -------------------------------------------------------------------------
    # Read / debug workflows
    # -------------------------------------------------------------------------

    def debug_relationship(
        self,
        *,
        user_id: int | None,
        request_id: str | None,
    ) -> AdminDebugRelationshipResult:
        rows = self.relationship_queries.list_relationship_records(
            user_id=user_id,
            request_id=request_id,
        )
        if not rows:
            return AdminDebugRelationshipResult(
                allowed=False,
                reason="No relationship rows were found for that query.",
                reason_code="NO_RELATIONSHIP_ROWS",
                rows=[],
                lines=[],
            )

        rows_by_recent = sorted(rows, key=lambda row: getattr(row, "created_at", ""), reverse=True)
        lines = ["### Moderator relationship details (most recent first)"]

        for row in rows_by_recent[:12]:
            lines.extend(self._format_relationship_record_debug_lines(row))

            relation_type = self.relationship_service.relationship_types.get(getattr(row, "relationship_type", ""))
            type_config = self._relationship_type_config_for_display(relation_type) if relation_type else {}
            type_display_name = getattr(relation_type, "display_name", None) if relation_type else None
            reverse_type = getattr(relation_type, "reverse_type", "unknown") if relation_type else "unknown"

            lines.append(
                "  type: "
                f"display={type_display_name or getattr(row, 'relationship_type', 'unknown')}, "
                f"reverse={reverse_type}, "
                f"config={self._format_metadata(type_config)}"
            )

        if len(rows_by_recent) > 12:
            lines.append(f"\n...and {len(rows_by_recent) - 12} more rows.")

        return AdminDebugRelationshipResult(
            allowed=True,
            reason="Relationship rows loaded.",
            reason_code="RELATIONSHIP_ROWS_FOUND",
            rows=rows_by_recent,
            lines=lines,
        )

    # -------------------------------------------------------------------------
    # Admin update workflows
    # -------------------------------------------------------------------------

    def update_relationship_request(
        self,
        *,
        relationship_id: str | None,
        initiator_id: int | None,
        target_id: int | None,
        subject_id: int | None,
        relationship_type: str | None,
        object_id: int | None,
        status: str | None,
        created_at: str | None,
        confirmed_at_mode: str,
        metadata: dict[str, object] | None,
    ) -> AdminRelationshipUpdateResult:
        resolved_request = self._resolve_request_id_from_pair(
            relationship_id=relationship_id,
            initiator_id=initiator_id,
            target_id=target_id,
        )
        if isinstance(resolved_request, AdminRelationshipUpdateResult):
            return resolved_request

        resolved_relationship_id = resolved_request

        previous_status: str | None = None
        existing_rows = self.relationship_queries.list_relationship_records(request_id=resolved_relationship_id)
        if existing_rows:
            previous_status = str(getattr(existing_rows[0], "status", "") or "")

        decision = self.relationship_service.admin_update_request(
            request_id=resolved_relationship_id,
            subject_id=subject_id,
            relationship_type=relationship_type,
            object_id=object_id,
            status=self._normalize_status(status),
            created_at=created_at,
            confirmed_at=self._normalize_confirmed_at(confirmed_at_mode),
            metadata=metadata,
        )

        return AdminRelationshipUpdateResult(
            allowed=bool(getattr(decision, "allowed", False)),
            reason=decision.reason,
            reason_code=decision.reason_code,
            request_id=resolved_relationship_id,
            previous_status=previous_status,
        )

    def update_relationship_request_attribute(
        self,
        *,
        request_id: str | None,
        user_id: int | None,
        attribute: str | None,
        attribute_value: str | None,
    ) -> AdminRelationshipUpdateResult:
        resolved_request_id = self._resolve_latest_request_id(
            request_id=request_id,
            user_id=user_id,
        )
        if resolved_request_id is None:
            return AdminRelationshipUpdateResult(
                allowed=False,
                reason="Provide either `request_id` or `user` to identify the request to update.",
                reason_code="MISSING_REQUEST_SELECTION",
                request_id=None,
                previous_status=None,
            )

        if attribute == "status":
            if attribute_value not in VALID_REQUEST_STATUSES:
                return AdminRelationshipUpdateResult(
                    allowed=False,
                    reason=(
                        "For `status`, choose `pending`, `accepted`, `rejected`, "
                        "`cancelled`, `ended`, or `expired`."
                    ),
                    reason_code="INVALID_STATUS_VALUE",
                    request_id=resolved_request_id,
                    previous_status=None,
                )
            return self.update_relationship_request(
                relationship_id=resolved_request_id,
                initiator_id=None,
                target_id=None,
                subject_id=None,
                relationship_type=None,
                object_id=None,
                status=attribute_value,
                created_at=None,
                confirmed_at_mode="keep",
                metadata=None,
            )

        if attribute == "confirmed_at":
            if attribute_value not in VALID_CONFIRMED_AT_MODES:
                return AdminRelationshipUpdateResult(
                    allowed=False,
                    reason="For `confirmed_at`, choose `keep`, `set_now`, or `clear`.",
                    reason_code="INVALID_CONFIRMED_AT_VALUE",
                    request_id=resolved_request_id,
                    previous_status=None,
                )
            return self.update_relationship_request(
                relationship_id=resolved_request_id,
                initiator_id=None,
                target_id=None,
                subject_id=None,
                relationship_type=None,
                object_id=None,
                status=None,
                created_at=None,
                confirmed_at_mode=attribute_value,
                metadata=None,
            )

        return AdminRelationshipUpdateResult(
            allowed=False,
            reason="Unsupported attribute selected.",
            reason_code="UNSUPPORTED_ATTRIBUTE",
            request_id=resolved_request_id,
            previous_status=None,
        )

    # -------------------------------------------------------------------------
    # Admin destructive workflows
    # -------------------------------------------------------------------------

    def reset_relationship_history_for_user(self, *, user_id: int | None) -> AdminActionResult:
        if user_id is None:
            return AdminActionResult(
                allowed=False,
                reason="Reset requires `user`.",
                reason_code="MISSING_USER",
            )

        decision = self.relationship_service.admin_reset_relationship_history_for_user(user_id=user_id)
        return AdminActionResult(
            allowed=bool(getattr(decision, "allowed", False)),
            reason=decision.reason,
            reason_code=decision.reason_code,
        )

    # -------------------------------------------------------------------------
    # Admin create / approve workflows
    # -------------------------------------------------------------------------

    def create_relationship_for_users(
        self,
        *,
        initiator_id: int | None,
        target_id: int | None,
        relationship_type: str | None,
        guild_id: int | None,
        channel_id: int | None,
        admin_override_by: int | None,
    ) -> AdminRelationshipCreateResult:
        if initiator_id is None or target_id is None or relationship_type is None:
            return AdminRelationshipCreateResult(
                allowed=False,
                reason="`create_for_users` requires `user`, `target_user`, and `relationship_type`.",
                reason_code="MISSING_CREATE_INPUT",
                request_id=None,
                previous_status=None,
            )

        create_decision = self.relationship_service.create_request(
            subject_id=initiator_id,
            object_id=target_id,
            relationship_type=relationship_type,
            metadata={
                "guild_id": guild_id,
                "channel_id": channel_id,
                "admin_override": True,
                "admin_override_by": admin_override_by,
            },
        )
        if not getattr(create_decision, "allowed", False):
            return AdminRelationshipCreateResult(
                allowed=False,
                reason=create_decision.reason,
                reason_code=create_decision.reason_code,
                request_id=getattr(create_decision, "request_id", None),
                previous_status=None,
            )

        request_id = getattr(create_decision, "request_id", None)
        if request_id is None:
            return AdminRelationshipCreateResult(
                allowed=False,
                reason="Relationship request was created but request_id is missing; cannot approve.",
                reason_code="REQUEST_ID_MISSING",
                request_id=None,
                previous_status=None,
            )

        accept_decision = self.relationship_service.accept_request(
            request_id=request_id,
            confirmer_id=target_id,
        )

        return AdminRelationshipCreateResult(
            allowed=bool(getattr(accept_decision, "allowed", False)),
            reason=f"Created request `{request_id}`. Auto-approve result: {accept_decision.reason}",
            reason_code=accept_decision.reason_code,
            request_id=request_id,
            previous_status="pending",
        )

    def approve_relationship_for_user(
        self,
        *,
        request_id: str | None,
        approver_id: int | None,
        user_id: int | None,
    ) -> AdminRelationshipApproveResult:
        resolved_request_id = self._resolve_latest_request_id(
            request_id=request_id,
            user_id=user_id,
        )
        if resolved_request_id is None:
            return AdminRelationshipApproveResult(
                allowed=False,
                reason="Provide either `request_id` or `user` to identify the pending request to approve.",
                reason_code="MISSING_REQUEST_SELECTION",
                request_id=None,
                previous_status=None,
                approver_id=None,
            )

        resolved_approver_id, approver_error = self._resolve_approver_id(
            request_id=resolved_request_id,
            approver_id=approver_id,
        )
        if approver_error is not None:
            return AdminRelationshipApproveResult(
                allowed=False,
                reason=approver_error.reason,
                reason_code=approver_error.reason_code,
                request_id=resolved_request_id,
                previous_status=None,
                approver_id=None,
            )

        decision = self.relationship_service.accept_request(
            request_id=resolved_request_id,
            confirmer_id=resolved_approver_id,
        )

        return AdminRelationshipApproveResult(
            allowed=bool(getattr(decision, "allowed", False)),
            reason=decision.reason,
            reason_code=decision.reason_code,
            request_id=resolved_request_id,
            previous_status="pending",
            approver_id=resolved_approver_id,
        )

    # -------------------------------------------------------------------------
    # Thin helper for autocomplete / guided flows
    # -------------------------------------------------------------------------

    def request_participant_for_action(self, request_id: str, *, role: str) -> discord.abc.User:
        participant = self.relationship_queries.request_participant_for_action(request_id, role=role)
        if participant is None:
            return SimpleNamespace(id=0, display_name="Unknown Request User")
        return participant