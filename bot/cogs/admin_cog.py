# emmalyn-git, EevieTheFox
#
# Adoption Bot
# Admin Discord Cog
# This module is a discord cog for Admin level relationship commands

from __future__ import annotations

import logging
import time

import discord
from discord import app_commands
from discord.ext import commands

from bot.cogs.admin_config_ui import VariableSelectView
from bot.services.relationship_admin_service import (
    AdminDebugRelationshipResult,
    AdminRelationshipApproveResult,
    AdminRelationshipCreateResult,
    AdminRelationshipUpdateResult,
    AdminActionResult,
    RelationshipAdminService,
)
from bot.services.relationship_query_service import RelationshipQueryService
from bot.services.relationship_service import RelationshipService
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
from bot.utils.ephemeral import send_managed_ephemeral
from bot.utils.shutdown import graceful_shutdown

logger = logging.getLogger(__name__)

ADMIN_RESTART_COOLDOWN_SECONDS = 60.0
ADMIN_CONFIG_SET_COOLDOWN_SECONDS = 5.0

CONFIG_CATEGORY_MAP: dict[str, dict[str, object]] = {
    "channels": {
        "title": "Channels",
        "description": "Routing for status, requests, updates, and dashboard surfaces.",
        "keys": (
            "STATUS_CHANNEL_ID",
            "RELATIONSHIP_REQUESTS_CHANNEL_ID",
            "RELATIONSHIP_UPDATES_CHANNEL_ID",
            "RELATIONSHIP_DASHBOARD_CHANNEL_ID",
            "RELATIONSHIP_DASHBOARD_MESSAGE_ID",
            "RELATIONSHIP_DASHBOARD_TEXT",
        ),
    },
    "permissions": {
        "title": "Permissions",
        "description": "Who can use restart and protected relationship actions.",
        "keys": (
            "RESTART_ADMIN_USER_IDS",
            "RESTART_ADMIN_ROLE_IDS",
            "RELATIONSHIP_REQUIRED_ROLES_CREATE",
            "RELATIONSHIP_REQUIRED_ROLES_ACCEPT",
            "RELATIONSHIP_REQUIRED_ROLES_END",
        ),
    },
    "relationship-behavior": {
        "title": "Relationship Behavior",
        "description": "Behavioral toggles and relationship channel operations.",
        "keys": (
            "RELATIONSHIPS_DB_PATH",
            "RELATIONSHIP_REQUESTS_CHANNEL_ID",
            "RELATIONSHIP_UPDATES_CHANNEL_ID",
            "RELATIONSHIP_DASHBOARD_CHANNEL_ID",
            "RELATIONSHIP_DASHBOARD_MESSAGE_ID",
            "RELATIONSHIP_DASHBOARD_TEXT",
        ),
    },
    "runtime-safety": {
        "title": "Runtime and Safety",
        "description": "Guild-scoped registration, shutdown timing, and runtime safety knobs.",
        "keys": (
            "COMMAND_GUILD_ID",
            "SHUTDOWN_GRACE_SECONDS",
            "LOG_LEVEL",
            "LOG_FILE",
        ),
    },
}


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
                action="moderator.relationship.user-view",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="MODGUIDE"),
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
                action="moderator.relationship.user-clear-history",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="MODGUIDE"),
            ),
            view=AdminRelationshipUserPickerView(cog=self.cog, mode="clear_history"),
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
            view=AdminRelationshipUserPickerView(cog=self.cog, mode="request_view"),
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
            view=AdminRelationshipUserPickerView(cog=self.cog, mode="approve_latest"),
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
            view=AdminRelationshipUserPickerView(cog=self.cog, mode="request_update"),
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
            view=AdminRelationshipRequestPickerView(cog=self.cog, mode="request_view_specific"),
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
            view=AdminRelationshipRequestPickerView(cog=self.cog, mode="request_update_specific"),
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
        if self.mode == "view":
            await self.cog._run_relationship_request_view(interaction, user=selected_user, request_id=None)
            return
        if self.mode == "request_view":
            await self.cog._run_relationship_request_view(interaction, user=selected_user, request_id=None)
            return
        if self.mode == "approve_latest":
            await self.cog._run_relationship_approve(interaction, request_id=None, user=selected_user)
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
                view=AdminRelationshipRequestUpdateView(cog=self.cog, user=selected_user),
            )
            return
        await self.cog._confirm_clear_relationship_history_prompt(interaction, user=selected_user)


class AdminRelationshipUserPickerView(discord.ui.View):
    def __init__(self, *, cog: "AdminCog", mode: str) -> None:
        super().__init__(timeout=180)
        self.add_item(AdminRelationshipUserPicker(cog=cog, mode=mode))


class AdminRelationshipRequestUpdateView(discord.ui.View):
    def __init__(self, *, cog: "AdminCog", user: discord.abc.User) -> None:
        super().__init__(timeout=180)
        self.cog = cog
        self.user = user

    async def _run_update(self, interaction: discord.Interaction, *, attribute: str, attribute_value: str) -> None:
        await self.cog._run_relationship_request_update(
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
    def __init__(self, *, cog: "AdminCog", request_id: str, user: discord.abc.User) -> None:
        super().__init__(timeout=180)
        self.cog = cog
        self.request_id = request_id
        self.user = user

    async def _run_update(self, interaction: discord.Interaction, *, attribute: str, attribute_value: str) -> None:
        await self.cog._run_relationship_request_update(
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
            await self.cog._send_ephemeral(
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
            await self.cog._run_relationship_request_view(interaction, user=None, request_id=request_id)
            return
        if self.mode == "approve_specific":
            await self.cog._run_relationship_approve(interaction, request_id=request_id, user=None)
            return

        scoped_user = self.cog._request_participant_for_action(request_id, role="subject")
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title=f"Update Request `{request_id}`",
                description="Choose what to update for this specific relationship request.",
                style="info",
                action="moderator.relationship.request-update",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=generate_admin_audit_id(prefix="MODGUIDE"),
            ),
            view=AdminRelationshipSpecificRequestUpdateView(cog=self.cog, request_id=request_id, user=scoped_user),
        )


class AdminRelationshipRequestPickerView(discord.ui.View):
    def __init__(self, *, cog: "AdminCog", mode: str) -> None:
        super().__init__(timeout=180)
        self.add_item(AdminRelationshipRequestPicker(cog=cog, mode=mode))


class AdminCog(commands.Cog):
    admin_group = app_commands.Group(name="admin", description="Administrative commands.")
    moderator_group = app_commands.Group(name="moderator", description="Moderator commands.")
    config_group = app_commands.Group(name="config", description="Runtime configuration.", parent=admin_group)
    relationship_group = app_commands.Group(
        name="relationship",
        description="Relationship moderation workflows.",
        parent=moderator_group,
    )
    relationship_type_group = app_commands.Group(
        name="relationship-type",
        description="Relationship type moderation.",
        parent=moderator_group,
    )

    def __init__(
        self,
        bot: commands.Bot,
        restart_service: RestartService,
        relationship_service: RelationshipService,
    ) -> None:
        self.bot = bot
        self.restart_service = restart_service
        self.relationship_service = relationship_service
        self.relationship_queries = RelationshipQueryService(relationship_service)
        self.relationship_admin = RelationshipAdminService(
            relationship_service=relationship_service,
            relationship_queries=self.relationship_queries,
        )
        self._cooldown_state: dict[tuple[str, int], float] = {}

    async def _send_ephemeral(
        self,
        interaction: discord.Interaction,
        *,
        content: str | None = None,
        **kwargs: object,
    ) -> object | None:
        return await send_managed_ephemeral(interaction, content=content, **kwargs)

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

    def _is_moderator_user(self, interaction: discord.Interaction) -> bool:
        if interaction.guild is None:
            return False

        if self._is_admin_user(interaction):
            return True

        member = interaction.user if isinstance(interaction.user, discord.Member) else None
        if member is None:
            return False

        permissions = member.guild_permissions
        return bool(
            permissions.moderate_members
            or permissions.manage_messages
            or permissions.manage_guild
        )

    async def _deny_if_not_admin(self, interaction: discord.Interaction, *, action: str, audit_id: str) -> bool:
        if self._is_admin_user(interaction):
            return False
        await self._send_ephemeral(
            interaction,
            embed=build_admin_embed(
                title="Not Authorized",
                description="You are not authorized to use this command.",
                style="error",
                action=action,
                reason_code="NOT_AUTHORIZED",
                audit_id=audit_id,
            ),
        )
        return True

    async def _deny_if_not_moderator(self, interaction: discord.Interaction, *, action: str, audit_id: str) -> bool:
        if self._is_moderator_user(interaction):
            return False
        await self._send_ephemeral(
            interaction,
            embed=build_admin_embed(
                title="Not Authorized",
                description="You must be a server moderator or admin to use this command.",
                style="error",
                action=action,
                reason_code="NOT_AUTHORIZED",
                audit_id=audit_id,
            ),
        )
        return True

    def get_overrides(self) -> dict[str, str]:
        return load_runtime_overrides()

    def get_current_value(self, key: str) -> str:
        if key in SENSITIVE_ENV_VARS:
            return "<hidden>"
        raw = get_effective_config_values().get(key)
        return "" if raw is None else raw

    def _remaining_cooldown(self, *, action: str, user_id: int, cooldown_seconds: float) -> float:
        now = time.monotonic()
        previous = self._cooldown_state.get((action, user_id))
        if previous is None:
            return 0.0
        elapsed = now - previous
        return max(0.0, cooldown_seconds - elapsed)

    def _mark_cooldown(self, *, action: str, user_id: int) -> None:
        self._cooldown_state[(action, user_id)] = time.monotonic()

    @staticmethod
    def _format_cooldown_seconds(seconds: float) -> str:
        return str(max(1, int(seconds + 0.999)))

    @staticmethod
    def _config_category_choices() -> list[tuple[str, str]]:
        return [
            ("channels", "Channels"),
            ("permissions", "Permissions"),
            ("relationship-behavior", "Relationship Behavior"),
            ("runtime-safety", "Runtime and Safety"),
        ]

    def _config_impact_summary(self, key: str) -> str:
        if "CHANNEL" in key:
            return "Affects where moderators or members see bot activity."
        if "ROLE" in key or "USER_IDS" in key:
            return "Changes who is allowed to perform protected actions."
        if "SHUTDOWN" in key or "COMMAND_GUILD" in key:
            return "Changes startup, sync, or shutdown behavior."
        if "LOG" in key:
            return "Changes operational visibility and troubleshooting output."
        return "Changes runtime behavior for the bot."

    def _config_categories_for_key(self, key: str) -> list[str]:
        matches: list[str] = []
        for category_key, category in CONFIG_CATEGORY_MAP.items():
            if key in category["keys"]:
                matches.append(str(category["title"]))
        return matches or ["General"]

    def _build_config_view_embed(self, *, audit_id: str, category: str | None) -> discord.Embed:
        if category is None:
            embed = build_admin_embed(
                title="Config Controls",
                description="Pick a runtime setting to inspect or override. Categories below translate env-style keys into moderator tasks.",
                style="info",
                action="admin.config.view",
                reason_code="CONFIG_MENU_OPENED",
                audit_id=audit_id,
            )
            for category_key, category_info in CONFIG_CATEGORY_MAP.items():
                category_keys = [key for key in category_info["keys"] if key in ADMIN_SETUP_VISIBLE_ENV_VARS]
                if not category_keys:
                    continue
                embed.add_field(
                    name=str(category_info["title"]),
                    value=(
                        f"{category_info['description']}\n"
                        f"Keys: {', '.join(f'`{key}`' for key in category_keys[:5])}"
                    )[:1024],
                    inline=False,
                )
            return embed

        category_info = CONFIG_CATEGORY_MAP[category]
        category_keys = [key for key in category_info["keys"] if key in ADMIN_SETUP_VISIBLE_ENV_VARS]
        embed = build_admin_embed(
            title=f"{category_info['title']} Settings",
            description=str(category_info["description"]),
            style="info",
            action="admin.config.view",
            reason_code="CONFIG_CATEGORY_OPENED",
            audit_id=audit_id,
            next_step="Choose one of these keys in the selector below, or use `/admin config set` for direct changes.",
        )
        embed.add_field(
            name="Editable Keys",
            value="\n".join(f"`{key}`" for key in category_keys[:20]) or "No editable keys in this category.",
            inline=False,
        )
        return embed

    async def _config_category_autocomplete(
        self, _interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        query = current.lower().strip()
        return [
            app_commands.Choice(name=label, value=value)
            for value, label in self._config_category_choices()
            if not query or query in value.lower() or query in label.lower()
        ][:25]

    def _sync_display_names(self, *users: discord.abc.User | None) -> None:
        for user in users:
            if user is None:
                continue
            self.relationship_service.update_user_display_name(
                user_id=user.id,
                display_name=user.display_name,
            )

    #def _request_picker_rows(self, request_id: str | None = None) -> list[object]:
    #    relationship_cog = self._relationship_cog()
    #    rows = relationship_cog.relationship_service.debug_relationships(request_id=request_id)
    #    return sorted(rows, key=lambda row: getattr(row, "created_at", ""), reverse=True)

        # -------------------------------------------------------------------------
        # Temporary helper methods -- to be replaced in future refactoring
        # -------------------------------------------------------------------------
        def _guided_request_picker_options(self) -> list[discord.SelectOption]:
            return self.relationship_queries.guided_request_picker_options()

        def _request_participant_for_action(self, request_id: str, *, role: str) -> discord.abc.User:
            return self.relationship_queries.request_participant_for_action(request_id, role=role)

        def _relationship_type_choices(self, *, current: str = "", creatable_only: bool = False) -> list[str]:
            query = current.lower().strip()
            type_rows = self.relationship_service.list_relationship_types(creatable_only=creatable_only)

            matches: list[str] = []
            for relationship_type, definition in type_rows:
                display_name = str(getattr(definition, "display_name", relationship_type))
                haystacks = {
                    relationship_type.lower(),
                    display_name.lower(),
                }
                if not query or any(query in value for value in haystacks):
                    matches.append(relationship_type)

            return matches[:25]

        async def _maybe_post_admin_relationship_announcement(
                self,
                *,
                request_id: str | None,
                previous_status: str | None = None,
        ) -> None:
            if not request_id:
                return

            rows = self.relationship_queries.list_relationship_records(request_id=request_id)
            if not rows:
                return

            row = rows[0]
            current_status = str(getattr(row, "status", "") or "")
            action: str | None = None

            if current_status == "accepted" and previous_status != "accepted":
                action = "created"
            elif current_status in {"rejected", "ended", "expired"} and previous_status == "accepted":
                action = "ended"

            if action is None:
                return

            updates_channel_id = getattr(self.bot, "relationship_updates_channel_id", None)
            if updates_channel_id is None:
                return

            channel = self.bot.get_channel(updates_channel_id)
            if channel is None or not hasattr(channel, "send"):
                return

            relationship_type = getattr(row, "relationship_type", "relationship")
            if action == "created":
                title = "Relationship Update"
                description = (
                    f"<@{row.subject_id}> and <@{row.object_id}> now have "
                    f"`{relationship_type}` recorded."
                )
                color = discord.Color.green()
            else:
                title = "Relationship Update"
                description = (
                    f"<@{row.subject_id}> and <@{row.object_id}> had their "
                    f"`{relationship_type}` relationship updated."
                )
                color = discord.Color.orange()

            try:
                await channel.send(embed=discord.Embed(title=title, description=description, color=color))
            except (discord.HTTPException, discord.Forbidden, discord.NotFound):
                logger.warning(
                    "Failed to post admin relationship announcement. request_id=%s",
                    request_id,
                    exc_info=True,
                )
        # -------------------------------------------------------------------------
        # End temp methods
        # -------------------------------------------------------------------------

    async def _run_relationship_create(
            self,
            interaction: discord.Interaction,
            *,
            user: discord.User,
            target_user: discord.User,
            relationship_type: str,
    ) -> None:
        result: AdminRelationshipCreateResult = self.relationship_admin.create_relationship_for_users(
            initiator_id=user.id,
            target_id=target_user.id,
            relationship_type=relationship_type,
            guild_id=getattr(interaction.guild, "id", None),
            channel_id=getattr(interaction.channel, "id", None),
            admin_override_by=interaction.user.id,
        )

        if result.allowed:
            await self._maybe_post_admin_relationship_announcement(
                request_id=result.request_id,
                previous_status=result.previous_status,
            )

        await self._send_ephemeral(
            interaction,
            embed=build_admin_embed(
                title="Relationship Created" if result.allowed else "Relationship Create Failed",
                description=result.reason,
                style="success" if result.allowed else "error",
                action="moderator.relationship.create",
                reason_code=result.reason_code,
                audit_id=generate_admin_audit_id(prefix="RELMOD"),
            ),
        )

    async def _run_relationship_request_view(
            self,
            interaction: discord.Interaction,
            *,
            user: discord.User | None,
            request_id: str | None,
    ) -> None:
        result: AdminDebugRelationshipResult = self.relationship_admin.debug_relationship(
            user_id=user.id if user is not None else None,
            request_id=request_id,
        )

        if not result.allowed:
            await self._send_ephemeral(
                interaction,
                embed=build_admin_embed(
                    title="No Relationship Rows",
                    description=result.reason,
                    style="info",
                    action="moderator.relationship.request-view",
                    reason_code=result.reason_code,
                    audit_id=generate_admin_audit_id(prefix="MODREQ"),
                    next_step="Try a different user or provide a specific request ID.",
                ),
            )
            return

        chunks = self.relationship_service._chunk_message_lines(result.lines) if hasattr(self.relationship_service,
                                                                                         "_chunk_message_lines") else None
        if chunks is None:
            # local fallback
            chunks = []
            current = ""
            for line in result.lines:
                candidate = f"{current}\n{line}" if current else line
                if len(candidate) <= 1800:
                    current = candidate
                else:
                    if current:
                        chunks.append(current)
                    current = line
            if current:
                chunks.append(current)

        first = True
        for chunk in chunks:
            if first:
                await self._send_ephemeral(interaction, content=chunk)
                first = False
            else:
                await interaction.followup.send(chunk, ephemeral=True)

    async def _run_relationship_approve(
            self,
            interaction: discord.Interaction,
            *,
            request_id: str | None,
            user: discord.User | None,
    ) -> None:
        result: AdminRelationshipApproveResult = self.relationship_admin.approve_relationship_for_user(
            request_id=request_id,
            approver_id=user.id if user is not None else None,
            user_id=user.id if request_id is None and user is not None else None,
        )

        if result.allowed:
            await self._maybe_post_admin_relationship_announcement(
                request_id=result.request_id,
                previous_status=result.previous_status,
            )

        await self._send_ephemeral(
            interaction,
            embed=build_admin_embed(
                title="Relationship Request Approved" if result.allowed else "Approval Result",
                description=result.reason,
                style="success" if result.allowed else "error",
                action="moderator.relationship.approve",
                reason_code=result.reason_code,
                audit_id=generate_admin_audit_id(prefix="RELMOD"),
            ),
        )

    async def _run_relationship_request_update(
            self,
            interaction: discord.Interaction,
            *,
            request_id: str | None,
            user: discord.User | None,
            attribute: str,
            attribute_value: str,
    ) -> None:
        result: AdminRelationshipUpdateResult = self.relationship_admin.update_relationship_request_attribute(
            request_id=request_id,
            user_id=user.id if user is not None else None,
            attribute=attribute,
            attribute_value=attribute_value,
        )

        if result.allowed:
            await self._maybe_post_admin_relationship_announcement(
                request_id=result.request_id,
                previous_status=result.previous_status,
            )

        await self._send_ephemeral(
            interaction,
            embed=build_admin_embed(
                title="Relationship Request Updated" if result.allowed else "Request Update Result",
                description=result.reason,
                style="success" if result.allowed else "error",
                action="moderator.relationship.request-update",
                reason_code=result.reason_code,
                audit_id=generate_admin_audit_id(prefix="MODREQ"),
            ),
        )

    async def _run_relationship_type_list(self, interaction: discord.Interaction) -> None:
        rows = self.relationship_service.list_relationship_types(creatable_only=False)
        if not rows:
            await self._send_ephemeral(
                interaction,
                embed=build_admin_embed(
                    title="No Relationship Types",
                    description="No relationship types are currently registered.",
                    style="info",
                    action="moderator.relationship-type.list",
                    reason_code="NO_RELATIONSHIP_TYPES",
                    audit_id=generate_admin_audit_id(prefix="MODTYPE"),
                ),
            )
            return

        lines = ["### Relationship types"]
        for relationship_type, definition in rows[:50]:
            display_name = getattr(definition, "display_name", relationship_type)
            reverse_type = getattr(definition, "reverse_type", "unknown")
            creatable = getattr(definition, "creatable", False)
            exclusive = getattr(definition, "exclusive", False)
            allow_self = getattr(definition, "allow_self", False)
            lines.append(
                f"- `{relationship_type}` → display=`{display_name}`, reverse=`{reverse_type}`, "
                f"creatable=`{creatable}`, exclusive=`{exclusive}`, allow_self=`{allow_self}`"
            )

        chunks: list[str] = []
        current = ""
        for line in lines:
            candidate = f"{current}\n{line}" if current else line
            if len(candidate) <= 1800:
                current = candidate
            else:
                if current:
                    chunks.append(current)
                current = line
        if current:
            chunks.append(current)

        first = True
        for chunk in chunks:
            if first:
                await self._send_ephemeral(interaction, content=chunk)
                first = False
            else:
                await interaction.followup.send(chunk, ephemeral=True)

    async def _run_relationship_history_reset(
            self,
            interaction: discord.Interaction,
            *,
            user: discord.User,
    ) -> None:
        result: AdminActionResult = self.relationship_admin.reset_relationship_history_for_user(
            user_id=user.id,
        )

        await self._send_ephemeral(
            interaction,
            embed=build_admin_embed(
                title="Relationship History Reset" if result.allowed else "History Reset Result",
                description=result.reason,
                style="success" if result.allowed else "error",
                action="moderator.relationship.user-clear-history",
                reason_code=result.reason_code,
                audit_id=generate_admin_audit_id(prefix="MODUSER"),
            ),
        )

    async def _confirm_clear_relationship_history_prompt(
        self,
        interaction: discord.Interaction,
        *,
        user: discord.User,
    ) -> None:
        audit_id = generate_admin_audit_id(prefix="MODUSER")
        await self._send_ephemeral(
            interaction,
            embed=build_admin_embed(
                title="Confirm History Reset",
                description=(
                    f"You are about to clear all relationship history for <@{user.id}>.\n"
                    "This action is destructive and cannot be undone."
                ),
                style="warning",
                action="moderator.relationship.user-clear-history",
                reason_code="CONFIRMATION_REQUIRED",
                audit_id=audit_id,
                next_step="Confirm below to continue, or cancel to keep the user's history intact.",
            ),
            view=AdminActionConfirmView(
                owner_id=interaction.user.id,
                action="moderator.relationship.user-clear-history",
                audit_id=audit_id,
                confirm_label="Confirm Reset",
                confirm_style=discord.ButtonStyle.danger,
                confirm_callback=lambda confirm_interaction: self._confirm_clear_relationship_history(
                    confirm_interaction,
                    audit_id=audit_id,
                    user=user,
                ),
            ),
        )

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
        return [
            app_commands.Choice(name=relationship_type, value=relationship_type)
            for relationship_type in self._relationship_type_choices(current=current)
        ][:25]

    async def _request_id_autocomplete(
            self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        query = current.lower().strip()
        scoped_user = getattr(getattr(interaction, "namespace", None), "user", None)
        request_ids = self.relationship_queries.collect_request_ids_for_autocomplete(interaction)

        if scoped_user is not None:
            filtered: list[str] = []
            for request_id in request_ids:
                rows = self.relationship_queries.list_relationship_records(request_id=request_id)
                if any(
                        scoped_user.id in {
                            getattr(row, "subject_id", None),
                            getattr(row, "object_id", None),
                        }
                        for row in rows
                ):
                    filtered.append(request_id)
            request_ids = filtered

        return [
            app_commands.Choice(name=request_id, value=request_id)
            for request_id in request_ids
            if not query or query in request_id.lower()
        ][:25]

    async def _confirm_admin_restart(self, interaction: discord.Interaction, *, audit_id: str) -> None:
        remaining = self._remaining_cooldown(
            action="admin.restart",
            user_id=interaction.user.id,
            cooldown_seconds=ADMIN_RESTART_COOLDOWN_SECONDS,
        )
        if remaining > 0:
            await interaction.response.edit_message(
                embed=build_admin_embed(
                    title="Restart Cooling Down",
                    description=(
                        "A restart was already requested recently. "
                        f"Try again in about {self._format_cooldown_seconds(remaining)} seconds."
                    ),
                    style="warning",
                    action="admin.restart",
                    reason_code="COOLDOWN_ACTIVE",
                    audit_id=audit_id,
                ),
                view=None,
            )
            return

        role_ids = {role.id for role in interaction.user.roles} if isinstance(interaction.user, discord.Member) else set()
        self._mark_cooldown(action="admin.restart", user_id=interaction.user.id)
        await interaction.response.edit_message(
            embed=build_admin_embed(
                title="Restart Authorized",
                description="Starting graceful shutdown...",
                style="warning",
                action="admin.restart",
                reason_code="RESTART_INITIATED",
                audit_id=audit_id,
            ),
            view=None,
        )
        record_pending_restart_ack = getattr(self.bot.status_service, "record_pending_restart_ack", None)  # type: ignore[attr-defined]
        if callable(record_pending_restart_ack):
            record_pending_restart_ack(
                application_id=interaction.application_id,
                interaction_token=interaction.token,
                action="admin.restart",
                audit_id=audit_id,
            )
        execution = await self.restart_service.execute_restart(
            request=RestartRequest(user_id=interaction.user.id, role_ids=role_ids),
            announce_restart=self._announce_restart,
            shutdown=self._shutdown_bot,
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
            clear_pending_restart_ack = getattr(self.bot.status_service, "clear_pending_restart_ack", None)  # type: ignore[attr-defined]
            if callable(clear_pending_restart_ack):
                clear_pending_restart_ack()
            await self._send_ephemeral(
                interaction,
                embed=build_admin_embed(
                    title="Restart Failed",
                    description=execution.reason,
                    style="error",
                    action="admin.restart",
                    reason_code=execution.reason_code,
                    audit_id=audit_id,
                    next_step="Check bot logs and restart prerequisites before trying again.",
                ),
            )

    async def _confirm_clear_relationship_history(
        self,
        interaction: discord.Interaction,
        *,
        audit_id: str,
        user: discord.User,
    ) -> None:
        await self._run_relationship_history_reset(interaction, user=user)

    @admin_group.command(name="help", description="Show the admin command map and common workflows.")
    async def admin_help(self, interaction: discord.Interaction) -> None:
        audit_id = generate_admin_audit_id(prefix="ADMHELP")
        if await self._deny_if_not_admin(interaction, action="admin.help", audit_id=audit_id):
            return
        embed = build_admin_embed(
            title="Admin Command Help",
            description="Use `/admin ...` for operator-level runtime controls. Moderator relationship workflows live under `/moderator ...`.",
            style="info",
            action="admin.help",
            reason_code="HELP_OPENED",
            audit_id=audit_id,
        )
        embed.add_field(
            name="Core Actions",
            value=(
                "`/admin restart`\n"
                "`/admin config view`\n"
                "`/admin config set`\n"
                "`/moderator help`"
            ),
            inline=False,
        )
        embed.add_field(
            name="Moderator Actions",
            value=(
                "`/moderator relationship guide`\n"
                "`/moderator relationship create`\n"
                "`/moderator relationship approve`\n"
                "`/moderator relationship request-view`\n"
                "`/moderator relationship request-update`\n"
                "`/moderator relationship user-view`\n"
                "`/moderator relationship user-clear-history`\n"
                "`/moderator relationship-type list`"
            ),
            inline=False,
        )
        embed.add_field(
            name="Suggested Workflows",
            value=(
                "Review a request: `/moderator relationship request-view`\n"
                "Use guided moderator flow: `/moderator relationship guide`\n"
                "Inspect configuration categories: `/admin config view category:Channels`"
            ),
            inline=False,
        )
        await self._send_ephemeral(interaction, embed=embed)

    @moderator_group.command(name="help", description="Show the moderator command map and common workflows.")
    async def moderator_help(self, interaction: discord.Interaction) -> None:
        audit_id = generate_admin_audit_id(prefix="MODHELP")
        if await self._deny_if_not_moderator(interaction, action="moderator.help", audit_id=audit_id):
            return
        embed = build_admin_embed(
            title="Moderator Command Help",
            description="Use `/moderator ...` for relationship review and moderation workflows. Admins can use these commands too.",
            style="info",
            action="moderator.help",
            reason_code="HELP_OPENED",
            audit_id=audit_id,
        )
        embed.add_field(
            name="Relationship Actions",
            value=(
                "`/moderator relationship guide`\n"
                "`/moderator relationship create`\n"
                "`/moderator relationship approve`\n"
                "`/moderator relationship request-view`\n"
                "`/moderator relationship request-update`\n"
                "`/moderator relationship user-view`\n"
                "`/moderator relationship user-clear-history`\n"
                "`/moderator relationship-type list`"
            ),
            inline=False,
        )
        embed.add_field(
            name="Operator Note",
            value="Use `/admin ...` for restart and runtime configuration actions.",
            inline=False,
        )
        await self._send_ephemeral(interaction, embed=embed)

    @admin_group.command(name="restart", description="Admin-only graceful restart.")
    async def admin_restart(self, interaction: discord.Interaction) -> None:
        audit_id = generate_admin_audit_id(prefix="RST")
        if interaction.guild is None:
            await self._send_ephemeral(
                interaction,
                embed=build_admin_embed(
                    title="Access Denied",
                    description="This command is only available in servers.",
                    style="error",
                    action="admin.restart",
                    reason_code="GUILD_ONLY",
                    audit_id=audit_id,
                ),
            )
            return

        remaining = self._remaining_cooldown(
            action="admin.restart",
            user_id=interaction.user.id,
            cooldown_seconds=ADMIN_RESTART_COOLDOWN_SECONDS,
        )
        if remaining > 0:
            await self._send_ephemeral(
                interaction,
                embed=build_admin_embed(
                    title="Restart Cooling Down",
                    description=(
                        "A restart was already requested recently. "
                        f"Try again in about {self._format_cooldown_seconds(remaining)} seconds."
                    ),
                    style="warning",
                    action="admin.restart",
                    reason_code="COOLDOWN_ACTIVE",
                    audit_id=audit_id,
                ),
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
            await self._send_ephemeral(
                interaction,
                embed=build_admin_embed(
                    title="Restart Denied",
                    description=decision.reason,
                    style="error",
                    action="admin.restart",
                    reason_code=decision.reason_code,
                    audit_id=audit_id,
                    next_step="Verify your admin allowlist or role access, then retry.",
                ),
            )
            return

        logger.info(
            "audit.command.admin.restart.preflight user_id=%s guild_id=%s reason_code=%s audit_id=%s",
            interaction.user.id,
            getattr(interaction.guild, "id", None),
            decision.reason_code,
            audit_id,
        )
        await self._send_ephemeral(
            interaction,
            embed=build_admin_embed(
                title="Confirm Restart",
                description=(
                    "This will stop the bot, clear guild-scoped slash commands during shutdown, "
                    "and rely on the service manager to bring it back."
                ),
                style="warning",
                action="admin.restart",
                reason_code="CONFIRMATION_REQUIRED",
                audit_id=audit_id,
                next_step="Confirm below to continue, or cancel to leave the bot running.",
            ),
            view=AdminActionConfirmView(
                owner_id=interaction.user.id,
                action="admin.restart",
                audit_id=audit_id,
                confirm_label="Confirm Restart",
                confirm_style=discord.ButtonStyle.danger,
                confirm_callback=lambda confirm_interaction: self._confirm_admin_restart(
                    confirm_interaction,
                    audit_id=audit_id,
                ),
            ),
        )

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

    @config_group.command(name="view", description="View and edit runtime override settings.")
    @app_commands.describe(category="Optional task-oriented category to focus on")
    @app_commands.autocomplete(category=_config_category_autocomplete)
    async def config_view(self, interaction: discord.Interaction, category: str | None = None) -> None:
        audit_id = generate_admin_audit_id(prefix="CFG")
        if interaction.guild is None:
            await self._send_ephemeral(
                interaction,
                embed=build_admin_embed(
                    title="Access Denied",
                    description="This command is only available in servers.",
                    style="error",
                    action="admin.config.view",
                    reason_code="GUILD_ONLY",
                    audit_id=audit_id,
                ),
            )
            return
        if await self._deny_if_not_admin(interaction, action="admin.config.view", audit_id=audit_id):
            return
        normalized_category = None if category is None else category.strip().lower()
        if normalized_category is not None and normalized_category not in CONFIG_CATEGORY_MAP:
            await self._send_ephemeral(
                interaction,
                embed=build_admin_embed(
                    title="Unknown Config Category",
                    description=f"`{category}` is not a recognized config category.",
                    style="error",
                    action="admin.config.view",
                    reason_code="UNKNOWN_CONFIG_CATEGORY",
                    audit_id=audit_id,
                ),
            )
            return
        await self._send_ephemeral(
            interaction,
            embed=self._build_config_view_embed(audit_id=audit_id, category=normalized_category),
            view=VariableSelectView(owner=self),
        )

    @config_group.command(name="set", description="Set or clear a runtime override directly.")
    @app_commands.describe(
        key="Runtime setting key",
        value="New value; omit to clear the override",
        validate_only="Validate and preview the change without saving it",
    )
    @app_commands.autocomplete(key=_config_key_autocomplete)
    async def config_set(
        self,
        interaction: discord.Interaction,
        key: str,
        value: str | None = None,
        validate_only: bool = False,
    ) -> None:
        audit_id = generate_admin_audit_id(prefix="CFG")
        if interaction.guild is None:
            await self._send_ephemeral(
                interaction,
                embed=build_admin_embed(
                    title="Access Denied",
                    description="This command is only available in servers.",
                    style="error",
                    action="admin.config.set",
                    reason_code="GUILD_ONLY",
                    audit_id=audit_id,
                ),
            )
            return
        if await self._deny_if_not_admin(interaction, action="admin.config.set", audit_id=audit_id):
            return
        if not validate_only:
            remaining = self._remaining_cooldown(
                action="admin.config.set",
                user_id=interaction.user.id,
                cooldown_seconds=ADMIN_CONFIG_SET_COOLDOWN_SECONDS,
            )
            if remaining > 0:
                await self._send_ephemeral(
                    interaction,
                    embed=build_admin_embed(
                        title="Config Update Cooling Down",
                        description=(
                            "A config write was just submitted. "
                            f"Try again in about {self._format_cooldown_seconds(remaining)} seconds."
                        ),
                        style="warning",
                        action="admin.config.set",
                        reason_code="COOLDOWN_ACTIVE",
                        audit_id=audit_id,
                    ),
                )
                return
        if key not in ADMIN_SETUP_VISIBLE_ENV_VARS:
            await self._send_ephemeral(
                interaction,
                embed=build_admin_embed(
                    title="Unknown Setting",
                    description=f"`{key}` is not an editable runtime override key.",
                    style="error",
                    action="admin.config.set",
                    reason_code="UNKNOWN_OVERRIDE_KEY",
                    audit_id=audit_id,
                ),
            )
            return

        raw_value = "" if value is None else value.strip()
        if raw_value:
            try:
                validate_override_value(key, raw_value)
            except ConfigError as exc:
                await self._send_ephemeral(
                    interaction,
                    embed=build_admin_embed(
                        title="Validation Failed",
                        description=f"Invalid value: {exc}",
                        style="error",
                        action="admin.config.set",
                        reason_code=exc.reason_code,
                        audit_id=audit_id,
                    ),
                )
                return

        current_value = self.get_current_value(key)
        pending_value = "<clear override>" if not raw_value else ("<hidden>" if key in SENSITIVE_ENV_VARS else raw_value)
        categories = ", ".join(self._config_categories_for_key(key))
        impact_summary = self._config_impact_summary(key)
        if validate_only:
            embed = build_admin_embed(
                title="Validation Passed",
                description=f"`{key}` is valid and ready to apply.",
                style="info",
                action="admin.config.set",
                reason_code="VALIDATION_OK",
                audit_id=audit_id,
                next_step="Re-run this command without `validate_only:true` to save the change.",
            )
            embed.add_field(name="Categories", value=categories[:1024], inline=False)
            embed.add_field(name="Current Value", value=str(current_value)[:1024], inline=False)
            embed.add_field(name="Pending Value", value=str(pending_value)[:1024], inline=False)
            embed.add_field(name="Impact Summary", value=impact_summary[:1024], inline=False)
            await self._send_ephemeral(interaction, embed=embed)
            return

        overrides = self.get_overrides()
        if raw_value:
            overrides[key] = raw_value
        else:
            overrides.pop(key, None)
        self._mark_cooldown(action="admin.config.set", user_id=interaction.user.id)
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
        embed.add_field(name="Categories", value=categories[:1024], inline=False)
        embed.add_field(name="Current Value", value=str(current_value)[:1024], inline=False)
        embed.add_field(name="Pending Value", value=str(pending_value)[:1024], inline=False)
        embed.add_field(name="Impact Summary", value=impact_summary[:1024], inline=False)
        embed.add_field(name="Config File", value=str(path)[:1024], inline=False)
        await self._send_ephemeral(interaction, embed=embed)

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
        audit_id = generate_admin_audit_id(prefix="RELMOD")
        if await self._deny_if_not_moderator(interaction, action="moderator.relationship.create", audit_id=audit_id):
            return
        self._sync_display_names(interaction.user, user, target_user)
        await self._run_relationship_create(
            interaction,
            user=user,
            target_user=target_user,
            relationship_type=relationship_type,
        )

    @relationship_group.command(name="guide", description="Open a guided relationship admin workflow.")
    async def relationship_guide(self, interaction: discord.Interaction) -> None:
        audit_id = generate_admin_audit_id(prefix="MODGUIDE")
        if await self._deny_if_not_moderator(interaction, action="moderator.relationship.guide", audit_id=audit_id):
            return
        await self._send_ephemeral(
            interaction,
            embed=build_admin_embed(
                title="Relationship Moderator Guide",
                description="Choose a guided workflow below for common relationship moderation tasks.",
                style="info",
                action="moderator.relationship.guide",
                reason_code="GUIDED_FLOW_OPENED",
                audit_id=audit_id,
            ),
            view=AdminRelationshipGuideView(cog=self),
        )

    @relationship_group.command(name="approve", description="Approve a pending relationship request by request ID or user.")
    @app_commands.describe(
        request_id="Relationship request ID; optional if selecting the user",
        user="User approving the request; optional if selecting the request ID",
    )
    @app_commands.autocomplete(request_id=_request_id_autocomplete)
    async def relationship_approve(
        self,
        interaction: discord.Interaction,
        request_id: str | None = None,
        user: discord.User | None = None,
    ) -> None:
        audit_id = generate_admin_audit_id(prefix="RELMOD")
        if await self._deny_if_not_moderator(interaction, action="moderator.relationship.approve", audit_id=audit_id):
            return
        self._sync_display_names(interaction.user, user)
        await self._run_relationship_approve(interaction, request_id=request_id, user=user)

    @relationship_group.command(name="request-view", description="View relationship request details.")
    @app_commands.describe(user="Optional user to scope results", request_id="Optional relationship request ID")
    @app_commands.autocomplete(request_id=_request_id_autocomplete)
    async def relationship_request_view(
        self,
        interaction: discord.Interaction,
        user: discord.User | None = None,
        request_id: str | None = None,
    ) -> None:
        audit_id = generate_admin_audit_id(prefix="MODREQ")
        if await self._deny_if_not_moderator(interaction, action="moderator.relationship.request-view", audit_id=audit_id):
            return
        self._sync_display_names(interaction.user, user)
        await self._run_relationship_request_view(interaction, user=user, request_id=request_id)

    @relationship_group.command(name="request-update", description="Update a relationship request attribute.")
    @app_commands.describe(
        user="User tied to the request; optional if providing a request ID",
        request_id="Request ID to update; optional if selecting the user",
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
        attribute: str,
        attribute_value: str,
        user: discord.User | None = None,
        request_id: str | None = None,
    ) -> None:
        audit_id = generate_admin_audit_id(prefix="MODREQ")
        if await self._deny_if_not_moderator(interaction, action="moderator.relationship.request-update", audit_id=audit_id):
            return
        self._sync_display_names(interaction.user, user)
        await self._run_relationship_request_update(
            interaction=interaction,
            request_id=request_id,
            user=user,
            attribute=attribute,
            attribute_value=attribute_value,
        )

    @relationship_group.command(name="user-view", description="View all relationship rows for a user.")
    @app_commands.describe(user="Target user")
    async def relationship_user_view(self, interaction: discord.Interaction, user: discord.User) -> None:
        audit_id = generate_admin_audit_id(prefix="MODUSER")
        if await self._deny_if_not_moderator(interaction, action="moderator.relationship.user-view", audit_id=audit_id):
            return
        self._sync_display_names(interaction.user, user)
        await self._run_relationship_request_view(interaction, user=user, request_id=None)

    @relationship_group.command(name="user-clear-history", description="Clear all relationship history for a user.")
    @app_commands.describe(user="Target user")
    async def relationship_user_clear_history(self, interaction: discord.Interaction, user: discord.User) -> None:
        audit_id = generate_admin_audit_id(prefix="MODUSER")
        if await self._deny_if_not_moderator(interaction, action="moderator.relationship.user-clear-history", audit_id=audit_id):
            return
        self._sync_display_names(interaction.user, user)
        await self._confirm_clear_relationship_history_prompt(interaction, user=user)

    @relationship_type_group.command(name="list", description="View all relationship types.")
    async def relationship_type_list(self, interaction: discord.Interaction) -> None:
        audit_id = generate_admin_audit_id(prefix="MODTYPE")
        if await self._deny_if_not_moderator(interaction, action="moderator.relationship-type.list", audit_id=audit_id):
            return
        await self._run_relationship_type_list(interaction)


async def setup(bot: commands.Bot) -> None:
    restart_service: RestartService = bot.restart_service  # type: ignore[attr-defined]
    relationship_service: RelationshipService = bot.relationship_service  # type: ignore[attr-defined]
    command_guild_id = getattr(bot, "command_guild_id", None)
    if command_guild_id is None:
        raise ValueError("command_guild_id is required for AdminCog setup.")

    await bot.add_cog(
        AdminCog(
            bot=bot,
            restart_service=restart_service,
            relationship_service=relationship_service,
        ),
        guild=discord.Object(id=command_guild_id),
    )
