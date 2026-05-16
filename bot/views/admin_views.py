# EevieTheFox
#
# Adoption Bot
# Admin Views
# This module hosts admin level UI classes called in cogs

#********** TO DO **********#
# clean up dependencies and resolve references to protected members

#********** Imports **********#
from __future__ import annotations
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from bot.handlers.admin_view_handler import AdminViewHandler

# Discord Imports
import discord

# Util Imports
from bot.utils.admin_ui import build_admin_embed, generate_admin_audit_id
from bot.utils.ephemeral import send_managed_ephemeral

#********** UI Classes ***********#
class AdminActionConfirmView(discord.ui.View):
    def __init__(
        self,
        *,
        owner_id: int,
        action: str,
        audit_id: str,
        confirm_label: str,
        confirm_style: discord.ButtonStyle,
        confirm_callback,
    ) -> None:
        super().__init__(timeout=180)
        self.owner_id = owner_id
        self.action = action
        self.audit_id = audit_id
        self._confirm_callback = confirm_callback
        self.confirm_button.label = confirm_label
        self.confirm_button.style = confirm_style

    async def _deny_if_wrong_user(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.owner_id:
            return False
        await send_managed_ephemeral(
            interaction,
            embed=build_admin_embed(
                title="Confirmation Locked",
                description="Only the admin who started this action can confirm or cancel it.",
                style="error",
                action=self.action,
                reason_code="CONFIRMATION_OWNER_REQUIRED",
                audit_id=self.audit_id,
            ),
        )
        return True

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.primary)
    async def confirm_button(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        if await self._deny_if_wrong_user(interaction):
            return
        await self._confirm_callback(interaction)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel_button(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        if await self._deny_if_wrong_user(interaction):
            return
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title="Action Cancelled",
                description="No changes were made.",
                style="info",
                action=self.action,
                reason_code="ACTION_CANCELLED",
                audit_id=self.audit_id,
            ),
            view=None,
        )

class AdminRelationshipGuideView(discord.ui.View):
    def __init__(self, *, handler: "AdminViewHandler") -> None:
        super().__init__(timeout=240)
        self.handler = handler

    @discord.ui.button(label="User View", style=discord.ButtonStyle.secondary)
    async def user_view(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title="Relationship User View",
                description="Pick a user to inspect their relationship rows.",
                style="info",
                action="moderator.relationship.user-view",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="MODGUIDE"),
            ),
            view=AdminRelationshipUserPickerView(handler=self.handler, mode="view"),
        )

    @discord.ui.button(label="Clear History", style=discord.ButtonStyle.danger)
    async def clear_history(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title="Clear Relationship History",
                description="Pick a user to start the clear-history flow.",
                style="warning",
                action="moderator.relationship.user-clear-history",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="MODGUIDE"),
            ),
            view=AdminRelationshipUserPickerView(handler=self.handler, mode="clear_history"),
        )

    @discord.ui.button(label="Request View", style=discord.ButtonStyle.secondary)
    async def request_view(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title="Relationship Request View",
                description="Pick a user to inspect their latest relationship request history.",
                style="info",
                action="moderator.relationship.request-view",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="MODGUIDE"),
            ),
            view=AdminRelationshipUserPickerView(handler=self.handler, mode="request_view"),
        )

    @discord.ui.button(label="Approve Latest", style=discord.ButtonStyle.primary)
    async def approve_latest(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title="Approve Latest Request",
                description="Pick a user to approve their latest pending relationship request.",
                style="info",
                action="moderator.relationship.approve",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="MODGUIDE"),
            ),
            view=AdminRelationshipUserPickerView(handler=self.handler, mode="approve_latest"),
        )

    @discord.ui.button(label="Update Latest", style=discord.ButtonStyle.secondary)
    async def update_latest(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title="Update Latest Request",
                description="Pick a user to update their latest relationship request.",
                style="info",
                action="moderator.relationship.request-update",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="MODGUIDE"),
            ),
            view=AdminRelationshipUserPickerView(handler=self.handler, mode="request_update"),
        )

    @discord.ui.button(label="View by Request ID", style=discord.ButtonStyle.secondary, row=1)
    async def request_view_by_id(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title="Request View by ID",
                description="Pick the exact relationship request ID you want to inspect.",
                style="info",
                action="moderator.relationship.request-view",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="MODGUIDE"),
            ),
            view=AdminRelationshipRequestPickerView(handler=self.handler, mode="request_view_specific"),
        )

    @discord.ui.button(label="Update by Request ID", style=discord.ButtonStyle.secondary, row=1)
    async def request_update_by_id(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title="Request Update by ID",
                description="Pick the exact relationship request ID you want to update.",
                style="info",
                action="moderator.relationship.request-update",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="MODGUIDE"),
            ),
            view=AdminRelationshipRequestPickerView(handler=self.handler, mode="request_update_specific"),
        )

    @discord.ui.button(label="Approve by Request ID", style=discord.ButtonStyle.primary, row=1)
    async def approve_by_id(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title="Approve Request by ID",
                description="Pick the exact relationship request ID you want to approve.",
                style="info",
                action="moderator.relationship.approve",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="MODGUIDE"),
            ),
            view=AdminRelationshipRequestPickerView(handler=self.handler, mode="approve_specific"),
        )

class AdminRelationshipUserPicker(discord.ui.UserSelect):
    def __init__(self, *, handler: "AdminViewHandler", mode: str) -> None:
        self.handler = handler
        self.mode = mode
        placeholders = {
            "view": "Select user to inspect...",
            "clear_history": "Select user to clear...",
            "request_view": "Select user to inspect requests...",
            "approve_latest": "Select user to approve for...",
            "request_update": "Select user to update...",
        }
        placeholder = placeholders.get(mode, "Select user...")
        super().__init__(placeholder=placeholder, min_values=1, max_values=1)

    async def callback(self, interaction: discord.Interaction) -> None:
        selected_user = self.values[0]
        self.handler.cache_relationship_display_names(interaction.user, selected_user)
        if self.mode == "view":
            await self.handler.handle_relationship_request_view(interaction, user=selected_user, request_id=None)
            return
        if self.mode == "request_view":
            await self.handler.handle_relationship_request_view(interaction, user=selected_user, request_id=None)
            return
        if self.mode == "approve_latest":
            await self.handler.handle_relationship_request_approve(interaction, request_id=None, user=selected_user)
            return
        if self.mode == "request_update":
            await interaction.response.edit_message(
                embed=build_admin_embed(
                    title="Update Latest Request",
                    description=f"Choose what to update for <@{selected_user.id}>'s latest request.",
                    style="info",
                    action="moderator.relationship.request-update",
                    reason_code="GUIDED_FLOW_OPENED",
                    audit_id=generate_admin_audit_id(prefix="MODGUIDE"),
                ),
                view=AdminRelationshipRequestUpdateView(handler=self.handler, user=selected_user),
            )
            return
        await self.handler.prompt_clear_relationship_history(interaction, user=selected_user)

class AdminRelationshipUserPickerView(discord.ui.View):
    def __init__(self, *, handler: "AdminViewHandler", mode: str) -> None:
        super().__init__(timeout=180)
        self.add_item(AdminRelationshipUserPicker(handler=handler, mode=mode))

class AdminRelationshipRequestUpdateView(discord.ui.View):
    def __init__(self, *, handler: "AdminViewHandler", user: discord.abc.User) -> None:
        super().__init__(timeout=180)
        self.handler = handler
        self.user = user

    async def _run_update(self, interaction: discord.Interaction, *, attribute: str, attribute_value: str) -> None:
        await self.handler.handle_relationship_request_update(
            interaction=interaction,
            request_id=None,
            user=self.user,
            attribute=attribute,
            attribute_value=attribute_value,
        )

    @discord.ui.button(label="Set Accepted", style=discord.ButtonStyle.success)
    async def set_accepted(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await self._run_update(interaction, attribute="status", attribute_value="accepted")

    @discord.ui.button(label="Set Rejected", style=discord.ButtonStyle.danger)
    async def set_rejected(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await self._run_update(interaction, attribute="status", attribute_value="rejected")

    @discord.ui.button(label="Set Pending", style=discord.ButtonStyle.secondary)
    async def set_pending(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await self._run_update(interaction, attribute="status", attribute_value="pending")

    @discord.ui.button(label="Confirm Now", style=discord.ButtonStyle.primary)
    async def confirm_now(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await self._run_update(interaction, attribute="confirmed_at", attribute_value="set_now")

    @discord.ui.button(label="Clear Confirmed", style=discord.ButtonStyle.secondary, row=1)
    async def clear_confirmed(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await self._run_update(interaction, attribute="confirmed_at", attribute_value="clear")

class AdminRelationshipSpecificRequestUpdateView(discord.ui.View):
    def __init__(self, *, handler: "AdminViewHandler", request_id: str, user: discord.abc.User) -> None:
        super().__init__(timeout=180)
        self.handler = handler
        self.request_id = request_id
        self.user = user

    async def _run_update(self, interaction: discord.Interaction, *, attribute: str, attribute_value: str) -> None:
        await self.handler.handle_relationship_request_update(
            interaction=interaction,
            request_id=self.request_id,
            user=self.user,
            attribute=attribute,
            attribute_value=attribute_value,
        )

    @discord.ui.button(label="Set Accepted", style=discord.ButtonStyle.success)
    async def set_accepted(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await self._run_update(interaction, attribute="status", attribute_value="accepted")

    @discord.ui.button(label="Set Rejected", style=discord.ButtonStyle.danger)
    async def set_rejected(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await self._run_update(interaction, attribute="status", attribute_value="rejected")

    @discord.ui.button(label="Set Pending", style=discord.ButtonStyle.secondary)
    async def set_pending(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await self._run_update(interaction, attribute="status", attribute_value="pending")

    @discord.ui.button(label="Confirm Now", style=discord.ButtonStyle.primary)
    async def confirm_now(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await self._run_update(interaction, attribute="confirmed_at", attribute_value="set_now")

    @discord.ui.button(label="Clear Confirmed", style=discord.ButtonStyle.secondary, row=1)
    async def clear_confirmed(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await self._run_update(interaction, attribute="confirmed_at", attribute_value="clear")

class AdminRelationshipRequestPicker(discord.ui.Select):
    def __init__(self, *, handler: "AdminViewHandler", mode: str) -> None:
        self.handler = handler
        self.mode = mode
        options = handler.guided_request_picker_options()
        if not options:
            options = [discord.SelectOption(label="No requests found", value="__none__", description="Nothing to select")]

        placeholders = {
            "request_view_specific": "Select request to inspect...",
            "request_update_specific": "Select request to update...",
            "approve_specific": "Select request to approve...",
        }
        super().__init__(
            placeholder=placeholders.get(mode, "Select request..."),
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        request_id = self.values[0]
        if request_id == "__none__":
            await self.handler.send_ephemeral_response(
                interaction,
                embed=build_admin_embed(
                    title="No Relationship Requests",
                    description="No relationship requests are available for guided actions.",
                    style="info",
                    action="moderator.relationship.guide",
                    reason_code="NO_RELATIONSHIP_REQUESTS",
                    audit_id=generate_admin_audit_id(prefix="MODREQ"),
                ),
            )
            return

        if self.mode == "request_view_specific":
            await self.handler.handle_relationship_request_view(interaction, user=None, request_id=request_id)
            return
        if self.mode == "approve_specific":
            await self.handler.handle_relationship_request_approve(interaction, request_id=request_id, user=None)
            return

        scoped_user = self.handler.get_request_participant_for_action(request_id, role="subject")
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title=f"Update Request `{request_id}`",
                description="Choose what to update for this specific relationship request.",
                style="info",
                action="moderator.relationship.request-update",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="MODGUIDE"),
            ),
            view=AdminRelationshipSpecificRequestUpdateView(handler=self.handler, request_id=request_id, user=scoped_user),
        )

class AdminRelationshipRequestPickerView(discord.ui.View):
    def __init__(self, *, handler: "AdminViewHandler", mode: str) -> None:
        super().__init__(timeout=180)
        self.add_item(AdminRelationshipRequestPicker(handler=handler, mode=mode))
