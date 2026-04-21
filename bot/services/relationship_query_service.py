# This file hosts the relationship query tools to be used by relationship_cog

from __future__ import annotations


def _request_picker_rows(self, request_id: str | None = None) -> list[object]:
    relationship_cog = self._relationship_cog()
    rows = relationship_cog.relationship_service.debug_relationships(request_id=request_id)
    return sorted(rows, key=lambda row: getattr(row, "created_at", ""), reverse=True)


def _guided_request_picker_options(self) -> list[discord.SelectOption]:
    relationship_cog = self._relationship_cog()
    options: list[discord.SelectOption] = []
    seen_request_ids: set[str] = set()
    for row in self._request_picker_rows():
        metadata = getattr(row, "metadata", {})
        if not isinstance(metadata, dict):
            continue
        request_id = metadata.get("request_id")
        if not isinstance(request_id, str) or request_id in seen_request_ids:
            continue
        seen_request_ids.add(request_id)
        subject_name = relationship_cog.relationship_service.get_user_display_name(
            user_id=row.subject_id) or f"<@{row.subject_id}>"
        object_name = relationship_cog.relationship_service.get_user_display_name(
            user_id=row.object_id) or f"<@{row.object_id}>"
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


def _request_participant_for_action(self, request_id: str, *, role: str) -> discord.abc.User:
    relationship_cog = self._relationship_cog()
    rows = self._request_picker_rows(request_id)
    if not rows:
        return SimpleNamespace(id=0, display_name="Unknown Request User")

    row = rows[0]
    metadata = getattr(row, "metadata", {})
    initiator_id = metadata.get("initiator_id") if isinstance(metadata, dict) else None
    if role == "approver":
        participant_id = row.object_id if initiator_id == row.subject_id else row.subject_id
    else:
        participant_id = row.subject_id
    display_name = relationship_cog.relationship_service.get_user_display_name(
        user_id=participant_id) or f"User {participant_id}"
    return SimpleNamespace(id=participant_id, display_name=display_name)