from __future__ import annotations

import logging
from types import SimpleNamespace

import discord
from discord import app_commands
from discord.ext import commands

from bot.cogs.admin_setup_cog import VariableSelectView
from bot.cogs.relationship_cog import RelationshipCog
from bot.services.restart_service import RestartRequest, RestartService
from bot.utils.admin_ui import build_admin_embed, generate_admin_audit_id
from bot.utils.config import (
    ADMIN_SETUP_VISIBLE_ENV_VARS,
    SENSITIVE_ENV_VARS,
    ConfigError,
    get_effective_config_values,
    load_runtime_overrides,
    save_runtime_overrides,
    validate_override_value,
)
from bot.utils.shutdown import graceful_shutdown

logger = logging.getLogger(__name__)


class AdminRelationshipGuideView(discord.ui.View):
    def __init__(self, *, cog: "AdminCog") -> None:
        super().__init__(timeout=240)
        self.cog = cog

    @discord.ui.button(label="User View", style=discord.ButtonStyle.secondary)
    async def user_view(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title="Relationship User View",
                description="Pick a user to inspect their relationship rows.",
                style="info",
                action="admin.relationship.user-view",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="RELGUIDE"),
            ),
            view=AdminRelationshipUserPickerView(cog=self.cog, mode="view"),
        )

    @discord.ui.button(label="Clear History", style=discord.ButtonStyle.danger)
    async def clear_history(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title="Clear Relationship History",
                description="Pick a user to start the clear-history flow.",
                style="warning",
                action="admin.relationship.user-clear-history",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="RELGUIDE"),
            ),
            view=AdminRelationshipUserPickerView(cog=self.cog, mode="clear_history"),
        )

    @discord.ui.button(label="Remove Type", style=discord.ButtonStyle.secondary)
    async def remove_type(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title="Remove Relationship Type",
                description="Pick a relationship type to start the removal flow.",
                style="warning",
                action="admin.relationship-type.remove",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="RELGUIDE"),
            ),
            view=AdminRelationshipTypePickerView(cog=self.cog),
        )

    @discord.ui.button(label="Request View", style=discord.ButtonStyle.secondary)
    async def request_view(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title="Relationship Request View",
                description="Pick a user to inspect their latest relationship request history.",
                style="info",
                action="admin.relationship.request-view",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="RELGUIDE"),
            ),
            view=AdminRelationshipUserPickerView(cog=self.cog, mode="request_view"),
        )

    @discord.ui.button(label="Approve Latest", style=discord.ButtonStyle.primary)
    async def approve_latest(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title="Approve Latest Request",
                description="Pick a user to approve their latest pending relationship request.",
                style="info",
                action="admin.relationship.approve",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="RELGUIDE"),
            ),
            view=AdminRelationshipUserPickerView(cog=self.cog, mode="approve_latest"),
        )

    @discord.ui.button(label="Update Latest", style=discord.ButtonStyle.secondary)
    async def update_latest(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title="Update Latest Request",
                description="Pick a user to update their latest relationship request.",
                style="info",
                action="admin.relationship.request-update",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="RELGUIDE"),
            ),
            view=AdminRelationshipUserPickerView(cog=self.cog, mode="request_update"),
        )

    @discord.ui.button(label="View by Request ID", style=discord.ButtonStyle.secondary, row=1)
    async def request_view_by_id(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title="Request View by ID",
                description="Pick the exact relationship request ID you want to inspect.",
                style="info",
                action="admin.relationship.request-view",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="RELGUIDE"),
            ),
            view=AdminRelationshipRequestPickerView(cog=self.cog, mode="request_view_specific"),
        )

    @discord.ui.button(label="Update by Request ID", style=discord.ButtonStyle.secondary, row=1)
    async def request_update_by_id(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title="Request Update by ID",
                description="Pick the exact relationship request ID you want to update.",
                style="info",
                action="admin.relationship.request-update",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="RELGUIDE"),
            ),
            view=AdminRelationshipRequestPickerView(cog=self.cog, mode="request_update_specific"),
        )

    @discord.ui.button(label="Approve by Request ID", style=discord.ButtonStyle.primary, row=1)
    async def approve_by_id(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title="Approve Request by ID",
                description="Pick the exact relationship request ID you want to approve.",
                style="info",
                action="admin.relationship.approve",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="RELGUIDE"),
            ),
            view=AdminRelationshipRequestPickerView(cog=self.cog, mode="approve_specific"),
        )


class AdminRelationshipUserPicker(discord.ui.UserSelect):
    def __init__(self, *, cog: "AdminCog", mode: str) -> None:
        self.cog = cog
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
        self.cog._sync_display_names(interaction.user, selected_user)
        relationship_cog = self.cog._relationship_cog()
        if self.mode == "view":
            await relationship_cog._admin_debug_relationship(interaction, user=selected_user, request_id=None)
            return
        if self.mode == "request_view":
            await relationship_cog._admin_debug_relationship(interaction, user=selected_user, request_id=None)
            return
        if self.mode == "approve_latest":
            request_id = relationship_cog._latest_request_id_for_user(selected_user.id)
            await relationship_cog._admin_relationship_approve_for_user(
                interaction,
                request_id=request_id,
                approver=selected_user,
            )
            return
        if self.mode == "request_update":
            await interaction.response.edit_message(
                embed=build_admin_embed(
                    title="Update Latest Request",
                    description=f"Choose what to update for <@{selected_user.id}>'s latest request.",
                    style="info",
                    action="admin.relationship.request-update",
                    reason_code="GUIDED_FLOW_OPENED",
                    audit_id=generate_admin_audit_id(prefix="RELGUIDE"),
                ),
                view=AdminRelationshipRequestUpdateView(cog=self.cog, user=selected_user),
            )
            return
        await relationship_cog._admin_relationship_reset_user(interaction, user=selected_user)


class AdminRelationshipUserPickerView(discord.ui.View):
    def __init__(self, *, cog: "AdminCog", mode: str) -> None:
        super().__init__(timeout=180)
        self.add_item(AdminRelationshipUserPicker(cog=cog, mode=mode))


class AdminRelationshipTypePicker(discord.ui.Select):
    def __init__(self, *, cog: "AdminCog") -> None:
        self.cog = cog
        definitions = cog._relationship_cog().relationship_service.list_relationship_types()
        options = [
            discord.SelectOption(
                label=(definition.display_name or relationship_type)[:100],
                value=relationship_type,
                description=f"Key: {relationship_type}"[:100],
            )
            for relationship_type, definition in definitions[:25]
        ]
        if not options:
            options = [discord.SelectOption(label="No types configured", value="__none__", description="Nothing to remove")]
        super().__init__(
            placeholder="Select relationship type...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        relationship_type = self.values[0]
        if relationship_type == "__none__":
            await interaction.response.send_message(
                embed=build_admin_embed(
                    title="No Relationship Types",
                    description="No relationship types are configured.",
                    style="info",
                    action="admin.relationship-type.remove",
                    reason_code="NO_RELATIONSHIP_TYPES",
                    audit_id=generate_admin_audit_id(prefix="RELTYPE"),
                ),
                ephemeral=True,
            )
            return
        await self.cog._relationship_cog()._admin_relationship_type_remove(interaction, relationship_type)


class AdminRelationshipTypePickerView(discord.ui.View):
    def __init__(self, *, cog: "AdminCog") -> None:
        super().__init__(timeout=180)
        self.add_item(AdminRelationshipTypePicker(cog=cog))


class AdminRelationshipRequestUpdateView(discord.ui.View):
    def __init__(self, *, cog: "AdminCog", user: discord.abc.User) -> None:
        super().__init__(timeout=180)
        self.cog = cog
        self.user = user

    async def _run_update(self, interaction: discord.Interaction, *, attribute: str, attribute_value: str) -> None:
        relationship_cog = self.cog._relationship_cog()
        request_id = relationship_cog._latest_request_id_for_user(self.user.id)
        await relationship_cog._admin_relationship_update_attribute(
            interaction=interaction,
            request_id=request_id,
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
    def __init__(self, *, cog: "AdminCog", request_id: str, user: discord.abc.User) -> None:
        super().__init__(timeout=180)
        self.cog = cog
        self.request_id = request_id
        self.user = user

    async def _run_update(self, interaction: discord.Interaction, *, attribute: str, attribute_value: str) -> None:
        await self.cog._relationship_cog()._admin_relationship_update_attribute(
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
    def __init__(self, *, cog: "AdminCog", mode: str) -> None:
        self.cog = cog
        self.mode = mode
        options = cog._guided_request_picker_options()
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
            await interaction.response.send_message(
                embed=build_admin_embed(
                    title="No Relationship Requests",
                    description="No relationship requests are available for guided actions.",
                    style="info",
                    action="admin.relationship.guide",
                    reason_code="NO_RELATIONSHIP_REQUESTS",
                    audit_id=generate_admin_audit_id(prefix="RELREQ"),
                ),
                ephemeral=True,
            )
            return

        relationship_cog = self.cog._relationship_cog()
        if self.mode == "request_view_specific":
            await relationship_cog._admin_debug_relationship(interaction, user=None, request_id=request_id)
            return
        if self.mode == "approve_specific":
            approver = self.cog._request_participant_for_action(request_id, role="approver")
            await relationship_cog._admin_relationship_approve_for_user(
                interaction,
                request_id=request_id,
                approver=approver,
            )
            return

        scoped_user = self.cog._request_participant_for_action(request_id, role="subject")
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title=f"Update Request `{request_id}`",
                description="Choose what to update for this specific relationship request.",
                style="info",
                action="admin.relationship.request-update",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="RELGUIDE"),
            ),
            view=AdminRelationshipSpecificRequestUpdateView(cog=self.cog, request_id=request_id, user=scoped_user),
        )


class AdminRelationshipRequestPickerView(discord.ui.View):
    def __init__(self, *, cog: "AdminCog", mode: str) -> None:
        super().__init__(timeout=180)
        self.add_item(AdminRelationshipRequestPicker(cog=cog, mode=mode))


class AdminCog(commands.Cog):
    admin_group = app_commands.Group(name="admin", description="Administrative commands.")
    config_group = app_commands.Group(name="config", description="Runtime configuration.", parent=admin_group)
    relationship_group = app_commands.Group(name="relationship", description="Relationship admin workflows.", parent=admin_group)
    relationship_type_group = app_commands.Group(
        name="relationship-type",
        description="Relationship type administration.",
        parent=admin_group,
    )

    def __init__(self, bot: commands.Bot, restart_service: RestartService) -> None:
        self.bot = bot
        self.restart_service = restart_service

    def _is_admin_user(self, interaction: discord.Interaction) -> bool:
        if interaction.guild is None:
            return False

        member = interaction.user if isinstance(interaction.user, discord.Member) else None
        if member and member.guild_permissions.administrator:
            return True

        role_ids = {role.id for role in member.roles} if member else set()
        decision = self.restart_service.validate_restart_request(
            RestartRequest(user_id=interaction.user.id, role_ids=role_ids)
        )
        return decision.allowed

    async def _deny_if_not_admin(self, interaction: discord.Interaction, *, action: str, audit_id: str) -> bool:
        if self._is_admin_user(interaction):
            return False
        await interaction.response.send_message(
            embed=build_admin_embed(
                title="Not Authorized",
                description="You are not authorized to use this command.",
                style="error",
                action=action,
                reason_code="NOT_AUTHORIZED",
                audit_id=audit_id,
            ),
            ephemeral=True,
        )
        return True

    def get_overrides(self) -> dict[str, str]:
        return load_runtime_overrides()

    def get_current_value(self, key: str) -> str:
        if key in SENSITIVE_ENV_VARS:
            return "<hidden>"
        raw = get_effective_config_values().get(key)
        return "" if raw is None else raw

    def _relationship_cog(self) -> RelationshipCog:
        cog = self.bot.get_cog("RelationshipCog")
        if cog is None:
            raise RuntimeError("RelationshipCog is not loaded.")
        return cog  # type: ignore[return-value]

    def _sync_display_names(self, *users: discord.abc.User | None) -> None:
        relationship_cog = self._relationship_cog()
        for user in users:
            if user is None:
                continue
            relationship_cog.relationship_service.update_user_display_name(
                user_id=user.id,
                display_name=user.display_name,
            )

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
            subject_name = relationship_cog.relationship_service.get_user_display_name(user_id=row.subject_id) or f"<@{row.subject_id}>"
            object_name = relationship_cog.relationship_service.get_user_display_name(user_id=row.object_id) or f"<@{row.object_id}>"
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
        display_name = relationship_cog.relationship_service.get_user_display_name(user_id=participant_id) or f"User {participant_id}"
        return SimpleNamespace(id=participant_id, display_name=display_name)

    async def _config_key_autocomplete(
        self, _interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        query = current.lower().strip()
        return [
            app_commands.Choice(name=key, value=key)
            for key in sorted(ADMIN_SETUP_VISIBLE_ENV_VARS)
            if not query or query in key.lower()
        ][:25]

    async def _relationship_type_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        return await self._relationship_cog()._admin_relationship_type_autocomplete(interaction, current)

    async def _request_id_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        relationship_cog = self._relationship_cog()
        query = current.lower().strip()
        request_ids = relationship_cog._collect_request_ids_for_autocomplete(interaction)
        return [
            app_commands.Choice(name=request_id, value=request_id)
            for request_id in request_ids
            if not query or query in request_id.lower()
        ][:25]

    @admin_group.command(name="restart", description="Admin-only graceful restart.")
    async def admin_restart(self, interaction: discord.Interaction) -> None:
        audit_id = generate_admin_audit_id(prefix="RST")
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=build_admin_embed(
                    title="Access Denied",
                    description="This command is only available in servers.",
                    style="error",
                    action="admin.restart",
                    reason_code="GUILD_ONLY",
                    audit_id=audit_id,
                ),
                ephemeral=True,
            )
            return

        role_ids = {role.id for role in interaction.user.roles} if isinstance(interaction.user, discord.Member) else set()
        decision = self.restart_service.validate_restart_request(
            RestartRequest(user_id=interaction.user.id, role_ids=role_ids)
        )
        if not decision.allowed:
            logger.info(
                "audit.command.admin.restart.denied user_id=%s guild_id=%s reason_code=%s audit_id=%s",
                interaction.user.id,
                getattr(interaction.guild, "id", None),
                decision.reason_code,
                audit_id,
            )
            await interaction.response.send_message(
                embed=build_admin_embed(
                    title="Restart Denied",
                    description=decision.reason,
                    style="error",
                    action="admin.restart",
                    reason_code=decision.reason_code,
                    audit_id=audit_id,
                    next_step="Verify your admin allowlist or role access, then retry.",
                ),
                ephemeral=True,
            )
            return

        logger.info(
            "audit.command.admin.restart.approved user_id=%s guild_id=%s reason_code=%s audit_id=%s",
            interaction.user.id,
            getattr(interaction.guild, "id", None),
            decision.reason_code,
            audit_id,
        )
        clear_after_seconds = max(30, int(getattr(self.bot, "shutdown_grace_seconds", 15)) + 30)
        await interaction.response.send_message(
            embed=build_admin_embed(
                title="Restart Authorized",
                description="Starting graceful shutdown...",
                style="warning",
                action="admin.restart",
                reason_code=decision.reason_code,
                audit_id=audit_id,
            ),
            ephemeral=True,
            delete_after=clear_after_seconds,
        )
        execution = await self.restart_service.execute_restart(
            request=RestartRequest(user_id=interaction.user.id, role_ids=role_ids),
            announce_restart=self._announce_restart,
            shutdown=lambda: self._shutdown_with_ack_cleanup(interaction),
        )
        logger.info(
            "audit.command.admin.restart.execution user_id=%s guild_id=%s allowed=%s reason_code=%s audit_id=%s",
            interaction.user.id,
            getattr(interaction.guild, "id", None),
            execution.allowed,
            execution.reason_code,
            audit_id,
        )
        if not execution.allowed:
            await interaction.followup.send(
                embed=build_admin_embed(
                    title="Restart Failed",
                    description=execution.reason,
                    style="error",
                    action="admin.restart",
                    reason_code=execution.reason_code,
                    audit_id=audit_id,
                    next_step="Check bot logs and restart prerequisites before trying again.",
                ),
                ephemeral=True,
            )

    async def _clear_restart_acknowledgement(self, interaction: discord.Interaction) -> None:
        try:
            await interaction.delete_original_response()
        except (AttributeError, discord.HTTPException):
            logger.debug("Unable to clear admin restart acknowledgement message.", exc_info=True)

    async def _announce_restart(self, user_id: int) -> None:
        status_channel_id = getattr(self.bot, "status_channel_id", None)
        if status_channel_id is None:
            return

        channel = self.bot.get_channel(status_channel_id)
        if channel is None:
            logger.warning("Unable to post restart status; channel id=%s not found.", status_channel_id)
            return
        await self.bot.status_service.report_shutdown_start(
            channel,
            initiated_by=user_id,
            reason="Manual /admin restart command",
        )

    async def _shutdown_bot(self) -> None:
        shutdown_grace_seconds = int(getattr(self.bot, "shutdown_grace_seconds", 15))
        await graceful_shutdown(self.bot, timeout_seconds=shutdown_grace_seconds)

    async def _shutdown_with_ack_cleanup(self, interaction: discord.Interaction) -> None:
        await self._clear_restart_acknowledgement(interaction)
        await self._shutdown_bot()

    @config_group.command(name="view", description="View and edit runtime override settings.")
    async def config_view(self, interaction: discord.Interaction) -> None:
        audit_id = generate_admin_audit_id(prefix="CFG")
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=build_admin_embed(
                    title="Access Denied",
                    description="This command is only available in servers.",
                    style="error",
                    action="admin.config.view",
                    reason_code="GUILD_ONLY",
                    audit_id=audit_id,
                ),
                ephemeral=True,
            )
            return
        if await self._deny_if_not_admin(interaction, action="admin.config.view", audit_id=audit_id):
            return
        await interaction.response.send_message(
            embed=build_admin_embed(
                title="Config Overrides",
                description="Select a variable to override. Submit an empty value to remove an override.",
                style="info",
                action="admin.config.view",
                reason_code="CONFIG_MENU_OPENED",
                audit_id=audit_id,
            ),
            view=VariableSelectView(cog=self),
            ephemeral=True,
        )

    @config_group.command(name="set", description="Set or clear a runtime override directly.")
    @app_commands.describe(key="Runtime setting key", value="New value; omit to clear the override")
    @app_commands.autocomplete(key=_config_key_autocomplete)
    async def config_set(self, interaction: discord.Interaction, key: str, value: str | None = None) -> None:
        audit_id = generate_admin_audit_id(prefix="CFG")
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=build_admin_embed(
                    title="Access Denied",
                    description="This command is only available in servers.",
                    style="error",
                    action="admin.config.set",
                    reason_code="GUILD_ONLY",
                    audit_id=audit_id,
                ),
                ephemeral=True,
            )
            return
        if await self._deny_if_not_admin(interaction, action="admin.config.set", audit_id=audit_id):
            return
        if key not in ADMIN_SETUP_VISIBLE_ENV_VARS:
            await interaction.response.send_message(
                embed=build_admin_embed(
                    title="Unknown Setting",
                    description=f"`{key}` is not an editable runtime override key.",
                    style="error",
                    action="admin.config.set",
                    reason_code="UNKNOWN_OVERRIDE_KEY",
                    audit_id=audit_id,
                ),
                ephemeral=True,
            )
            return

        raw_value = "" if value is None else value.strip()
        if raw_value:
            try:
                validate_override_value(key, raw_value)
            except ConfigError as exc:
                await interaction.response.send_message(
                    embed=build_admin_embed(
                        title="Validation Failed",
                        description=f"Invalid value: {exc}",
                        style="error",
                        action="admin.config.set",
                        reason_code=exc.reason_code,
                        audit_id=audit_id,
                    ),
                    ephemeral=True,
                )
                return

        overrides = self.get_overrides()
        if raw_value:
            overrides[key] = raw_value
        else:
            overrides.pop(key, None)
        path = save_runtime_overrides(overrides)
        embed = build_admin_embed(
            title="Override Saved",
            description=(
                f"Saved override for `{key}`."
                if raw_value
                else f"Cleared override for `{key}`."
            ),
            style="success",
            action="admin.config.set",
            reason_code="OVERRIDE_SAVED",
            audit_id=audit_id,
            next_step="Run `/admin restart` if this setting requires a fresh startup to take effect.",
        )
        embed.add_field(name="Config File", value=str(path)[:1024], inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @relationship_group.command(name="create", description="Create and approve a relationship between two users.")
    @app_commands.describe(user="Primary user", target_user="Second user", relationship_type="Relationship type key")
    @app_commands.autocomplete(relationship_type=_relationship_type_autocomplete)
    async def relationship_create(
        self,
        interaction: discord.Interaction,
        user: discord.User,
        target_user: discord.User,
        relationship_type: str,
    ) -> None:
        audit_id = generate_admin_audit_id(prefix="RELADM")
        if await self._deny_if_not_admin(interaction, action="admin.relationship.create", audit_id=audit_id):
            return
        self._sync_display_names(interaction.user, user, target_user)
        await self._relationship_cog()._admin_relationship_create_for_users(
            interaction,
            initiator=user,
            target=target_user,
            relationship_type=relationship_type,
        )

    @relationship_group.command(name="guide", description="Open a guided relationship admin workflow.")
    async def relationship_guide(self, interaction: discord.Interaction) -> None:
        audit_id = generate_admin_audit_id(prefix="RELGUIDE")
        if await self._deny_if_not_admin(interaction, action="admin.relationship.guide", audit_id=audit_id):
            return
        await interaction.response.send_message(
            embed=build_admin_embed(
                title="Relationship Admin Guide",
                description="Choose a guided workflow below for common relationship admin tasks.",
                style="info",
                action="admin.relationship.guide",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=audit_id,
            ),
            ephemeral=True,
            view=AdminRelationshipGuideView(cog=self),
        )

    @relationship_group.command(name="approve", description="Approve a pending relationship request for a selected user.")
    @app_commands.describe(request_id="Relationship request ID", user="User approving the request")
    @app_commands.autocomplete(request_id=_request_id_autocomplete)
    async def relationship_approve(
        self,
        interaction: discord.Interaction,
        request_id: str,
        user: discord.User,
    ) -> None:
        audit_id = generate_admin_audit_id(prefix="RELADM")
        if await self._deny_if_not_admin(interaction, action="admin.relationship.approve", audit_id=audit_id):
            return
        self._sync_display_names(interaction.user, user)
        await self._relationship_cog()._admin_relationship_approve_for_user(
            interaction,
            request_id=request_id,
            approver=user,
        )

    @relationship_group.command(name="request-view", description="View relationship request details.")
    @app_commands.describe(user="Optional user to scope results", request_id="Optional relationship request ID")
    @app_commands.autocomplete(request_id=_request_id_autocomplete)
    async def relationship_request_view(
        self,
        interaction: discord.Interaction,
        user: discord.User | None = None,
        request_id: str | None = None,
    ) -> None:
        audit_id = generate_admin_audit_id(prefix="RELREQ")
        if await self._deny_if_not_admin(interaction, action="admin.relationship.request-view", audit_id=audit_id):
            return
        self._sync_display_names(interaction.user, user)
        await self._relationship_cog()._admin_debug_relationship(interaction, user=user, request_id=request_id)

    @relationship_group.command(name="request-update", description="Update a relationship request attribute.")
    @app_commands.describe(
        user="User tied to the request",
        request_id="Request ID to update; if omitted, the latest request for the user will be used",
        attribute="Attribute to update",
        attribute_value="New value for the selected attribute",
    )
    @app_commands.autocomplete(request_id=_request_id_autocomplete)
    @app_commands.choices(
        attribute=[
            app_commands.Choice(name="Status", value="status"),
            app_commands.Choice(name="Confirmation Time", value="confirmed_at"),
        ],
        attribute_value=[
            app_commands.Choice(name="pending", value="pending"),
            app_commands.Choice(name="accepted", value="accepted"),
            app_commands.Choice(name="rejected", value="rejected"),
            app_commands.Choice(name="keep", value="keep"),
            app_commands.Choice(name="set_now", value="set_now"),
            app_commands.Choice(name="clear", value="clear"),
        ],
    )
    async def relationship_request_update(
        self,
        interaction: discord.Interaction,
        user: discord.User,
        attribute: str,
        attribute_value: str,
        request_id: str | None = None,
    ) -> None:
        audit_id = generate_admin_audit_id(prefix="RELREQ")
        if await self._deny_if_not_admin(interaction, action="admin.relationship.request-update", audit_id=audit_id):
            return
        self._sync_display_names(interaction.user, user)
        relationship_cog = self._relationship_cog()
        resolved_request_id = request_id or relationship_cog._latest_request_id_for_user(user.id)
        await relationship_cog._admin_relationship_update_attribute(
            interaction=interaction,
            request_id=resolved_request_id,
            user=user,
            attribute=attribute,
            attribute_value=attribute_value,
        )

    @relationship_group.command(name="user-view", description="View all relationship rows for a user.")
    @app_commands.describe(user="Target user")
    async def relationship_user_view(self, interaction: discord.Interaction, user: discord.User) -> None:
        audit_id = generate_admin_audit_id(prefix="RELUSER")
        if await self._deny_if_not_admin(interaction, action="admin.relationship.user-view", audit_id=audit_id):
            return
        self._sync_display_names(interaction.user, user)
        await self._relationship_cog()._admin_debug_relationship(interaction, user=user, request_id=None)

    @relationship_group.command(name="user-clear-history", description="Clear all relationship history for a user.")
    @app_commands.describe(user="Target user")
    async def relationship_user_clear_history(self, interaction: discord.Interaction, user: discord.User) -> None:
        audit_id = generate_admin_audit_id(prefix="RELUSER")
        if await self._deny_if_not_admin(interaction, action="admin.relationship.user-clear-history", audit_id=audit_id):
            return
        self._sync_display_names(interaction.user, user)
        await self._relationship_cog()._admin_relationship_reset_user(interaction, user=user)

    @relationship_type_group.command(name="add", description="Add or update a relationship type.")
    @app_commands.describe(
        relationship_type="Type key",
        reverse_type="Reverse type key",
        display_name="Display name",
        type_preset="Preset arguments bundle",
    )
    @app_commands.autocomplete(
        relationship_type=_relationship_type_autocomplete,
        reverse_type=_relationship_type_autocomplete,
    )
    @app_commands.choices(
        type_preset=[
            app_commands.Choice(name="Directional Default", value="directional_default"),
            app_commands.Choice(name="Reciprocal Shared", value="reciprocal_shared"),
            app_commands.Choice(name="Exclusive Pair", value="exclusive_pair"),
            app_commands.Choice(name="Temporary Directional", value="temporary_directional"),
        ]
    )
    async def relationship_type_add(
        self,
        interaction: discord.Interaction,
        relationship_type: str,
        reverse_type: str | None = None,
        display_name: str | None = None,
        type_preset: str = "directional_default",
    ) -> None:
        audit_id = generate_admin_audit_id(prefix="RELTYPE")
        if await self._deny_if_not_admin(interaction, action="admin.relationship-type.add", audit_id=audit_id):
            return
        await self._relationship_cog()._admin_relationship_type_upsert(
            interaction,
            relationship_type,
            reverse_type,
            display_name=display_name,
            type_preset=type_preset,
        )

    @relationship_type_group.command(name="remove", description="Remove a relationship type.")
    @app_commands.describe(relationship_type="Type key")
    @app_commands.autocomplete(relationship_type=_relationship_type_autocomplete)
    async def relationship_type_remove(self, interaction: discord.Interaction, relationship_type: str) -> None:
        audit_id = generate_admin_audit_id(prefix="RELTYPE")
        if await self._deny_if_not_admin(interaction, action="admin.relationship-type.remove", audit_id=audit_id):
            return
        await self._relationship_cog()._admin_relationship_type_remove(interaction, relationship_type)

    @relationship_type_group.command(name="list", description="List all relationship types.")
    async def relationship_type_list(self, interaction: discord.Interaction) -> None:
        audit_id = generate_admin_audit_id(prefix="RELTYPE")
        if await self._deny_if_not_admin(interaction, action="admin.relationship-type.list", audit_id=audit_id):
            return
        await self._relationship_cog()._admin_relationship_type_list(interaction)


async def setup(bot: commands.Bot) -> None:
    restart_service: RestartService = bot.restart_service  # type: ignore[attr-defined]
    command_guild_id = getattr(bot, "command_guild_id", None)
    if command_guild_id is None:
        raise ValueError("command_guild_id is required for AdminCog setup.")
    await bot.add_cog(AdminCog(bot, restart_service), guild=discord.Object(id=command_guild_id))
