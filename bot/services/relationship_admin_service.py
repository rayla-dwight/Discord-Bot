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