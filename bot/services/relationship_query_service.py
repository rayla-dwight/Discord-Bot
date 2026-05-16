# EevieTheFox
#
# Adoption Bot
# Relationship Query Service
# This module hosts query functions to be used by relationship modules

#********** TO DO **********#
# double check dependencies
# ensure all queries are here
# double check no tight coupling

#********** Imports **********#
from __future__ import annotations

from types import SimpleNamespace
import discord

#********** Dataclass **********#
from dataclasses import dataclass
from typing import Any

@dataclass(slots=True)
class RelationshipRecordView:
    row_id: int | None
    row_ids: tuple[int, ...] | None
    request_id: str | None
    initiator_id: int | None
    subject_id: int
    object_id: int
    relationship_type: str
    status: str
    created_at: str | None
    confirmed_at: str | None
    metadata: dict[str, Any]

#********** Class Definition **********#
class RelationshipQueryService:
    def __init__(self, relationship_service) -> None:
        self.relationship_service = relationship_service

    def request_picker_rows(self, request_id: str | None = None) -> list[object]:
        rows = self.relationship_service.debug_relationships(request_id=request_id)
        return sorted(rows, key=lambda row: getattr(row, "created_at", ""), reverse=True)

    def guided_request_picker_options(self) -> list[discord.SelectOption]:
        options: list[discord.SelectOption] = []
        seen_request_ids: set[str] = set()

        for row in self.request_picker_rows():
            request_id = self._row_request_id(row)
            if not isinstance(request_id, str) or request_id in seen_request_ids:
                continue

            seen_request_ids.add(request_id)

            subject_name = (
                self.relationship_service.get_user_display_name(user_id=getattr(row, "subject_id", 0))
                or f"<@{getattr(row, 'subject_id', 0)}>"
            )
            object_name = (
                self.relationship_service.get_user_display_name(user_id=getattr(row, "object_id", 0))
                or f"<@{getattr(row, 'object_id', 0)}>"
            )

            options.append(
                discord.SelectOption(
                    label=request_id[:100],
                    value=request_id,
                    description=f"{subject_name} -> {object_name}"[:100],
                )
            )

            if len(options) >= 25:
                break

        return options

    def request_participant_for_action(self, request_id: str, *, role: str) -> discord.abc.User:
        rows = self.request_picker_rows(request_id)
        if not rows:
            return SimpleNamespace(id=0, display_name="Unknown Request User")

        row = rows[0]
        initiator_id = self._row_initiator_id(row)

        if role == "approver":
            participant_id = getattr(row, "object_id", 0) if initiator_id == getattr(row, "subject_id", None) else getattr(row, "subject_id", 0)
        else:
            participant_id = getattr(row, "subject_id", 0)

        display_name = (
            self.relationship_service.get_user_display_name(user_id=participant_id)
            or f"User {participant_id}"
        )
        return SimpleNamespace(id=participant_id, display_name=display_name)

    def collect_request_ids_for_autocomplete(self, interaction: discord.Interaction) -> list[str]:
        user = getattr(getattr(interaction, "namespace", None), "user", None)
        user_id = getattr(user, "id", None)

        request_ids: list[str] = []
        list_records = getattr(self.relationship_service, "list_relationship_records", None)
        if callable(list_records) and user_id is not None:
            rows = list_records(user_id=user_id)
        else:
            rows = self.relationship_service.debug_relationships(user_id=user_id, request_id=None)

        for row in rows:
            request_id = self._row_request_id(row)
            if isinstance(request_id, str) and request_id not in request_ids:
                request_ids.append(request_id)
            if len(request_ids) >= 25:
                break

        return request_ids

    def latest_request_id_for_user(self, user_id: int) -> str | None:
        list_records = getattr(self.relationship_service, "list_relationship_records", None)
        if callable(list_records):
            rows = list_records(user_id=user_id)
        else:
            rows = self.relationship_service.debug_relationships(user_id=user_id, request_id=None)

        if not rows:
            return None

        rows_by_recent = sorted(rows, key=lambda row: getattr(row, "created_at", ""), reverse=True)
        for row in rows_by_recent:
            request_id = self._row_request_id(row)
            if isinstance(request_id, str):
                return request_id
        return None

    def list_relationship_records(
        self,
        *,
        user_id: int | None = None,
        request_id: str | None = None,
        status: str | None = None,
        relationship_type: str | None = None,
    ) -> list[object]:
        list_records = getattr(self.relationship_service, "list_relationship_records", None)
        if callable(list_records):
            return list_records(
                user_id=user_id,
                request_id=request_id,
                status=status,
                relationship_type=relationship_type,
            )

        debug_relationships = getattr(self.relationship_service, "debug_relationships", None)
        list_relationships = getattr(self.relationship_service, "list_relationships", None)

        if request_id is not None:
            if callable(debug_relationships):
                return debug_relationships(request_id=request_id)
            return []

        if user_id is not None:
            if callable(list_relationships):
                return list_relationships(
                    user_id=user_id,
                    status=status,
                    relationship_type=relationship_type,
                    direction="all",
                )
            if callable(debug_relationships):
                return debug_relationships(user_id=user_id, request_id=None)
            return []

        if callable(debug_relationships):
            return debug_relationships()

        return []

    def collapse_relationship_rows_for_view(
        self,
        *,
        rows: list[object],
        perspective_user_id: int,
    ) -> list[object]:
        collapsed: list[object] = []
        seen_request_ids: set[str] = set()

        for row in rows:
            request_id = self._row_request_id(row)
            if not isinstance(request_id, str) or not request_id:
                collapsed.append(row)
                continue

            if request_id in seen_request_ids:
                continue

            if getattr(row, "subject_id", None) != perspective_user_id:
                counterpart = next(
                    (
                        candidate
                        for candidate in rows
                        if candidate is not row
                        and getattr(candidate, "subject_id", None) == perspective_user_id
                        and self._row_request_id(candidate) == request_id
                    ),
                    None,
                )
                if counterpart is not None:
                    row = counterpart

            seen_request_ids.add(request_id)
            collapsed.append(row)

        return collapsed

    def to_relationship_record_view(self, row: object) -> RelationshipRecordView:
        metadata = getattr(row, "metadata", {})
        if not isinstance(metadata, dict):
            metadata = {}

        row_ids = getattr(row, "row_ids", None)
        if not isinstance(row_ids, tuple):
            row_ids = None

        return RelationshipRecordView(
            row_id=getattr(row, "id", None),
            request_id=self._row_request_id(row),
            initiator_id=self._row_initiator_id(row),
            subject_id=int(getattr(row, "subject_id", 0)),
            object_id=int(getattr(row, "object_id", 0)),
            relationship_type=str(getattr(row, "relationship_type", "")),
            status=str(getattr(row, "status", "")),
            created_at=getattr(row, "created_at", None),
            confirmed_at=getattr(row, "confirmed_at", None),
            metadata=metadata,
            row_ids=row_ids,
        )

    def to_relationship_record_views(self, rows: list[object]) -> list[RelationshipRecordView]:
        return [self.to_relationship_record_view(row) for row in rows]

    @staticmethod
    def _row_request_id(row: object) -> str | None:
        request_id = getattr(row, "request_id", None)
        if isinstance(request_id, str) and request_id:
            return request_id

        metadata = getattr(row, "metadata", {})
        if isinstance(metadata, dict):
            metadata_request_id = metadata.get("request_id")
            if isinstance(metadata_request_id, str) and metadata_request_id:
                return metadata_request_id

        return None

    @staticmethod
    def _row_initiator_id(row: object) -> int | None:
        initiator_id = getattr(row, "initiator_id", None)
        if isinstance(initiator_id, int):
            return initiator_id

        metadata = getattr(row, "metadata", {})
        if isinstance(metadata, dict):
            metadata_initiator_id = metadata.get("initiator_id")
            if isinstance(metadata_initiator_id, int):
                return metadata_initiator_id

        return None