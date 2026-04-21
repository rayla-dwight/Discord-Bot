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

#********** Administrative Functions **********#

async def _admin_debug_relationship(
        self, interaction: discord.Interaction, user: discord.User | None, request_id: str | None
) -> None:
    rows = self._list_relationship_records(
        user_id=user.id if user is not None else None,
        request_id=request_id,
    )
    if not rows:
        await self._send_admin_embed_response(
            interaction,
            title="No Relationship Rows",
            description="No relationship rows were found for that query.",
            action="moderator.relationship.request-view",
            reason_code="NO_RELATIONSHIP_ROWS",
            style="info",
            next_step="Try a different user or provide a specific request ID.",
        )
        return

    rows_by_recent = sorted(rows, key=lambda row: row.created_at, reverse=True)
    lines = ["### Moderator relationship details (most recent first)"]
    for row in rows_by_recent[:12]:
        lines.extend(self._format_relationship_record_debug_lines(row))

        relation_type = self.relationship_service.relationship_types.get(row.relationship_type)
        type_config = self._relationship_type_config_for_display(relation_type) if relation_type else None
        type_display_name = relation_type.display_name if relation_type else None
        lines.append(
            "  type: "
            f"display={type_display_name or row.relationship_type}, "
            f"reverse={relation_type.reverse_type if relation_type else 'unknown'}, "
            f"config={self._format_metadata(type_config or {})}"
        )

    if len(rows_by_recent) > 12:
        lines.append(f"\n...and {len(rows_by_recent) - 12} more rows.")
    await self._send_ephemeral_chunked(interaction, lines)

async def _admin_relationship_update_attribute(
        self,
        interaction: discord.Interaction,
        request_id: str | None,
        user: discord.User | None,
        attribute: str | None,
        attribute_value: str | None,
) -> None:
    resolved_request_id = request_id or (self._latest_request_id_for_user(user.id) if user is not None else None)
    if resolved_request_id is None:
        await self._send_admin_embed_response(
            interaction,
            title="Missing Required Input",
            description="Provide either `request_id` or `user` to identify the request to update.",
            action="moderator.relationship.request-update",
            reason_code="MISSING_REQUEST_SELECTION",
            style="error",
        )
        return
    valid_attributes = {value for value, _label in ADMIN_REQUEST_ATTRIBUTE_CHOICES}
    if attribute not in valid_attributes:
        await self._send_admin_embed_response(
            interaction,
            title="Invalid Attribute",
            description="`update_request` requires a valid `attribute`.",
            action="moderator.relationship.request-update",
            reason_code="INVALID_ATTRIBUTE",
            style="error",
        )
        return

    if attribute == "status":
        if attribute_value not in {"pending", "accepted", "rejected", "cancelled", "ended", "expired"}:
            await self._send_admin_embed_response(
                interaction,
                title="Invalid Status Value",
                description="For `status`, choose `pending`, `accepted`, `rejected`, `cancelled`, `ended`, or `expired`.",
                action="moderator.relationship.request-update",
                reason_code="INVALID_STATUS_VALUE",
                style="error",
            )
            return
        await self._admin_relationship_edit(
            interaction=interaction,
            relationship_id=resolved_request_id,
            status=attribute_value,
        )
        return

    if attribute == "confirmed_at":
        if attribute_value not in {"keep", "set_now", "clear"}:
            await self._send_admin_embed_response(
                interaction,
                title="Invalid Confirmation Value",
                description="For `confirmed_at`, choose `keep`, `set_now`, or `clear`.",
                action="moderator.relationship.request-update",
                reason_code="INVALID_CONFIRMED_AT_VALUE",
                style="error",
            )
            return
        await self._admin_relationship_edit(
            interaction=interaction,
            relationship_id=resolved_request_id,
            confirmed_at_mode=attribute_value,
        )
        return

    await self._send_admin_embed_response(
        interaction,
        title="Unsupported Attribute",
        description="Unsupported attribute selected.",
        action="moderator.relationship.request-update",
        reason_code="UNSUPPORTED_ATTRIBUTE",
        style="error",
    )

async def _admin_relationship_reset_user(
        self,
        interaction: discord.Interaction,
        user: discord.User | None,
        *,
        confirmed: bool = False,
) -> None:
    if user is None:
        await self._send_admin_embed_response(
            interaction,
            title="Missing Required Input",
            description="Reset requires `user`.",
            action="moderator.relationship.user-clear-history",
            reason_code="MISSING_USER",
            style="error",
        )
        return
    if not confirmed:
        await self._send_admin_embed_response(
            interaction,
            title="Confirm History Reset",
            description=(
                f"You are about to clear all relationship history for <@{user.id}>.\n"
                "This cannot be undone."
            ),
            action="moderator.relationship.user-clear-history",
            reason_code="CONFIRMATION_REQUIRED",
            style="warning",
            next_step="Use the confirmation buttons below to continue or cancel.",
            view=AdminConfirmResetUserView(cog=self, user=user),
        )
        return
    decision = self.relationship_service.admin_reset_relationship_history_for_user(user_id=user.id)
    await self._send_admin_embed_response(
        interaction,
        title="Relationship History Reset" if decision.reason_code == "HISTORY_RESET" else "History Reset Result",
        description=decision.reason,
        action="moderator.relationship.user-clear-history",
        reason_code=decision.reason_code,
        style="success" if getattr(decision, "allowed", True) else "error",
    )

async def _admin_relationship_create_for_users(
        self,
        interaction: discord.Interaction,
        *,
        initiator: discord.User | None,
        target: discord.User | None,
        relationship_type: str | None,
) -> None:
    if initiator is None or target is None or relationship_type is None:
        await self._send_admin_embed_response(
            interaction,
            title="Missing Required Input",
            description="`create_for_users` requires `user`, `target_user`, and `relationship_type`.",
            action="moderator.relationship.create",
            reason_code="MISSING_CREATE_INPUT",
            style="error",
        )
        return
    create_decision = self.relationship_service.create_request(
        subject_id=initiator.id,
        object_id=target.id,
        relationship_type=relationship_type,
        metadata={
            "guild_id": getattr(interaction.guild, "id", None),
            "channel_id": getattr(interaction.channel, "id", None),
            "admin_override": True,
            "admin_override_by": interaction.user.id,
        },
    )
    if not create_decision.allowed:
        await self._send_admin_embed_response(
            interaction,
            title="Relationship Create Failed",
            description=create_decision.reason,
            action="moderator.relationship.create",
            reason_code=create_decision.reason_code,
            style="error",
        )
        return
    if create_decision.request_id is None:
        await self._send_admin_embed_response(
            interaction,
            title="Request ID Missing",
            description="Relationship request was created but request_id is missing; cannot approve.",
            action="moderator.relationship.create",
            reason_code="REQUEST_ID_MISSING",
            style="error",
        )
        return
    accept_decision = self.relationship_service.accept_request(
        request_id=create_decision.request_id,
        confirmer_id=target.id,
    )
    if getattr(accept_decision, "allowed", False):
        await self._maybe_post_admin_relationship_announcement(
            interaction=interaction,
            request_id=create_decision.request_id,
            previous_status="pending",
        )
    await self._send_admin_embed_response(
        interaction,
        title="Relationship Created",
        description=(
            f"Created request `{create_decision.request_id}`. "
            f"Auto-approve result: {accept_decision.reason}"
        ),
        action="moderator.relationship.create",
        reason_code=accept_decision.reason_code,
        style="success" if getattr(accept_decision, "allowed", True) else "error",
    )

async def _admin_relationship_approve_for_user(
        self,
        interaction: discord.Interaction,
        *,
        request_id: str | None,
        approver: discord.User | None,
) -> None:
    resolved_request_id = request_id or (
        self._latest_request_id_for_user(approver.id) if approver is not None else None)
    if resolved_request_id is None:
        await self._send_admin_embed_response(
            interaction,
            title="Missing Required Input",
            description="Provide either `request_id` or `user` to identify the pending request to approve.",
            action="moderator.relationship.approve",
            reason_code="MISSING_REQUEST_SELECTION",
            style="error",
        )
        return
    resolved_approver = approver
    if resolved_approver is None:
        rows = self._list_relationship_records(request_id=resolved_request_id)
        if not rows:
            await self._send_admin_embed_response(
                interaction,
                title="Request Not Found",
                description="No relationship rows were found for that request ID.",
                action="moderator.relationship.approve",
                reason_code="REQUEST_NOT_FOUND",
                style="error",
            )
            return
        initiator_id = self._row_initiator_id(rows[0])
        participant_ids: list[int] = []
        for row in rows:
            for participant_id in (getattr(row, "subject_id", None), getattr(row, "object_id", None)):
                if isinstance(participant_id, int) and participant_id not in participant_ids:
                    participant_ids.append(participant_id)
        approver_id = next((participant_id for participant_id in participant_ids if participant_id != initiator_id),
                           None)
        if approver_id is None:
            await self._send_admin_embed_response(
                interaction,
                title="Approver Resolution Failed",
                description="Could not infer which user should approve that request. Provide `user` explicitly.",
                action="moderator.relationship.approve",
                reason_code="APPROVER_RESOLUTION_FAILED",
                style="error",
            )
            return
        resolved_approver = discord.Object(id=approver_id)
    decision = self.relationship_service.accept_request(request_id=resolved_request_id,
                                                        confirmer_id=resolved_approver.id)
    if getattr(decision, "allowed", False):
        await self._maybe_post_admin_relationship_announcement(
            interaction=interaction,
            request_id=resolved_request_id,
            previous_status="pending",
        )
    await self._send_admin_embed_response(
        interaction,
        title="Relationship Request Approved" if decision.reason_code == "REQUEST_FINALIZED" else "Approval Result",
        description=decision.reason,
        action="moderator.relationship.approve",
        reason_code=decision.reason_code,
        style="success" if getattr(decision, "allowed", True) else "error",
    )

### Needs to be broken into three pieces.
# - Service responsible for domain mutation
# - Workflow responsible for side effects
# - Presenter responsible for response formatting
def _update_relationship_request(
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
) -> dict[str, object]:
    resolved_relationship_id = relationship_id

    if resolved_relationship_id is None and initiator_id is not None and target_id is not None:
        pair_decision = self.relationship_service.get_pending_request_id_for_users(
            initiator_id=initiator_id,
            target_id=target_id,
        )

        if pair_decision.reason_code == "PENDING_REQUEST_NOT_FOUND":
            return {
                "allowed": False,
                "reason": "No pending relationship request was found for that initiator/target pair.",
                "reason_code": "PENDING_REQUEST_NOT_FOUND",
                "request_id": None,
                "previous_status": None,
            }

        if pair_decision.reason_code == "MULTIPLE_PENDING_REQUESTS":
            return {
                "allowed": False,
                "reason": (
                    "Multiple pending relationship requests were found for that initiator/target pair. "
                    "Please provide `relationship_id`."
                ),
                "reason_code": "MULTIPLE_PENDING_REQUESTS",
                "request_id": None,
                "previous_status": None,
            }

        if pair_decision.request_id is None:
            return {
                "allowed": False,
                "reason": "Could not resolve a relationship ID for that initiator/target pair.",
                "reason_code": "REQUEST_ID_RESOLUTION_FAILED",
                "request_id": None,
                "previous_status": None,
            }

        resolved_relationship_id = pair_decision.request_id

    if resolved_relationship_id is None:
        return {
            "allowed": False,
            "reason": (
                "Provide `relationship_id`, or provide both `initiator` and `target` "
                "to select by user."
            ),
            "reason_code": "MISSING_REQUEST_SELECTION",
            "request_id": None,
            "previous_status": None,
        }

    confirmed_at: str | None = None
    if confirmed_at_mode == "set_now":
        confirmed_at = discord.utils.utcnow().isoformat()
    elif confirmed_at_mode == "clear":
        confirmed_at = ""

    previous_status: str | None = None
    existing_rows = self._list_relationship_records(request_id=resolved_relationship_id)
    if existing_rows:
        previous_status = str(getattr(existing_rows[0], "status", "") or "")

    normalized_status = (
        status
        if status in {"pending", "accepted", "rejected", "cancelled", "ended", "expired"}
        else None
    )

    decision = self.relationship_service.admin_update_request(
        request_id=resolved_relationship_id,
        subject_id=subject_id,
        relationship_type=relationship_type,
        object_id=object_id,
        status=normalized_status,
        created_at=created_at,
        confirmed_at=confirmed_at,
        metadata=metadata,
    )

    return {
        "allowed": bool(getattr(decision, "allowed", False)),
        "reason": decision.reason,
        "reason_code": decision.reason_code,
        "request_id": resolved_relationship_id,
        "previous_status": previous_status,
        "decision": decision,
    }