from __future__ import annotations

import json
import logging
from datetime import datetime

import discord
from discord import app_commands
from discord.ext import commands

from bot.services.relationship_service import RelationshipService
from bot.services.restart_service import RestartRequest, RestartService
from bot.utils.admin_ui import build_admin_embed, generate_admin_audit_id
from bot.utils.config import load_runtime_overrides, save_runtime_overrides
from bot.utils.permissions import (
    check_relationship_accept_permission,
    check_relationship_create_permission,
    check_relationship_end_permission,
)


logger = logging.getLogger(__name__)
DASHBOARD_MARKER_TEXT = "relationship-dashboard-static-v1"
RELATIONSHIP_VIEW_PAGE_SIZE = 8

# UI Constants
EMBED_COLORS = {
    "primary": discord.Color.blurple(),
    "success": discord.Color.green(),
    "error": discord.Color.red(),
    "warning": discord.Color.orange(),
    "info": discord.Color.blue(),
}

EMOJIS = {
    "heart": "❤️",
    "broken_heart": "💔",
    "checkmark": "✅",
    "cross": "❌",
    "warning": "⚠️",
    "info": "ℹ️",
    "arrow_right": "➡️",
    "arrow_left": "⬅️",
    "family": "👨‍👩‍👧‍👦",
    "paw": "🐾",
    "crown": "👑",
    "clock": "🕐",
    "sparkles": "✨",
}

ANNOUNCEMENT_TEMPLATE_KEYS: dict[str, str] = {
    "pet": "RELATIONSHIP_ANNOUNCEMENT_TEMPLATE_PET",
    "partner": "RELATIONSHIP_ANNOUNCEMENT_TEMPLATE_PARTNER",
    "generic": "RELATIONSHIP_ANNOUNCEMENT_TEMPLATE_GENERIC",
    "ended": "RELATIONSHIP_ANNOUNCEMENT_TEMPLATE_ENDED",
    "member_left": "RELATIONSHIP_ANNOUNCEMENT_TEMPLATE_MEMBER_LEFT",
}

TYPE_UPSERT_PRESETS: dict[str, dict[str, object]] = {
    "directional_default": {
        "reverse_suffix": "_reverse",
        "creatable": True,
        "exclusive": False,
        "allow_self": False,
        "temporary": False,
        "active": True,
    },
    "reciprocal_shared": {
        "reverse_same_as_forward": True,
        "creatable": True,
        "exclusive": False,
        "allow_self": False,
        "temporary": False,
        "active": True,
    },
    "exclusive_pair": {
        "reverse_same_as_forward": True,
        "creatable": True,
        "exclusive": True,
        "allow_self": False,
        "temporary": False,
        "active": True,
    },
    "temporary_directional": {
        "reverse_suffix": "_reverse",
        "creatable": True,
        "exclusive": False,
        "allow_self": False,
        "temporary": True,
        "active": True,
    },
}

ADMIN_ACTION_CHOICES: tuple[tuple[str, str, str], ...] = (
    ("create_for_users", "Create For Users", "Create and approve a relationship between two users."),
    ("approve_for_user", "Approve For User", "Approve a pending relationship request on behalf of a selected user."),
)

ADMIN_REQUEST_ATTRIBUTE_CHOICES: tuple[tuple[str, str], ...] = (
    ("status", "Status"),
    ("confirmed_at", "Confirmation Time"),
)

ADMIN_ACTION_GUIDANCE: dict[str, dict[str, object]] = {
    "create_for_users": {
        "required": ["`user`, `target_user`, `relationship_type`"],
        "optional": [],
        "examples": [
            "/admin_relationship action:create_for_users user:@handler target_user:@pet relationship_type:owns_pet",
        ],
    },
    "approve_for_user": {
        "required": ["`request_id`, `user`"],
        "optional": [],
        "examples": [
            "/admin_relationship action:approve_for_user request_id:REL-000123 user:@pet",
        ],
    },
}


class RelationshipActionModal(discord.ui.Modal, title="Relationship Actions"):
    def __init__(self, *, cog: "RelationshipCog") -> None:
        super().__init__()
        self.cog = cog

        self.action = discord.ui.TextInput(
            label="Action",
            placeholder="create, view, end, accept, reject, or cancel_request",
            style=discord.TextStyle.short,
            required=True,
            max_length=20,
        )
        self.add_item(self.action)

        self.target_user = discord.ui.TextInput(
            label="Target User (optional)",
            placeholder="@username or user ID (leave empty for self/view)",
            style=discord.TextStyle.short,
            required=False,
            max_length=100,
        )
        self.add_item(self.target_user)

        self.relationship_type = discord.ui.TextInput(
            label="Relationship Type (for create/end)",
            placeholder="e.g., owns_pet, significant_other (optional)",
            style=discord.TextStyle.short,
            required=False,
            max_length=50,
        )
        self.add_item(self.relationship_type)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        action = str(self.action.value).strip().lower()
        target_input = str(self.target_user.value).strip() if self.target_user.value else None
        relationship_type = str(self.relationship_type.value).strip() if self.relationship_type.value else None

        # Validate action
        valid_actions = {"create", "view", "end", "accept", "reject", "cancel_request"}
        if action not in valid_actions:
            embed = discord.Embed(
                title="❌ Invalid Action",
                description=f"Valid actions: {', '.join(sorted(valid_actions))}",
                color=EMBED_COLORS["error"],
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        # Parse target user
        target_user = None
        if target_input:
            # Try to parse as mention or user ID
            if target_input.startswith("<@") and target_input.endswith(">"):
                # Extract user ID from mention
                try:
                    user_id = int(target_input[2:-1].lstrip("!"))
                    target_user = interaction.guild.get_member(user_id) if interaction.guild else None
                    if not target_user:
                        target_user = self.cog.bot.get_user(user_id)
                except (ValueError, IndexError):
                    pass
            elif target_input.isdigit():
                # Try as user ID
                try:
                    user_id = int(target_input)
                    target_user = interaction.guild.get_member(user_id) if interaction.guild else None
                    if not target_user:
                        target_user = self.cog.bot.get_user(user_id)
                except ValueError:
                    pass
            else:
                # Try to find by name
                if interaction.guild:
                    target_user = discord.utils.find(
                        lambda m: m.display_name.lower() == target_input.lower() or str(m).lower() == target_input.lower(),
                        interaction.guild.members
                    )

            if not target_user and target_input:
                embed = discord.Embed(
                    title="❌ User Not Found",
                    description=f"Could not find user: {target_input}",
                    color=EMBED_COLORS["error"],
                )
                await interaction.response.send_message(embed=embed, ephemeral=True)
                return

        # Update display name cache for target user if found
        if target_user:
            self.cog.relationship_service.update_user_display_name(
                user_id=target_user.id,
                display_name=target_user.display_name,
            )

        # Execute the action
        await self.cog._run_relationship_action(
            interaction,
            action=action,
            user=target_user,
            relationship_type=relationship_type
        )


class RelationshipGuidedFlowView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=180)
        self.add_item(RelationshipActionSelect())


class RelationshipActionSelect(discord.ui.Select):
    def __init__(self) -> None:
        options = [
            discord.SelectOption(
                label="Create",
                value="create",
                description="Start a new relationship request with another user.",
                emoji="💌",
            ),
            discord.SelectOption(
                label="End",
                value="end",
                description="End one of your active relationships.",
                emoji="💔",
            ),
            discord.SelectOption(
                label="View",
                value="view",
                description="See your current relationships.",
                emoji="📖",
            ),
            discord.SelectOption(
                label="Accept",
                value="accept",
                description="Accept one of your pending requests.",
                emoji="✅",
            ),
            discord.SelectOption(
                label="Reject",
                value="reject",
                description="Reject one of your pending requests.",
                emoji="❌",
            ),
            discord.SelectOption(
                label="Cancel Request",
                value="cancel_request",
                description="Cancel one of your outgoing pending requests.",
                emoji="🛑",
            ),
        ]
        super().__init__(
            placeholder="Pick what you want to do...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        selected = self.values[0]
        guidance = {
            "create": (
                "### Create\n"
                "Pick who you want to request:\n"
                "- `/relationship action:create user:@member`"
            ),
            "end": (
                "### End\n"
                "If you already know the user:\n"
                "- `/relationship action:end user:@member`\n\n"
                "If not, run:\n"
                "- `/relationship action:end`\n"
                "to see active relationships you can end."
            ),
            "view": (
                "### View\n"
                "Show your relationships:\n"
                "- `/relationship action:view`"
            ),
            "accept": (
                "### Accept\n"
                "If you already know the user:\n"
                "- `/relationship action:accept user:@member`\n\n"
                "If not, run:\n"
                "- `/relationship action:accept`\n"
                "to see pending requests you can accept."
            ),
            "reject": (
                "### Reject\n"
                "If you already know the user:\n"
                "- `/relationship action:reject user:@member`\n\n"
                "If not, run:\n"
                "- `/relationship action:reject`\n"
                "to see pending requests you can reject."
            ),
            "cancel_request": (
                "### Cancel Request\n"
                "If you already know the user:\n"
                "- `/relationship action:cancel_request user:@member`\n\n"
                "If not, run:\n"
                "- `/relationship action:cancel_request`\n"
                "to see your outgoing requests you can cancel."
            ),
        }
        await interaction.response.edit_message(content=guidance[selected], view=None)


class RelationshipRequestActionView(discord.ui.View):
    def __init__(self, *, request_id: str, target_id: int) -> None:
        super().__init__(timeout=None)
        self.request_id = request_id
        self.target_id = target_id

        accept_button = discord.ui.Button(
            label="Accept",
            style=discord.ButtonStyle.success,
            custom_id=f"relreq:accept:{request_id}:{target_id}",
        )
        reject_button = discord.ui.Button(
            label="Deny",
            style=discord.ButtonStyle.danger,
            custom_id=f"relreq:reject:{request_id}:{target_id}",
        )
        report_button = discord.ui.Button(
            label="Report",
            style=discord.ButtonStyle.secondary,
            custom_id=f"relreq:report:{request_id}:{target_id}",
        )
        self.add_item(accept_button)
        self.add_item(reject_button)
        self.add_item(report_button)


class RelationshipDashboardView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=None)

        self.add_item(
            discord.ui.Button(
                label="Create / Start",
                style=discord.ButtonStyle.success,
                emoji="💞",
                custom_id="relhub:create",
            )
        )
        self.add_item(
            discord.ui.Button(
                label="End Relationship",
                style=discord.ButtonStyle.danger,
                emoji="💔",
                custom_id="relhub:end",
            )
        )
        self.add_item(
            discord.ui.Button(
                label="View Relationships",
                style=discord.ButtonStyle.secondary,
                emoji="📖",
                custom_id="relhub:view",
            )
        )
        self.add_item(
            discord.ui.Button(
                label="Accept Request",
                style=discord.ButtonStyle.primary,
                emoji="✅",
                custom_id="relhub:accept",
            )
        )
        self.add_item(
            discord.ui.Button(
                label="Reject Request",
                style=discord.ButtonStyle.primary,
                emoji="❌",
                custom_id="relhub:reject",
            )
        )
        self.add_item(
            discord.ui.Button(
                label="Cancel Request",
                style=discord.ButtonStyle.secondary,
                emoji="🛑",
                custom_id="relhub:cancel_request",
            )
        )


class RelationshipViewPagination(discord.ui.View):
    def __init__(
        self,
        *,
        cog: "RelationshipCog",
        viewer_id: int,
        rows: list[object],
        perspective_user_id: int,
        title: str,
    ) -> None:
        super().__init__(timeout=180)
        self.cog = cog
        self.viewer_id = viewer_id
        self.rows = rows
        self.perspective_user_id = perspective_user_id
        self.title = title
        self.page_index = 0
        self.page_size = RELATIONSHIP_VIEW_PAGE_SIZE
        # Collect display names for all users in the relationships
        user_ids = set()
        for row in rows:
            user_ids.add(row.subject_id)
            user_ids.add(row.object_id)
        self.display_names = {user_id: self.cog.relationship_service.get_user_display_name(user_id=user_id) or f"<@{user_id}>" for user_id in user_ids}
        self._sync_button_states()

    @property
    def total_pages(self) -> int:
        return max(1, (len(self.rows) + self.page_size - 1) // self.page_size)

    def _sync_button_states(self) -> None:
        self.prev_page.disabled = self.page_index <= 0
        self.next_page.disabled = self.page_index >= self.total_pages - 1

    def build_embed_for_page(self) -> discord.Embed:
        page_rows = self.cog._slice_relationship_page(rows=self.rows, page_index=self.page_index, page_size=self.page_size)
        table_lines = self.cog._build_relationship_table_lines(
            rows=page_rows,
            perspective_user_id=self.perspective_user_id,
            start_index=(self.page_index * self.page_size) + 1,
            display_names=self.display_names,
        )

        embed = discord.Embed(
            title=f"{EMOJIS['family']} {self.title}",
            description="\n".join(
                [
                    f"{EMOJIS['info']} Showing active relationships {((self.page_index * self.page_size) + 1)}–"
                    f"{min((self.page_index + 1) * self.page_size, len(self.rows))} of {len(self.rows)}.",
                    "```",
                    *table_lines,
                    "```",
                ]
            ),
            color=EMBED_COLORS["primary"],
        )
        embed.set_footer(text=f"{EMOJIS['arrow_left']} Page {self.page_index + 1}/{self.total_pages} {EMOJIS['arrow_right']}")
        return embed

    async def _ensure_owner(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.viewer_id:
            return True
        await interaction.response.send_message("Only the command invoker can use these pagination buttons.", ephemeral=True)
        return False

    @discord.ui.button(label="Previous", style=discord.ButtonStyle.secondary)
    async def prev_page(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        if not await self._ensure_owner(interaction):
            return
        self.page_index = max(0, self.page_index - 1)
        self._sync_button_states()
        await interaction.response.edit_message(embed=self.build_embed_for_page(), view=self)

    @discord.ui.button(label="Next", style=discord.ButtonStyle.secondary)
    async def next_page(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        if not await self._ensure_owner(interaction):
            return
        self.page_index = min(self.total_pages - 1, self.page_index + 1)
        self._sync_button_states()
        await interaction.response.edit_message(embed=self.build_embed_for_page(), view=self)


class RelationshipActionUserSelect(discord.ui.UserSelect):
    def __init__(self, *, cog: "RelationshipCog", action: str) -> None:
        self.cog = cog
        self.action = action
        super().__init__(
            placeholder="Select a member...",
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        selected_user = self.values[0]
        # Update display name cache for selected user
        self.cog.relationship_service.update_user_display_name(
            user_id=selected_user.id,
            display_name=selected_user.display_name,
        )
        await self.cog._run_relationship_action(interaction, action=self.action, user=selected_user)


class RelationshipActionUserSelectView(discord.ui.View):
    def __init__(self, *, cog: "RelationshipCog", action: str) -> None:
        super().__init__(timeout=120)
        self.add_item(RelationshipActionUserSelect(cog=cog, action=action))


class RelationshipCreateTypeSelect(discord.ui.Select):
    def __init__(
        self,
        *,
        cog: "RelationshipCog",
        target_user: discord.User | discord.Member,
        creatable_types: list[tuple[str, object]],
    ) -> None:
        self.cog = cog
        self.target_user = target_user
        options = [
            discord.SelectOption(
                label=str(getattr(definition, "display_name", relationship_type))[:100],
                value=relationship_type,
                description=f"Create a {relationship_type} request."[:100],
            )
            for relationship_type, definition in creatable_types[:25]
        ]
        super().__init__(
            placeholder="Select relationship type...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        relationship_type = self.values[0]
        relationship_def = self.cog.relationship_service.relationship_types.get(relationship_type)
        if relationship_def is None:
            await interaction.response.edit_message(
                content="That relationship type is no longer available. Please try again.",
                view=None,
            )
            return

        if relationship_def.reverse_type == relationship_type:
            await self.cog._create_relationship_request(
                interaction=interaction,
                user=self.target_user,
                relationship_type=relationship_type,
            )
            return

        await interaction.response.edit_message(
            content=f"Choose your role for `{self.cog.relationship_service.get_relationship_display_name(relationship_type)}` with <@{self.target_user.id}>:",
            view=RelationshipCreateRoleSelectView(
                cog=self.cog,
                target_user=self.target_user,
                relationship_type=relationship_type,
            ),
        )


class RelationshipCreateTypeSelectView(discord.ui.View):
    def __init__(
        self,
        *,
        cog: "RelationshipCog",
        target_user: discord.User | discord.Member,
        creatable_types: list[tuple[str, object]],
    ) -> None:
        super().__init__(timeout=120)
        self.add_item(
            RelationshipCreateTypeSelect(
                cog=cog,
                target_user=target_user,
                creatable_types=creatable_types,
            )
        )


class RelationshipCreateRoleSelect(discord.ui.Select):
    def __init__(
        self,
        *,
        cog: "RelationshipCog",
        target_user: discord.User | discord.Member,
        relationship_type: str,
    ) -> None:
        self.cog = cog
        self.target_user = target_user
        self.relationship_type = relationship_type

        rel_def = self.cog.relationship_service.relationship_types.get(relationship_type)
        if rel_def is None:
            options = []
        else:
            reverse_display = self.cog.relationship_service.get_relationship_display_name(rel_def.reverse_type)
            forward_display = self.cog.relationship_service.get_relationship_display_name(relationship_type)
            options = [
                discord.SelectOption(
                    label=f"I am {forward_display}",
                    value="requester_is_subject",
                    description=f"{self.target_user.display_name} will see themselves as {reverse_display}."[:100],
                ),
                discord.SelectOption(
                    label=f"I am {reverse_display}",
                    value="requester_is_object",
                    description=f"{self.target_user.display_name} will see themselves as {forward_display}."[:100],
                ),
            ]

        super().__init__(
            placeholder="Select your role in this relationship...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        requester_is_subject = self.values[0] == "requester_is_subject"
        await self.cog._create_relationship_request(
            interaction=interaction,
            user=self.target_user,
            relationship_type=self.relationship_type,
            requester_is_subject=requester_is_subject,
        )


class RelationshipCreateRoleSelectView(discord.ui.View):
    def __init__(
        self,
        *,
        cog: "RelationshipCog",
        target_user: discord.User | discord.Member,
        relationship_type: str,
    ) -> None:
        super().__init__(timeout=120)
        self.add_item(
            RelationshipCreateRoleSelect(
                cog=cog,
                target_user=target_user,
                relationship_type=relationship_type,
            )
        )


class AdminRelationshipGuidedFlowView(discord.ui.View):
    def __init__(self, *, cog: "RelationshipCog") -> None:
        super().__init__(timeout=240)
        self.add_item(AdminRelationshipActionSelect(cog=cog))


class AdminRelationshipActionSelect(discord.ui.Select):
    def __init__(self, *, cog: "RelationshipCog") -> None:
        self.cog = cog
        options = [
            discord.SelectOption(label=label, value=value, description=description[:100])
            for value, label, description in ADMIN_ACTION_CHOICES
        ]
        super().__init__(
            placeholder="Pick an admin workflow...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        selected = self.values[0]
        quick_view = self.cog._build_admin_quick_action_view(selected)
        await interaction.response.edit_message(
            content=self.cog._build_admin_action_guidance_text(selected),
            view=quick_view,
        )


class AdminQuickUserSelect(discord.ui.UserSelect):
    def __init__(self, *, cog: "RelationshipCog", action: str) -> None:
        self.cog = cog
        self.action = action
        placeholder = "Select user to inspect..." if action == "debug" else "Select user to reset..."
        super().__init__(placeholder=placeholder, min_values=1, max_values=1)

    async def callback(self, interaction: discord.Interaction) -> None:
        selected_user = self.values[0]
        self.cog.relationship_service.update_user_display_name(
            user_id=selected_user.id,
            display_name=selected_user.display_name,
        )
        if self.action == "debug":
            await self.cog._admin_debug_relationship(interaction, user=selected_user, request_id=None)
            return
        await self.cog._admin_relationship_reset_user(interaction, user=selected_user)


class AdminQuickTypeSelect(discord.ui.Select):
    def __init__(self, *, cog: "RelationshipCog") -> None:
        self.cog = cog
        options = [
            discord.SelectOption(
                label=(definition.display_name or relationship_type)[:100],
                value=relationship_type,
                description=f"Key: {relationship_type}"[:100],
            )
            for relationship_type, definition in cog.relationship_service.list_relationship_types()[:25]
        ]
        super().__init__(
            placeholder="Select relationship type to remove...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.cog._admin_relationship_type_remove(interaction, relationship_type=self.values[0])


class AdminQuickChannelSelect(discord.ui.ChannelSelect):
    def __init__(self, *, cog: "RelationshipCog", action: str) -> None:
        self.cog = cog
        self.action = action
        placeholder = "Select updates channel..." if action == "set_updates_channel" else "Select dashboard channel..."
        super().__init__(
            placeholder=placeholder,
            channel_types=[discord.ChannelType.text],
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        channel = self.values[0]
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message("Please select a text channel.", ephemeral=True)
            return
        if self.action == "set_updates_channel":
            await self.cog._admin_updates_channel_set(interaction, announcement_channel=channel)
            return
        await self.cog._admin_dashboard_channel_set(interaction, announcement_channel=channel)


class AdminQuickActionView(discord.ui.View):
    def __init__(self, *, cog: "RelationshipCog", action: str) -> None:
        super().__init__(timeout=240)
        self.relationship_type: str | None = None
        self.type_preset: str = "directional_default"
        self.creatable: bool = True
        self.exclusive: bool = False
        self.allow_self: bool = False
        self.temporary: bool = False
        self.active: bool = True
        self.selected_user: discord.User | discord.Member | None = None
        self.attribute: str | None = None
        self.attribute_value: str | None = None
        if action in {"debug", "reset_user"}:
            self.add_item(AdminQuickUserSelect(cog=cog, action=action))
        elif action == "update_request":
            self.add_item(AdminQuickUpdateUserSelect(cog=cog))
            self.add_item(AdminQuickUpdateAttributeSelect(cog=cog))
            self.add_item(AdminQuickUpdateValueSelect(cog=cog))
            self.add_item(AdminQuickUpdateSubmitButton(cog=cog))
        elif action == "remove_type":
            self.add_item(AdminQuickTypeSelect(cog=cog))
        elif action in {"set_updates_channel", "set_dashboard_channel"}:
            self.add_item(AdminQuickChannelSelect(cog=cog, action=action))
        elif action == "add_type":
            self.add_item(AdminQuickAddTypeTypeSelect(cog=cog))
            self.add_item(AdminQuickAddTypePresetSelect(cog=cog))
            self.add_item(AdminQuickAddTypeAttributesSelect(cog=cog))
            self.add_item(AdminQuickAddTypeSubmitButton(cog=cog))


class AdminQuickUpdateUserSelect(discord.ui.UserSelect):
    def __init__(self, *, cog: "RelationshipCog") -> None:
        self.cog = cog
        super().__init__(placeholder="Step 1: choose user...", min_values=1, max_values=1)

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if isinstance(view, AdminQuickActionView):
            selected_user = self.values[0]
            view.selected_user = selected_user
            self.cog.relationship_service.update_user_display_name(
                user_id=selected_user.id,
                display_name=selected_user.display_name,
            )
        await interaction.response.defer()


class AdminQuickUpdateAttributeSelect(discord.ui.Select):
    def __init__(self, *, cog: "RelationshipCog") -> None:
        self.cog = cog
        options = [
            discord.SelectOption(label="Status", value="status"),
            discord.SelectOption(label="Confirmation Time", value="confirmed_at"),
        ]
        super().__init__(
            placeholder="Step 2: choose attribute...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if isinstance(view, AdminQuickActionView):
            view.attribute = self.values[0]
        await interaction.response.defer()


class AdminQuickUpdateValueSelect(discord.ui.Select):
    def __init__(self, *, cog: "RelationshipCog") -> None:
        self.cog = cog
        options = [
            discord.SelectOption(label="Pending", value="pending"),
            discord.SelectOption(label="Accepted", value="accepted"),
            discord.SelectOption(label="Rejected", value="rejected"),
            discord.SelectOption(label="Keep Current", value="keep"),
            discord.SelectOption(label="Set to Now", value="set_now"),
            discord.SelectOption(label="Clear Value", value="clear"),
        ]
        super().__init__(
            placeholder="Step 3: choose value...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if isinstance(view, AdminQuickActionView):
            view.attribute_value = self.values[0]
        await interaction.response.defer()


class AdminQuickUpdateSubmitButton(discord.ui.Button):
    def __init__(self, *, cog: "RelationshipCog") -> None:
        self.cog = cog
        super().__init__(label="Apply Update", style=discord.ButtonStyle.primary)

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not isinstance(view, AdminQuickActionView):
            await interaction.response.send_message("Update workflow is unavailable.", ephemeral=True)
            return
        selected_user = getattr(view, "selected_user", None)
        attribute = getattr(view, "attribute", None)
        attribute_value = getattr(view, "attribute_value", None)
        if selected_user is None:
            await interaction.response.send_message("Please select a user first.", ephemeral=True)
            return
        request_id = self.cog._latest_request_id_for_user(selected_user.id)
        if request_id is None:
            await interaction.response.send_message("No request found for that user.", ephemeral=True)
            return
        await self.cog._admin_relationship_update_attribute(
            interaction=interaction,
            request_id=request_id,
            user=selected_user,
            attribute=attribute,
            attribute_value=attribute_value,
        )


class AdminQuickAddTypeTypeSelect(discord.ui.Select):
    COMMON_TYPE_CHOICES: tuple[tuple[str, str], ...] = (
        ("owner", "Owner"),
        ("pet", "Pet"),
        ("handler", "Handler"),
        ("trainer", "Trainer"),
        ("alpha", "Alpha"),
        ("beta", "Beta"),
        ("packmate", "Packmate"),
        ("mate", "Mate"),
    )

    def __init__(self, *, cog: "RelationshipCog") -> None:
        self.cog = cog
        existing = [relationship_type for relationship_type, _definition in cog.relationship_service.list_relationship_types()]
        options: list[discord.SelectOption] = []
        for key, label in self.COMMON_TYPE_CHOICES:
            options.append(discord.SelectOption(label=label, value=key, description=f"Type key: {key}"[:100]))
        for relationship_type in existing:
            if relationship_type not in {value for value, _ in self.COMMON_TYPE_CHOICES}:
                options.append(
                    discord.SelectOption(
                        label=relationship_type[:100],
                        value=relationship_type,
                        description="Existing type key",
                    )
                )
            if len(options) >= 25:
                break

        super().__init__(
            placeholder="Step 1: choose relationship type...",
            min_values=1,
            max_values=1,
            options=options[:25],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if isinstance(view, AdminQuickActionView):
            view.relationship_type = self.values[0]
        await interaction.response.defer()


class AdminQuickAddTypePresetSelect(discord.ui.Select):
    def __init__(self, *, cog: "RelationshipCog") -> None:
        self.cog = cog
        options = [
            discord.SelectOption(label=label, value=value)
            for value, label in (
                ("directional_default", "Directional Default"),
                ("reciprocal_shared", "Reciprocal Shared"),
                ("exclusive_pair", "Exclusive Pair"),
                ("temporary_directional", "Temporary Directional"),
            )
        ]
        super().__init__(
            placeholder="Step 2: choose add-type preset...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if isinstance(view, AdminQuickActionView):
            selected_preset = self.values[0]
            view.type_preset = selected_preset
            preset_values = TYPE_UPSERT_PRESETS.get(selected_preset, {})
            view.creatable = bool(preset_values.get("creatable", True))
            view.exclusive = bool(preset_values.get("exclusive", False))
            view.allow_self = bool(preset_values.get("allow_self", False))
            view.temporary = bool(preset_values.get("temporary", False))
            view.active = bool(preset_values.get("active", True))
        await interaction.response.defer()


class AdminQuickAddTypeAttributesSelect(discord.ui.Select):
    def __init__(self, *, cog: "RelationshipCog") -> None:
        self.cog = cog
        options = [
            discord.SelectOption(label="Creatable", value="creatable", default=True),
            discord.SelectOption(label="Exclusive", value="exclusive", default=False),
            discord.SelectOption(label="Allow Self", value="allow_self", default=False),
            discord.SelectOption(label="Temporary", value="temporary", default=False),
            discord.SelectOption(label="Active", value="active", default=True),
        ]
        super().__init__(
            placeholder="Step 3: choose relationship attributes...",
            min_values=0,
            max_values=len(options),
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if isinstance(view, AdminQuickActionView):
            chosen = set(self.values)
            view.creatable = "creatable" in chosen
            view.exclusive = "exclusive" in chosen
            view.allow_self = "allow_self" in chosen
            view.temporary = "temporary" in chosen
            view.active = "active" in chosen
        await interaction.response.defer()


class AdminQuickAddTypeSubmitButton(discord.ui.Button):
    def __init__(self, *, cog: "RelationshipCog") -> None:
        self.cog = cog
        super().__init__(label="Create / Update Type", style=discord.ButtonStyle.success)

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not isinstance(view, AdminQuickActionView):
            await interaction.response.send_message("Add type workflow is unavailable.", ephemeral=True)
            return
        relationship_type = getattr(view, "relationship_type", None)
        type_preset = getattr(view, "type_preset", "directional_default")
        if not relationship_type:
            await interaction.response.send_message(
                "Please select a relationship type first.",
                ephemeral=True,
            )
            return
        await self.cog._admin_relationship_type_upsert(
            interaction,
            relationship_type=relationship_type,
            reverse_type=None,
            type_preset=type_preset,
            creatable=getattr(view, "creatable", True),
            exclusive=getattr(view, "exclusive", False),
            allow_self=getattr(view, "allow_self", False),
            temporary=getattr(view, "temporary", False),
            active=getattr(view, "active", True),
        )


class AdminConfirmResetUserView(discord.ui.View):
    def __init__(self, *, cog: "RelationshipCog", user: discord.User) -> None:
        super().__init__(timeout=120)
        self.cog = cog
        self.user = user

    @discord.ui.button(label="Confirm Reset", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await self.cog._admin_relationship_reset_user(interaction, self.user, confirmed=True)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.send_message("Reset cancelled.", ephemeral=True)


class AdminConfirmRemoveTypeView(discord.ui.View):
    def __init__(self, *, cog: "RelationshipCog", relationship_type: str) -> None:
        super().__init__(timeout=120)
        self.cog = cog
        self.relationship_type = relationship_type

    @discord.ui.button(label="Confirm Remove Type", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await self.cog._admin_relationship_type_remove(interaction, self.relationship_type, confirmed=True)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.send_message("Type removal cancelled.", ephemeral=True)


class RelationshipCog(commands.Cog):
    def __init__(
        self,
        bot: commands.Bot,
        relationship_service: RelationshipService,
        restart_service: RestartService,
    ) -> None:
        self.bot = bot
        self.relationship_service = relationship_service
        self.restart_service = restart_service
        self.relationship_requests_channel_id = getattr(bot, "relationship_requests_channel_id", None)
        self.relationship_updates_channel_id = getattr(bot, "relationship_updates_channel_id", None)
        self.relationship_dashboard_channel_id = getattr(bot, "relationship_dashboard_channel_id", None)
        self.relationship_dashboard_message_id = getattr(bot, "relationship_dashboard_message_id", None)

    def _get_required_roles(self, setting_name: str) -> set[int] | None:
        """Return role-gate configuration for a relationship action.

        Falls back to `None` when bot settings are unavailable so test doubles and
        partial bot instances remain functional.
        """
        settings = getattr(self.bot, "settings", None)
        if settings is None:
            return None
        configured = getattr(settings, setting_name, None)
        if configured is None:
            return None
        return set(configured)

    async def cog_load(self) -> None:
        self.bot.add_view(RelationshipDashboardView())

    @staticmethod
    def _format_timestamp(raw_timestamp: str | None) -> str:
        if raw_timestamp is None:
            return "—"
        try:
            parsed = datetime.fromisoformat(raw_timestamp.replace("Z", "+00:00"))
        except ValueError:
            return raw_timestamp
        return discord.utils.format_dt(parsed, style="f")

    @staticmethod
    def _format_metadata(metadata: dict[str, object]) -> str:
        if not metadata:
            return "none"
        items = ", ".join(f"{key}={value}" for key, value in sorted(metadata.items()))
        return items

    @staticmethod
    def _chunk_message_lines(lines: list[str], *, max_chars: int = 1800) -> list[str]:
        chunks: list[str] = []
        current = ""
        for line in lines:
            candidate = f"{current}\n{line}" if current else line
            if len(candidate) <= max_chars:
                current = candidate
                continue
            if current:
                chunks.append(current)
            if len(line) > max_chars:
                chunks.append(line[: max_chars - 15] + "\n...truncated")
                current = ""
                continue
            current = line
        if current:
            chunks.append(current)
        return chunks

    def _format_relationship_summary_line(self, row: object) -> str:
        metadata = getattr(row, "metadata", {})
        request_id = metadata.get("request_id") if isinstance(metadata, dict) else None
        request_fragment = f" · request_id={request_id}" if request_id else ""
        metadata_fragment = self._format_metadata(metadata) if isinstance(metadata, dict) else "none"
        created_at = self._format_timestamp(getattr(row, "created_at", None))
        return (
            f"• **#{row.id}** `{row.status}` `{row.relationship_type}`\n"
            f"  {row.subject_id} → {row.object_id}{request_fragment}\n"
            f"  created: {created_at} · metadata: {metadata_fragment}"
        )

    def _build_admin_dashboard_embed(self) -> discord.Embed:
        embed = discord.Embed(
            title="🛠️ Admin Relationship Dashboard",
            description=(
                "Use `action` autocomplete to pick a workflow, then only fill parameters that action needs.\n"
                "All replies from this command are private to you (ephemeral)."
            ),
            color=EMBED_COLORS["info"],
        )
        for action_value, action_label, action_description in ADMIN_ACTION_CHOICES:
            guidance = ADMIN_ACTION_GUIDANCE.get(action_value, {})
            required = guidance.get("required") or ["None"]
            optional = guidance.get("optional") or ["None"]
            embed.add_field(
                name=f"{action_label} · `{action_value}`",
                value=(
                    f"{action_description}\n"
                    f"**Required:** {', '.join(required)}\n"
                    f"**Optional:** {', '.join(optional)}"
                )[:1024],
                inline=False,
            )
        embed.set_footer(
            text=(
                "Autocomplete: action/relationship_type/reverse_type. "
                "Use /admin_relationship_type for relationship-type management."
            )
        )
        return embed

    def _build_admin_action_guidance_text(self, action: str) -> str:
        guidance = ADMIN_ACTION_GUIDANCE.get(action)
        if guidance is None:
            return "Unsupported admin action selected."

        lines = [f"### Admin: {action}"]
        required = guidance.get("required") or []
        optional = guidance.get("optional") or []
        examples = guidance.get("examples") or []

        if required:
            lines.append("Required:")
            lines.extend(f"- {item}" for item in required)
        if optional:
            lines.append("\nOptional:")
            lines.extend(f"- {item}" for item in optional)
        if examples:
            lines.append("\nExamples:")
            lines.extend(f"- `{item}`" for item in examples)
        if action in {"add_type", "remove_type", "set_updates_channel", "set_dashboard_channel"}:
            lines.append("\nQuick picker:")
            lines.append("- Use the selector below to run this workflow without filling slash arguments.")
        return "\n".join(lines)

    def _collect_request_ids_for_autocomplete(self, interaction: discord.Interaction) -> list[str]:
        user = getattr(getattr(interaction, "namespace", None), "user", None)
        user_id = getattr(user, "id", None)
        rows = self.relationship_service.debug_relationships(user_id=user_id, request_id=None)
        request_ids: list[str] = []
        for row in reversed(rows):
            metadata = getattr(row, "metadata", {})
            if not isinstance(metadata, dict):
                continue
            request_id = metadata.get("request_id")
            if isinstance(request_id, str) and request_id not in request_ids:
                request_ids.append(request_id)
            if len(request_ids) >= 25:
                break
        return request_ids

    def _latest_request_id_for_user(self, user_id: int) -> str | None:
        rows = self.relationship_service.debug_relationships(user_id=user_id, request_id=None)
        if not rows:
            return None
        rows_by_recent = sorted(rows, key=lambda row: row.created_at, reverse=True)
        for row in rows_by_recent:
            metadata = getattr(row, "metadata", {})
            if isinstance(metadata, dict):
                request_id = metadata.get("request_id")
                if isinstance(request_id, str):
                    return request_id
        return None

    def _build_admin_quick_action_view(self, action: str) -> discord.ui.View | None:
        return None

    def _relationship_display_name(self, relationship_type: str) -> str:
        formatter = getattr(self.relationship_service, "get_relationship_display_name", None)
        if callable(formatter):
            return str(formatter(relationship_type))
        return relationship_type

    def _reverse_relationship_display_name(self, relationship_type: str) -> str:
        relationship_types = getattr(self.relationship_service, "relationship_types", {})
        relation_type = relationship_types.get(relationship_type) if isinstance(relationship_types, dict) else None
        reverse_type = getattr(relation_type, "reverse_type", None)
        if reverse_type is None:
            return relationship_type
        return self._relationship_display_name(reverse_type)

    def _format_relationship_card_line(self, *, row: object, perspective_user_id: int, display_names: dict[int, str]) -> str:
        if row.subject_id == perspective_user_id:
            partner_id = row.object_id
            relationship_label = self._relationship_display_name(str(row.relationship_type))
            direction_emoji = "➡️"
        else:
            partner_id = row.subject_id
            relationship_label = self._reverse_relationship_display_name(str(row.relationship_type))
            direction_emoji = "⬅️"

        created_at = self._format_timestamp(getattr(row, "created_at", None))
        return (
            f"{direction_emoji} {display_names.get(partner_id, f'<@{partner_id}>')} · **{relationship_label}** · "
            f"`{row.status}` · {created_at}"
        )

    @staticmethod
    def _slice_relationship_page(*, rows: list[object], page_index: int, page_size: int) -> list[object]:
        start = page_index * page_size
        end = start + page_size
        return rows[start:end]

    def _build_relationship_table_lines(
        self,
        *,
        rows: list[object],
        perspective_user_id: int,
        start_index: int,
        display_names: dict[int, str],
    ) -> list[str]:
        header = f"{'#':<3} {'Partner':<18} {'Type':<16} {'Since':<10}"
        separator = f"{'-' * 3} {'-' * 18} {'-' * 16} {'-' * 10}"
        lines = [header, separator]

        for index, row in enumerate(rows, start=start_index):
            partner_id = row.object_id if row.subject_id == perspective_user_id else row.subject_id
            relationship_type = (
                self._relationship_display_name(str(row.relationship_type))
                if row.subject_id == perspective_user_id
                else self._reverse_relationship_display_name(str(row.relationship_type))
            )
            created_at = getattr(row, "created_at", None) or ""
            since = str(created_at)[:10]
            partner = display_names.get(partner_id, f"<@{partner_id}>")
            lines.append(f"{index:<3} {partner:<18} {relationship_type[:16]:<16} {since:<10}")

        return lines

    def _build_relationship_view_lines(
        self, *, rows: list[object], perspective_user_id: int, title: str, max_rows: int = 20, display_names: dict[int, str]
    ) -> list[str]:
        preview_rows = rows[:max_rows]
        lines = [f"### {title}", f"Showing {len(preview_rows)} of {len(rows)} relationship records."]
        grouped_rows = {
            "accepted": [row for row in preview_rows if getattr(row, "status", None) == "accepted"],
            "pending": [row for row in preview_rows if getattr(row, "status", None) == "pending"],
            "other": [row for row in preview_rows if getattr(row, "status", None) not in {"accepted", "pending"}],
        }

        if grouped_rows["accepted"]:
            lines.append("\n**Active relationships**")
            lines.extend(
                self._format_relationship_card_line(row=row, perspective_user_id=perspective_user_id, display_names=display_names)
                for row in grouped_rows["accepted"]
            )
        if grouped_rows["pending"]:
            lines.append("\n**Pending relationships**")
            lines.extend(
                self._format_relationship_card_line(row=row, perspective_user_id=perspective_user_id, display_names=display_names)
                for row in grouped_rows["pending"]
            )
        if grouped_rows["other"]:
            lines.append("\n**History**")
            lines.extend(
                self._format_relationship_card_line(row=row, perspective_user_id=perspective_user_id, display_names=display_names)
                for row in grouped_rows["other"]
            )
        return lines

    async def _send_ephemeral_chunked(self, interaction: discord.Interaction, lines: list[str]) -> None:
        chunks = self._chunk_message_lines(lines)
        if not chunks:
            await interaction.response.send_message("No data to display.", ephemeral=True)
            return
        await interaction.response.send_message(chunks[0], ephemeral=True)
        for chunk in chunks[1:]:
            await interaction.followup.send(chunk, ephemeral=True)

    async def _post_relationship_update(
        self,
        *,
        guild: discord.Guild | None,
        title: str,
        description: str,
        color: discord.Color,
    ) -> None:
        if guild is None or self.relationship_updates_channel_id is None:
            return
        channel = guild.get_channel(self.relationship_updates_channel_id)
        if channel is None:
            logger.warning(
                "Relationship updates channel not found. guild_id=%s channel_id=%s",
                guild.id,
                self.relationship_updates_channel_id,
            )
            return
        embed = discord.Embed(title=title, description=description, color=color)
        await channel.send(embed=embed)

    def _generate_relationship_announcement(
        self,
        *,
        action: str,
        user1_id: int,
        user2_id: int,
        relationship_type: str | None = None,
    ) -> tuple[str, str, discord.Color]:
        """Generate celebratory announcement content for relationship events."""
        if action == "created":
            return self._generate_creation_announcement(user1_id, user2_id, relationship_type)
        elif action == "ended":
            return self._generate_ending_announcement(user1_id, user2_id, relationship_type)
        elif action == "member_left":
            return self._generate_member_left_announcement(user1_id, user2_id)
        else:
            # Fallback for unknown actions
            return (
                f"{EMOJIS['heart']} Relationship Update",
                f"<@{user1_id}> and <@{user2_id}> had a relationship change.",
                EMBED_COLORS["info"],
            )

    def _get_custom_template(self, template_key: str) -> str | None:
        """Get custom announcement template from runtime overrides."""
        overrides = load_runtime_overrides()
        return overrides.get(template_key)

    def _format_template(self, template: str, user1_id: int, user2_id: int, relationship_type: str | None = None) -> str:
        """Format a template string with user mentions and relationship info."""
        display_name = self.relationship_service.get_relationship_display_name(relationship_type or "unknown")
        initiator_mention = f"<@{user1_id}>"
        target_mention = f"<@{user2_id}>"
        templ = (
            template.replace("[[initiator]]", initiator_mention)
            .replace("[[target]]", target_mention)
        )
        rendered = templ.format_map(_SafeTemplateValues(
            user1=f"<@{user1_id}>",
            user2=f"<@{user2_id}>",
            relationship=display_name,
            heart=EMOJIS['heart'],
            sparkles=EMOJIS['sparkles'],
            family=EMOJIS['family'],
            checkmark=EMOJIS['checkmark'],
            broken_heart=EMOJIS['broken_heart'],
            info=EMOJIS['info'],
            paw=EMOJIS['paw'],
            crown=EMOJIS['crown'],
        ))
        if initiator_mention not in rendered or target_mention not in rendered:
            rendered = f"{rendered}\n{EMOJIS['info']} Tags: {initiator_mention} {target_mention}"
        return rendered

    def _generate_creation_announcement(
        self, user1_id: int, user2_id: int, relationship_type: str | None
    ) -> tuple[str, str, discord.Color]:
        """Generate celebratory announcement for new relationships."""
        display_name = self.relationship_service.get_relationship_display_name(relationship_type or "unknown")

        # Check for custom templates first
        if relationship_type == "owns_pet":
            custom_template = self._get_custom_template("RELATIONSHIP_ANNOUNCEMENT_TEMPLATE_PET")
            if custom_template:
                title = f"{EMOJIS['heart']} {EMOJIS['paw']} New Pet Adoption! {EMOJIS['sparkles']}"
                description = self._format_template(custom_template, user1_id, user2_id, relationship_type)
                return title, description, EMBED_COLORS["success"]
        elif relationship_type == "significant_other":
            custom_template = self._get_custom_template("RELATIONSHIP_ANNOUNCEMENT_TEMPLATE_PARTNER")
            if custom_template:
                title = f"{EMOJIS['heart']} {EMOJIS['sparkles']} New Partnership! {EMOJIS['heart']}"
                description = self._format_template(custom_template, user1_id, user2_id, relationship_type)
                return title, description, EMBED_COLORS["success"]
        else:
            custom_template = self._get_custom_template("RELATIONSHIP_ANNOUNCEMENT_TEMPLATE_GENERIC")
            if custom_template:
                title = f"{EMOJIS['heart']} {EMOJIS['sparkles']} New Relationship! {EMOJIS['heart']}"
                description = self._format_template(custom_template, user1_id, user2_id, relationship_type)
                return title, description, EMBED_COLORS["success"]

        # Fall back to default celebratory messages
        if relationship_type == "owns_pet":
            title = f"{EMOJIS['heart']} {EMOJIS['paw']} New Pet Adoption! {EMOJIS['sparkles']}"
            description = (
                f"{EMOJIS['family']} Congratulations! <@{user1_id}> has adopted <@{user2_id}> as their pet!\n"
                f"{EMOJIS['crown']} Welcome to the family, little one! {EMOJIS['sparkles']}\n"
                f"{EMOJIS['info']} Relationship: **{display_name}**"
            )
        elif relationship_type == "significant_other":
            title = f"{EMOJIS['heart']} {EMOJIS['sparkles']} New Partnership! {EMOJIS['heart']}"
            description = (
                f"{EMOJIS['family']} 🎊 What wonderful news! <@{user1_id}> and <@{user2_id}> are now partners!\n"
                f"{EMOJIS['checkmark']} Wishing you both a lifetime of happiness together! {EMOJIS['sparkles']}\n"
                f"{EMOJIS['info']} Relationship: **{display_name}**"
            )
        else:
            # Generic celebratory message for other relationship types
            title = f"{EMOJIS['heart']} {EMOJIS['sparkles']} New Relationship! {EMOJIS['heart']}"
            description = (
                f"{EMOJIS['family']} 🎉 Fantastic news! <@{user1_id}> and <@{user2_id}> are now connected!\n"
                f"{EMOJIS['checkmark']} Here's to new beginnings and wonderful adventures together! {EMOJIS['sparkles']}\n"
                f"{EMOJIS['info']} Relationship: **{display_name}**"
            )

        return title, description, EMBED_COLORS["success"]

    def _generate_ending_announcement(
        self, user1_id: int, user2_id: int, relationship_type: str | None
    ) -> tuple[str, str, discord.Color]:
        """Generate respectful announcement for ended relationships."""
        display_name = self.relationship_service.get_relationship_display_name(relationship_type or "unknown")

        # Check for custom template
        custom_template = self._get_custom_template("RELATIONSHIP_ANNOUNCEMENT_TEMPLATE_ENDED")
        if custom_template:
            title = f"{EMOJIS['broken_heart']} Relationship Update"
            description = self._format_template(custom_template, user1_id, user2_id, relationship_type)
            return title, description, EMBED_COLORS["warning"]

        # Default message
        title = f"{EMOJIS['broken_heart']} Relationship Update"
        description = (
            f"{EMOJIS['info']} <@{user1_id}> and <@{user2_id}> have ended their relationship.\n"
            f"{EMOJIS['heart']} We wish both parties well in their future endeavors.\n"
            f"{EMOJIS['clock']} Former relationship: **{display_name}**"
        )

        return title, description, EMBED_COLORS["warning"]

    def _generate_member_left_announcement(
        self, member_id: int, ended_count: int
    ) -> tuple[str, str, discord.Color]:
        """Generate announcement for when a member leaves and relationships are ended."""
        # Check for custom template
        custom_template = self._get_custom_template("RELATIONSHIP_ANNOUNCEMENT_TEMPLATE_MEMBER_LEFT")
        if custom_template:
            title = f"{EMOJIS['warning']} Server Departure Notice"
            mention = f"<@{member_id}>"
            templ = custom_template.replace("[[member]]", mention).replace("[[count]]", str(ended_count))
            description = templ.format_map(_SafeTemplateValues(
                user=f"<@{member_id}>",
                count=ended_count,
                heart=EMOJIS['heart'],
                sparkles=EMOJIS['sparkles'],
                family=EMOJIS['family'],
                checkmark=EMOJIS['checkmark'],
                broken_heart=EMOJIS['broken_heart'],
                info=EMOJIS['info'],
                paw=EMOJIS['paw'],
                crown=EMOJIS['crown'],
                warning=EMOJIS['warning'],
            ))
            if mention not in description:
                description = f"{description}\n{EMOJIS['info']} Tags: {mention}"
            return title, description, EMBED_COLORS["warning"]

        # Default message
        title = f"{EMOJIS['warning']} Server Departure Notice"
        description = (
            f"{EMOJIS['info']} <@{member_id}> has left the server.\n"
            f"{EMOJIS['broken_heart']} {ended_count} active relationship(s) have been automatically ended.\n"
            f"{EMOJIS['heart']} We wish them well wherever they go next."
        )

        return title, description, EMBED_COLORS["warning"]

    def _build_dashboard_embed(self) -> discord.Embed:
        embed = discord.Embed(
            title=f"{EMOJIS['heart']} Relationship Dashboard",
            description=(
                f"{EMOJIS['sparkles']} Use the buttons below for quick relationship actions.\n"
                f"{EMOJIS['info']} The dashboard message is public, but every button reply is private (ephemeral)."
            ),
            color=EMBED_COLORS["primary"],
        )
        embed.set_footer(text=DASHBOARD_MARKER_TEXT)
        return embed

    def _persist_dashboard_message_id(self, message_id: int) -> None:
        overrides = load_runtime_overrides()
        overrides["RELATIONSHIP_DASHBOARD_MESSAGE_ID"] = str(message_id)
        save_runtime_overrides(overrides)
        self.relationship_dashboard_message_id = message_id
        setattr(self.bot, "relationship_dashboard_message_id", message_id)

    def _default_creatable_relationship_type(self) -> str:
        for relationship_type, _rel in self.relationship_service.list_relationship_types(creatable_only=True):
            return relationship_type
        return "owns_pet"

    def _format_user_prompt_lines(self, *, title: str, rows: list[object], partner_attr: str) -> list[str]:
        lines = [title]
        if not rows:
            lines.append("No matching relationships found.")
            return lines
        for row in rows[:20]:
            partner_id = getattr(row, partner_attr, None)
            relationship_type = getattr(row, "relationship_type", "unknown")
            display_name = self.relationship_service.get_relationship_display_name(relationship_type)
            lines.append(
                f"- <@{partner_id}> · `{getattr(row, 'status', 'unknown')}` · `{display_name}` "
                f"(request_id={getattr(row, 'metadata', {}).get('request_id', 'n/a')})"
            )
        return lines

    @app_commands.command(name="relationship", description="Relationship hub with quick actions.")
    @app_commands.describe(
        action="Choose what you want to do",
    )
    @app_commands.choices(
        action=[
            app_commands.Choice(name="create", value="create"),
            app_commands.Choice(name="end", value="end"),
            app_commands.Choice(name="view", value="view"),
            app_commands.Choice(name="accept", value="accept"),
            app_commands.Choice(name="deny", value="deny"),
        ]
    )
    async def relationship(
        self,
        interaction: discord.Interaction,
        action: str | None = None,
    ) -> None:
        if interaction.guild is None:
            embed = discord.Embed(
                title="❌ Access Denied",
                description="This command is only available in servers.",
                color=EMBED_COLORS["error"],
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        # Update display name cache
        self.relationship_service.update_user_display_name(
            user_id=interaction.user.id,
            display_name=interaction.user.display_name,
        )

        if action is None:
            await interaction.response.send_message(
                "### Relationship actions\nChoose an action with `/relationship`.\n"
                "- `create`: start a new relationship request\n"
                "- `end`: end an active relationship\n"
                "- `view`: view active relationships\n"
                "- `accept`: accept a pending request\n"
                "- `deny`: deny a pending request",
                ephemeral=True,
            )
            return

        normalized_action = "reject" if action == "deny" else action
        await self._run_relationship_action(
            interaction,
            action=normalized_action,
        )

    @app_commands.command(
        name="relationship_dashboard",
        description="Post the relationship dashboard buttons in this channel or the configured dashboard channel.",
    )
    async def relationship_dashboard(self, interaction: discord.Interaction) -> None:
        embed = self._build_dashboard_embed()
        view = RelationshipDashboardView()

        if interaction.guild is None:
            await interaction.response.send_message(
                "This command is only available in servers.",
                ephemeral=True,
            )
            return

        if self.relationship_dashboard_channel_id is None:
            await interaction.response.send_message(embed=embed, view=view)
            return

        channel = interaction.guild.get_channel(self.relationship_dashboard_channel_id)
        if channel is None or not hasattr(channel, "send"):
            await interaction.response.send_message(
                "Configured relationship dashboard channel was not found. "
                "Posting the dashboard here instead.",
                embed=embed,
                view=view,
                ephemeral=True,
            )
            return

        await channel.send(embed=embed, view=view)
        await interaction.response.send_message(
            f"Relationship dashboard posted in {getattr(channel, 'mention', '#unknown-channel')}.",
            ephemeral=True,
        )

    async def _handle_relationship_create_with_type(
        self,
        interaction: discord.Interaction,
        user: discord.User | discord.Member,
        relationship_type: str,
    ) -> None:
        # Validate relationship type
        creatable_types = dict(self.relationship_service.list_relationship_types(creatable_only=True))
        if relationship_type not in creatable_types:
            embed = discord.Embed(
                title="❌ Invalid Relationship Type",
                description=f"'{relationship_type}' is not a valid relationship type.",
                color=EMBED_COLORS["error"],
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        await self._create_relationship_request(
            interaction=interaction,
            user=user,
            relationship_type=relationship_type,
        )

    async def _run_relationship_action(
        self,
        interaction: discord.Interaction,
        *,
        action: str,
        user: discord.User | discord.Member | None = None,
        relationship_type: str | None = None,
    ) -> None:
        if action == "create":
            # Check role-based permission
            member_role_ids = set(role.id for role in interaction.user.roles) if isinstance(interaction.user, discord.Member) else set()
            if not check_relationship_create_permission(
                role_ids=member_role_ids,
                required_roles=self._get_required_roles("relationship_required_roles_create"),
            ):
                await interaction.response.send_message(
                    "You don't have permission to create relationship requests. Contact a server administrator.",
                    ephemeral=True,
                )
                return

            if user is None:
                await interaction.response.send_message(
                    "Choose who you want to start this relationship with:",
                    ephemeral=True,
                    view=RelationshipActionUserSelectView(cog=self, action="create"),
                )
                return

            # If relationship_type is provided via modal, use it directly
            if relationship_type:
                await self._handle_relationship_create_with_type(interaction, user, relationship_type)
                return

            creatable_types = list(self.relationship_service.list_relationship_types(creatable_only=True))
            if not creatable_types:
                await interaction.response.send_message(
                    "No relationship types are currently available for member requests.",
                    ephemeral=True,
                )
                return
            await interaction.response.send_message(
                f"Choose the relationship type for <@{user.id}>:",
                ephemeral=True,
                view=RelationshipCreateTypeSelectView(
                    cog=self,
                    target_user=user,
                    creatable_types=creatable_types,
                ),
            )
            return

        if action == "accept":
            # Check role-based permission
            member_role_ids = set(role.id for role in interaction.user.roles) if isinstance(interaction.user, discord.Member) else set()
            if not check_relationship_accept_permission(
                role_ids=member_role_ids,
                required_roles=self._get_required_roles("relationship_required_roles_accept"),
            ):
                await interaction.response.send_message(
                    "You don't have permission to accept relationship requests. Contact a server administrator.",
                    ephemeral=True,
                )
                return

            if user is None:
                rows = self.relationship_service.list_relationships(
                    user_id=interaction.user.id,
                    status="pending",
                    relationship_type=None,
                    direction="incoming",
                )
                await self._send_ephemeral_chunked(
                    interaction,
                    self._format_user_prompt_lines(
                        title="### Pending requests you can accept\nUse the Accept button and choose a member.",
                        rows=rows,
                        partner_attr="subject_id",
                    ),
                )
                return
            decision = self.relationship_service.accept_request_for_users(
                initiator_id=user.id,
                target_id=interaction.user.id,
            )
            await interaction.response.send_message(f"{decision.reason} (code: {decision.reason_code})", ephemeral=True)
            if bool(getattr(decision, "allowed", False)):
                # Get relationship details for announcement
                rows = self.relationship_service.list_relationships(
                    user_id=interaction.user.id,
                    status="accepted",
                    relationship_type=None,
                    direction="all",
                )
                # Find the newly accepted relationship
                relationship_type = None
                for row in rows:
                    if (getattr(row, "subject_id", None) == user.id and getattr(row, "object_id", None) == interaction.user.id) or \
                       (getattr(row, "subject_id", None) == interaction.user.id and getattr(row, "object_id", None) == user.id):
                        relationship_type = getattr(row, "relationship_type", None)
                        break

                title, description, color = self._generate_relationship_announcement(
                    action="created",
                    user1_id=user.id,
                    user2_id=interaction.user.id,
                    relationship_type=relationship_type,
                )
                await self._post_relationship_update(
                    guild=interaction.guild,
                    title=title,
                    description=description,
                    color=color,
                )
            return

        if action == "reject":
            if user is None:
                rows = self.relationship_service.list_relationships(
                    user_id=interaction.user.id,
                    status="pending",
                    relationship_type=None,
                    direction="incoming",
                )
                await self._send_ephemeral_chunked(
                    interaction,
                    self._format_user_prompt_lines(
                        title="### Pending requests you can reject\nUse the Reject button and choose a member.",
                        rows=rows,
                        partner_attr="subject_id",
                    ),
                )
                return
            decision = self.relationship_service.reject_request_for_users(
                initiator_id=user.id,
                target_id=interaction.user.id,
            )
            await interaction.response.send_message(f"{decision.reason} (code: {decision.reason_code})", ephemeral=True)
            return

        if action == "cancel_request":
            if user is None:
                rows = self.relationship_service.list_relationships(
                    user_id=interaction.user.id,
                    status="pending",
                    relationship_type=None,
                    direction="outgoing",
                )
                await self._send_ephemeral_chunked(
                    interaction,
                    self._format_user_prompt_lines(
                        title="### Outgoing requests you can cancel\nUse the Cancel button and choose a member.",
                        rows=rows,
                        partner_attr="object_id",
                    ),
                )
                return
            decision = self.relationship_service.cancel_request_for_users(
                initiator_id=interaction.user.id,
                target_id=user.id,
            )
            await interaction.response.send_message(f"{decision.reason} (code: {decision.reason_code})", ephemeral=True)
            return

        if action == "end":
            # Check role-based permission
            member_role_ids = set(role.id for role in interaction.user.roles) if isinstance(interaction.user, discord.Member) else set()
            if not check_relationship_end_permission(
                role_ids=member_role_ids,
                required_roles=self._get_required_roles("relationship_required_roles_end"),
            ):
                await interaction.response.send_message(
                    "You don't have permission to end relationships. Contact a server administrator.",
                    ephemeral=True,
                )
                return

            if user is None:
                rows = self.relationship_service.list_relationships(
                    user_id=interaction.user.id,
                    status="accepted",
                    relationship_type=None,
                    direction="outgoing",
                )
                await self._send_ephemeral_chunked(
                    interaction,
                    self._format_user_prompt_lines(
                        title="### Active relationships you can end\nUse the End button and choose a member.",
                        rows=rows,
                        partner_attr="object_id",
                    ),
                )
                return
            decision = self.relationship_service.end_relationship_for_users(
                user_id=interaction.user.id,
                partner_id=user.id,
                relationship_type=None,
            )
            await interaction.response.send_message(f"{decision.reason} (code: {decision.reason_code})", ephemeral=True)
            if bool(getattr(decision, "allowed", False)):
                title, description, color = self._generate_relationship_announcement(
                    action="ended",
                    user1_id=interaction.user.id,
                    user2_id=user.id,
                    relationship_type=None,  # Could be enhanced to get the actual type
                )
                await self._post_relationship_update(
                    guild=interaction.guild,
                    title=title,
                    description=description,
                    color=color,
                )
            return

        if action == "view":
            target_user = user or interaction.user
            target_id = target_user.id
            rows = self.relationship_service.list_relationships(
                user_id=target_id,
                status=None,
                relationship_type=None,
                direction="all",
            )
            if not rows:
                await interaction.response.send_message("No relationships found for that filter.", ephemeral=True)
                return

            all_active_rows = [row for row in rows if getattr(row, "status", None) == "accepted"]
            title = (
                f"{target_user.display_name}'s relationships"
                if hasattr(target_user, "display_name")
                else f"Relationship view for <@{target_id}>"
            )
            if not all_active_rows:
                await interaction.response.send_message(
                    f"### {title}\nNo active relationships found right now.",
                    ephemeral=True,
                )
                return

            pagination_view = RelationshipViewPagination(
                cog=self,
                viewer_id=interaction.user.id,
                rows=all_active_rows,
                perspective_user_id=target_id,
                title=f"{title} · Active relationships",
            )
            await interaction.response.send_message(
                embed=pagination_view.build_embed_for_page(),
                view=pagination_view,
                ephemeral=True,
            )
            return

        await interaction.response.send_message("Unsupported action selected.", ephemeral=True)

    async def _create_relationship_request(
        self,
        *,
        interaction: discord.Interaction,
        user: discord.User | discord.Member,
        relationship_type: str,
        requester_is_subject: bool = True,
    ) -> None:
        relationship_types = getattr(self.relationship_service, "relationship_types", None)
        rel_def = relationship_types.get(relationship_type) if relationship_types is not None else None
        if rel_def is None:
            for type_name, type_def in self.relationship_service.list_relationship_types():
                if type_name == relationship_type:
                    rel_def = type_def
                    break
        if rel_def is None:
            await interaction.response.send_message(
                "Unknown relationship type. Please try again.",
                ephemeral=True,
            )
            return

        request_relationship_type = relationship_type if requester_is_subject else rel_def.reverse_type
        decision = self.relationship_service.create_request(
            subject_id=interaction.user.id,
            relationship_type=request_relationship_type,
            object_id=user.id,
            metadata={
                "guild_id": getattr(interaction.guild, "id", None),
                "channel_id": getattr(interaction.channel, "id", None),
            },
            allow_reverse_request=not requester_is_subject,
        )
        if decision.allowed and decision.request_id and self.relationship_requests_channel_id is not None:
            await self._post_relationship_request_message(
                interaction=interaction,
                target=user,
                relationship_type=request_relationship_type,
                request_id=decision.request_id,
            )

        await interaction.response.send_message(
            f"{decision.reason} (code: {decision.reason_code}, relationship_id: {decision.request_id})",
            ephemeral=True,
        )

    async def _post_relationship_request_message(
        self,
        *,
        interaction: discord.Interaction,
        target: discord.User,
        relationship_type: str,
        request_id: str,
    ) -> None:
        channel = interaction.guild.get_channel(self.relationship_requests_channel_id) if interaction.guild else None
        if channel is None:
            logger.warning(
                "Relationship request channel not found. guild_id=%s channel_id=%s request_id=%s",
                getattr(interaction.guild, "id", None),
                self.relationship_requests_channel_id,
                request_id,
            )
            return

        user_facing_relationship_type = self.relationship_service.get_relationship_display_name(relationship_type)
        embed = discord.Embed(
            title="New relationship request",
            description=(
                f"{interaction.user.mention} requested `{user_facing_relationship_type}` with {target.mention}.\n"
                "Use the buttons below to accept, deny, or report this request."
            ),
            color=EMBED_COLORS["primary"],
        )
        embed.add_field(name="Relationship ID", value=request_id, inline=False)

        await channel.send(
            content=f"{target.mention} you have a pending relationship request.",
            embed=embed,
            view=RelationshipRequestActionView(request_id=request_id, target_id=target.id),
        )

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if self.relationship_dashboard_channel_id is None:
            return
        if self.bot.user is None:
            return

        channel = self.bot.get_channel(self.relationship_dashboard_channel_id)
        if not isinstance(channel, discord.TextChannel):
            logger.warning(
                "Relationship dashboard channel not found or unsupported. channel_id=%s",
                self.relationship_dashboard_channel_id,
            )
            return

        dashboard_message: discord.Message | None = None
        if self.relationship_dashboard_message_id is not None:
            try:
                dashboard_message = await channel.fetch_message(self.relationship_dashboard_message_id)
            except discord.NotFound:
                logger.info(
                    "Saved relationship dashboard message not found. channel_id=%s message_id=%s",
                    channel.id,
                    self.relationship_dashboard_message_id,
                )

        if dashboard_message is None:
            async for message in channel.history(limit=50):
                if message.author.id != self.bot.user.id:
                    continue
                if not message.embeds:
                    continue
                footer = message.embeds[0].footer
                if footer and footer.text == DASHBOARD_MARKER_TEXT:
                    dashboard_message = message
                    break

        if dashboard_message is None:
            dashboard_message = await channel.send(embed=self._build_dashboard_embed(), view=RelationshipDashboardView())
            logger.info("Posted relationship dashboard. channel_id=%s message_id=%s", channel.id, dashboard_message.id)
        else:
            await dashboard_message.edit(embed=self._build_dashboard_embed(), view=RelationshipDashboardView())
            logger.info("Updated relationship dashboard. channel_id=%s message_id=%s", channel.id, dashboard_message.id)

        if self.relationship_dashboard_message_id != dashboard_message.id:
            self._persist_dashboard_message_id(dashboard_message.id)

    @commands.Cog.listener()
    async def on_interaction(self, interaction: discord.Interaction) -> None:
        if interaction.type != discord.InteractionType.component or not interaction.data:
            return

        custom_id = str(interaction.data.get("custom_id", ""))

        if custom_id.startswith("relhub:"):
            action = custom_id.split(":", maxsplit=1)[1]
            await self._run_relationship_action(interaction, action=action, user=None)
            return

        parts = custom_id.split(":", maxsplit=3)
        if len(parts) != 4 or parts[0] != "relreq":
            return

        action, request_id, target_id_raw = parts[1], parts[2], parts[3]
        try:
            target_id = int(target_id_raw)
        except ValueError:
            return

        if interaction.user.id != target_id:
            await interaction.response.send_message("Only the target user can use these buttons.", ephemeral=True)
            return

        if action == "accept":
            decision = self.relationship_service.accept_request(request_id=request_id, confirmer_id=interaction.user.id)
            await interaction.response.send_message(f"{decision.reason} (code: {decision.reason_code})", ephemeral=True)
            if decision.allowed and interaction.message is not None:
                await interaction.message.edit(view=None)
                rows = self.relationship_service.debug_relationships(request_id=request_id)
                if rows:
                    row = rows[0]
                    title, description, color = self._generate_relationship_announcement(
                        action="created",
                        user1_id=row.subject_id,
                        user2_id=row.object_id,
                        relationship_type=row.relationship_type,
                    )
                    await self._post_relationship_update(
                        guild=interaction.guild,
                        title=title,
                        description=description,
                        color=color,
                    )
            return

        if action == "reject":
            decision = self.relationship_service.reject_request(request_id=request_id, confirmer_id=interaction.user.id)
            await interaction.response.send_message(f"{decision.reason} (code: {decision.reason_code})", ephemeral=True)
            if decision.allowed and interaction.message is not None:
                await interaction.message.edit(view=None)
            return

        if action == "report":
            await interaction.response.send_message(
                "Thanks. This request has been flagged for moderator review.",
                ephemeral=True,
            )
            return

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        result = self.relationship_service.end_all_relationships_for_user(user_id=member.id)
        if result.ended_pairs <= 0:
            return
        title, description, color = self._generate_member_left_announcement(member.id, result.ended_pairs)
        await self._post_relationship_update(
            guild=member.guild,
            title=title,
            description=description,
            color=color,
        )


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

    async def _send_admin_embed_response(
        self,
        interaction: discord.Interaction,
        *,
        title: str,
        description: str,
        action: str,
        reason_code: str,
        style: str = "info",
        next_step: str | None = None,
        view: discord.ui.View | None = None,
    ) -> None:
        await interaction.response.send_message(
            embed=build_admin_embed(
                title=title,
                description=description,
                style=style,
                action=action,
                reason_code=reason_code,
                audit_id=generate_admin_audit_id(prefix="RELADM"),
                next_step=next_step,
            ),
            ephemeral=True,
            view=view,
        )

    async def _admin_debug_relationship(
        self, interaction: discord.Interaction, user: discord.User | None, request_id: str | None
    ) -> None:
        rows = self.relationship_service.debug_relationships(
            user_id=user.id if user is not None else None,
            request_id=request_id,
        )
        if not rows:
            await self._send_admin_embed_response(
                interaction,
                title="No Relationship Rows",
                description="No relationship rows were found for that query.",
                action="admin.relationship.request-view",
                reason_code="NO_RELATIONSHIP_ROWS",
                style="info",
                next_step="Try a different user or provide a specific request ID.",
            )
            return

        rows_by_recent = sorted(rows, key=lambda row: row.created_at, reverse=True)
        lines = ["### Admin relationship details (most recent first)"]
        for row in rows_by_recent[:12]:
            lines.append(self._format_relationship_summary_line(row))
            lines.append(
                f"  confirmed: {self._format_timestamp(row.confirmed_at)}"
            )

            relation_type = self.relationship_service.relationship_types.get(row.relationship_type)
            type_attributes = relation_type.attributes if relation_type else None
            type_display_name = relation_type.display_name if relation_type else None
            lines.append(
                "  type: "
                f"display={type_display_name or row.relationship_type}, "
                f"reverse={relation_type.reverse_type if relation_type else 'unknown'}, "
                f"attributes={self._format_metadata(type_attributes or {})}"
            )

        if len(rows_by_recent) > 12:
            lines.append(f"\n...and {len(rows_by_recent) - 12} more rows.")
        await self._send_ephemeral_chunked(interaction, lines)

    async def _admin_relationship_edit(
        self,
        interaction: discord.Interaction,
        relationship_id: str | None = None,
        initiator: discord.User | None = None,
        target: discord.User | None = None,
        subject: discord.User | None = None,
        relationship_type: str | None = None,
        object_user: discord.User | None = None,
        status: str | None = None,
        created_at: str | None = None,
        confirmed_at_mode: str = "keep",
        metadata_json: str | None = None,
    ) -> None:
        if not self._is_admin_user(interaction):
            await self._send_admin_embed_response(
                interaction,
                title="Not Authorized",
                description="You are not authorized to use this command.",
                action="admin.relationship.request-update",
                reason_code="NOT_AUTHORIZED",
                style="error",
            )
            return

        resolved_relationship_id = relationship_id
        if resolved_relationship_id is None and initiator is not None and target is not None:
            pair_decision = self.relationship_service.get_pending_request_id_for_users(
                initiator_id=initiator.id,
                target_id=target.id,
            )
            if pair_decision.reason_code == "PENDING_REQUEST_NOT_FOUND":
                await self._send_admin_embed_response(
                    interaction,
                    title="Request Not Found",
                    description="No pending relationship request was found for that initiator/target pair.",
                    action="admin.relationship.request-update",
                    reason_code="PENDING_REQUEST_NOT_FOUND",
                    style="error",
                    next_step="Provide a request ID directly or verify the initiator and target pair.",
                )
                return
            if pair_decision.reason_code == "MULTIPLE_PENDING_REQUESTS":
                await self._send_admin_embed_response(
                    interaction,
                    title="Multiple Requests Found",
                    description=(
                        "Multiple pending relationship requests were found for that initiator/target pair. "
                        "Please provide `relationship_id`."
                    ),
                    action="admin.relationship.request-update",
                    reason_code="MULTIPLE_PENDING_REQUESTS",
                    style="error",
                    next_step="Re-run the command with a specific request ID.",
                )
                return
            if pair_decision.request_id is None:
                await self._send_admin_embed_response(
                    interaction,
                    title="Request Resolution Failed",
                    description="Could not resolve a relationship ID for that initiator/target pair.",
                    action="admin.relationship.request-update",
                    reason_code="REQUEST_ID_RESOLUTION_FAILED",
                    style="error",
                )
                return
            resolved_relationship_id = pair_decision.request_id

        if resolved_relationship_id is None:
            await self._send_admin_embed_response(
                interaction,
                title="Missing Request Selection",
                description="Provide `relationship_id`, or provide both `initiator` and `target` to select by user.",
                action="admin.relationship.request-update",
                reason_code="MISSING_REQUEST_SELECTION",
                style="error",
            )
            return

        metadata: dict[str, object] | None = None
        if metadata_json is not None:
            try:
                parsed = json.loads(metadata_json)
            except json.JSONDecodeError:
                await self._send_admin_embed_response(
                    interaction,
                    title="Invalid Metadata JSON",
                    description="`metadata_json` must be valid JSON.",
                    action="admin.relationship.request-update",
                    reason_code="INVALID_METADATA_JSON",
                    style="error",
                )
                return
            if not isinstance(parsed, dict):
                await self._send_admin_embed_response(
                    interaction,
                    title="Invalid Metadata JSON",
                    description="`metadata_json` must decode to a JSON object.",
                    action="admin.relationship.request-update",
                    reason_code="METADATA_JSON_NOT_OBJECT",
                    style="error",
                )
                return
            metadata = parsed

        confirmed_at: str | None = None
        if confirmed_at_mode == "set_now":
            confirmed_at = discord.utils.utcnow().isoformat()
        elif confirmed_at_mode == "clear":
            confirmed_at = ""

        decision = self.relationship_service.admin_update_request(
            request_id=resolved_relationship_id,
            subject_id=subject.id if subject is not None else None,
            relationship_type=relationship_type,
            object_id=object_user.id if object_user is not None else None,
            status=status if status in {"pending", "accepted", "rejected"} else None,
            created_at=created_at,
            confirmed_at=confirmed_at,
            metadata=metadata,
        )
        await self._send_admin_embed_response(
            interaction,
            title="Relationship Request Updated" if decision.reason_code == "REQUEST_UPDATED" else "Request Update Result",
            description=decision.reason,
            action="admin.relationship.request-update",
            reason_code=decision.reason_code,
            style="success" if getattr(decision, "allowed", True) else "error",
        )

    async def _admin_relationship_update_attribute(
        self,
        interaction: discord.Interaction,
        request_id: str | None,
        user: discord.User | None,
        attribute: str | None,
        attribute_value: str | None,
    ) -> None:
        if request_id is None:
            await self._send_admin_embed_response(
                interaction,
                title="Missing Required Input",
                description="`update_request` requires `request_id`.",
                action="admin.relationship.request-update",
                reason_code="MISSING_REQUEST_ID",
                style="error",
            )
            return
        if user is None:
            await self._send_admin_embed_response(
                interaction,
                title="Missing Required Input",
                description="`update_request` requires `user`.",
                action="admin.relationship.request-update",
                reason_code="MISSING_USER",
                style="error",
            )
            return
        valid_attributes = {value for value, _label in ADMIN_REQUEST_ATTRIBUTE_CHOICES}
        if attribute not in valid_attributes:
            await self._send_admin_embed_response(
                interaction,
                title="Invalid Attribute",
                description="`update_request` requires a valid `attribute`.",
                action="admin.relationship.request-update",
                reason_code="INVALID_ATTRIBUTE",
                style="error",
            )
            return

        if attribute == "status":
            if attribute_value not in {"pending", "accepted", "rejected"}:
                await self._send_admin_embed_response(
                    interaction,
                    title="Invalid Status Value",
                    description="For `status`, choose `pending`, `accepted`, or `rejected`.",
                    action="admin.relationship.request-update",
                    reason_code="INVALID_STATUS_VALUE",
                    style="error",
                )
                return
            await self._admin_relationship_edit(
                interaction=interaction,
                relationship_id=request_id,
                status=attribute_value,
            )
            return

        if attribute == "confirmed_at":
            if attribute_value not in {"keep", "set_now", "clear"}:
                await self._send_admin_embed_response(
                    interaction,
                    title="Invalid Confirmation Value",
                    description="For `confirmed_at`, choose `keep`, `set_now`, or `clear`.",
                    action="admin.relationship.request-update",
                    reason_code="INVALID_CONFIRMED_AT_VALUE",
                    style="error",
                )
                return
            await self._admin_relationship_edit(
                interaction=interaction,
                relationship_id=request_id,
                confirmed_at_mode=attribute_value,
            )
            return

        await self._send_admin_embed_response(
            interaction,
            title="Unsupported Attribute",
            description="Unsupported attribute selected.",
            action="admin.relationship.request-update",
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
                action="admin.relationship.user-clear-history",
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
                action="admin.relationship.user-clear-history",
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
            action="admin.relationship.user-clear-history",
            reason_code=decision.reason_code,
            style="success" if getattr(decision, "allowed", True) else "error",
        )

    async def _admin_relationship_type_upsert(
        self,
        interaction: discord.Interaction,
        relationship_type: str | None,
        reverse_type: str | None,
        display_name: str | None = None,
        type_preset: str = "directional_default",
    ) -> None:
        if not relationship_type:
            await self._send_admin_embed_response(
                interaction,
                title="Missing Required Input",
                description="`type_upsert` requires `relationship_type`.",
                action="admin.relationship-type.add",
                reason_code="MISSING_RELATIONSHIP_TYPE",
                style="error",
            )
            return
        preset = TYPE_UPSERT_PRESETS.get(type_preset)
        if preset is None:
            await self._send_admin_embed_response(
                interaction,
                title="Invalid Type Preset",
                description="`type_upsert` requires a valid `type_preset`.",
                action="admin.relationship-type.add",
                reason_code="INVALID_TYPE_PRESET",
                style="error",
            )
            return

        cleaned_relationship_type = relationship_type.strip()
        resolved_reverse_type = reverse_type.strip() if reverse_type else None
        if not resolved_reverse_type:
            if bool(preset.get("reverse_same_as_forward")):
                resolved_reverse_type = cleaned_relationship_type
            else:
                reverse_suffix = str(preset.get("reverse_suffix", "_reverse"))
                resolved_reverse_type = f"{cleaned_relationship_type}{reverse_suffix}"

        decision = self.relationship_service.admin_upsert_relationship_type(
            relationship_type=cleaned_relationship_type,
            reverse_type=resolved_reverse_type,
            display_name=display_name.strip() if display_name else None,
            creatable=bool(preset.get("creatable", True)),
            exclusive=bool(preset.get("exclusive", False)),
            allow_self=bool(preset.get("allow_self", False)),
            attributes={
                "temporary": bool(preset.get("temporary", False)),
                "active": bool(preset.get("active", True)),
                "type_preset": type_preset,
            },
        )
        await self._send_admin_embed_response(
            interaction,
            title="Relationship Type Saved" if decision.reason_code == "RELATIONSHIP_TYPE_SAVED" else "Relationship Type Result",
            description=decision.reason,
            action="admin.relationship-type.add",
            reason_code=decision.reason_code,
            style="success" if getattr(decision, "allowed", True) else "error",
        )

    async def _admin_relationship_type_remove(
        self,
        interaction: discord.Interaction,
        relationship_type: str | None,
        *,
        confirmed: bool = False,
    ) -> None:
        if not relationship_type:
            await self._send_admin_embed_response(
                interaction,
                title="Missing Required Input",
                description="`remove_type` requires `relationship_type`.",
                action="admin.relationship-type.remove",
                reason_code="MISSING_RELATIONSHIP_TYPE",
                style="error",
            )
            return
        if not confirmed:
            cleaned = relationship_type.strip()
            await self._send_admin_embed_response(
                interaction,
                title="Confirm Relationship Type Removal",
                description=(
                    f"You are about to remove relationship type `{cleaned}`.\n"
                    "Existing data using this type may be impacted."
                ),
                action="admin.relationship-type.remove",
                reason_code="CONFIRMATION_REQUIRED",
                style="warning",
                next_step="Use the confirmation buttons below to continue or cancel.",
                view=AdminConfirmRemoveTypeView(cog=self, relationship_type=cleaned),
            )
            return
        decision = self.relationship_service.admin_remove_relationship_type(
            relationship_type=relationship_type.strip(),
        )
        await self._send_admin_embed_response(
            interaction,
            title="Relationship Type Removed" if decision.reason_code == "RELATIONSHIP_TYPE_REMOVED" else "Relationship Type Result",
            description=decision.reason,
            action="admin.relationship-type.remove",
            reason_code=decision.reason_code,
            style="success" if getattr(decision, "allowed", True) else "error",
        )

    async def _admin_relationship_type_list(self, interaction: discord.Interaction) -> None:
        definitions = self.relationship_service.list_relationship_types()
        if not definitions:
            await self._send_admin_embed_response(
                interaction,
                title="No Relationship Types",
                description="No relationship types are configured.",
                action="admin.relationship-type.list",
                reason_code="NO_RELATIONSHIP_TYPES",
                style="info",
            )
            return

        lines = ["### Relationship types"]
        for relationship_type, rel in definitions:
            lines.append(
                f"• `{relationship_type}` ({rel.display_name or relationship_type})\n"
                f"  reverse: `{rel.reverse_type}` · creatable={rel.creatable} · "
                f"exclusive={rel.exclusive} · allow_self={rel.allow_self}\n"
                f"  attributes: {self._format_metadata(rel.attributes or {})}"
            )
        await self._send_ephemeral_chunked(interaction, lines)

    async def _admin_updates_channel_set(
        self, interaction: discord.Interaction, announcement_channel: discord.TextChannel | None
    ) -> None:
        if announcement_channel is None:
            await interaction.response.send_message("Provide `announcement_channel`.", ephemeral=True)
            return
        overrides = load_runtime_overrides()
        overrides["RELATIONSHIP_UPDATES_CHANNEL_ID"] = str(announcement_channel.id)
        save_runtime_overrides(overrides)
        self.relationship_updates_channel_id = announcement_channel.id
        setattr(self.bot, "relationship_updates_channel_id", announcement_channel.id)
        await interaction.response.send_message(
            f"Relationship updates will now post in {announcement_channel.mention}.",
            ephemeral=True,
        )

    async def _admin_dashboard_channel_set(
        self, interaction: discord.Interaction, announcement_channel: discord.TextChannel | None
    ) -> None:
        if announcement_channel is None:
            await interaction.response.send_message("Provide `announcement_channel`.", ephemeral=True)
            return
        overrides = load_runtime_overrides()
        overrides["RELATIONSHIP_DASHBOARD_CHANNEL_ID"] = str(announcement_channel.id)
        overrides.pop("RELATIONSHIP_DASHBOARD_MESSAGE_ID", None)
        save_runtime_overrides(overrides)
        self.relationship_dashboard_channel_id = announcement_channel.id
        self.relationship_dashboard_message_id = None
        setattr(self.bot, "relationship_dashboard_channel_id", announcement_channel.id)
        setattr(self.bot, "relationship_dashboard_message_id", None)
        await interaction.response.send_message(
            f"Relationship dashboard channel set to {announcement_channel.mention}. "
            "The static dashboard will be posted or updated on next bot start.",
            ephemeral=True,
        )

    async def _admin_announcement_template_set(
        self,
        interaction: discord.Interaction,
        template_scope: str | None,
        template_text: str | None,
    ) -> None:
        if template_scope not in ANNOUNCEMENT_TEMPLATE_KEYS:
            await interaction.response.send_message(
                "Provide `template_scope` as one of: pet, partner, generic, ended, member_left.",
                ephemeral=True,
            )
            return

        key = ANNOUNCEMENT_TEMPLATE_KEYS[template_scope]
        cleaned = (template_text or "").strip()

        if cleaned and template_scope != "member_left":
            if ("[[initiator]]" not in cleaned and "{user1}" not in cleaned) or (
                "[[target]]" not in cleaned and "{user2}" not in cleaned
            ):
                await interaction.response.send_message(
                    "Pair templates must include initiator and target placeholders: "
                    "`[[initiator]]` + `[[target]]` (or legacy `{user1}` + `{user2}`).",
                    ephemeral=True,
                )
                return
        if cleaned and template_scope == "member_left":
            if "[[member]]" not in cleaned and "{user}" not in cleaned:
                await interaction.response.send_message(
                    "Member-left templates must include `[[member]]` (or legacy `{user}`).",
                    ephemeral=True,
                )
                return

        overrides = load_runtime_overrides()
        if cleaned:
            overrides[key] = cleaned
        else:
            overrides.pop(key, None)
        save_runtime_overrides(overrides)

        if not cleaned:
            await interaction.response.send_message(
                f"Cleared custom template override for `{template_scope}`.",
                ephemeral=True,
            )
            return

        if template_scope == "member_left":
            preview = cleaned.replace("[[member]]", "<@111>").replace("[[count]]", "3")
        else:
            preview = cleaned.replace("[[initiator]]", "<@111>").replace("[[target]]", "<@222>")
        await interaction.response.send_message(
            f"Saved `{template_scope}` template. Preview:\n{preview}",
            ephemeral=True,
        )

    async def _admin_action_autocomplete(
        self, _interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        query = current.lower().strip()
        matches = [
            app_commands.Choice(name=f"{label} ({value})", value=value)
            for value, label, _description in ADMIN_ACTION_CHOICES
            if not query or query in value or query in label.lower()
        ]
        return matches[:25]

    async def _admin_relationship_type_autocomplete(
        self, _interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        query = current.lower().strip()
        definitions = self.relationship_service.list_relationship_types()
        matches = [
            app_commands.Choice(
                name=f"{relationship_type} · {definition.display_name or relationship_type}"[:100],
                value=relationship_type,
            )
            for relationship_type, definition in definitions
            if not query
            or query in relationship_type.lower()
            or (definition.display_name is not None and query in definition.display_name.lower())
        ]
        return matches[:25]

    async def _admin_request_id_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        query = current.lower().strip()
        request_ids = self._collect_request_ids_for_autocomplete(interaction)
        matches = [
            app_commands.Choice(name=request_id, value=request_id)
            for request_id in request_ids
            if not query or query in request_id.lower()
        ]
        return matches[:25]

    @app_commands.command(name="admin_relationship", description="Admin relationship hub.")
    @app_commands.describe(
        action="Admin action, or omit for usage help",
        user="Primary user for create/approve actions",
        target_user="Second user for create_for_users",
        request_id="Relationship request ID for approve_for_user",
        relationship_type="Type key used by create_for_users",
    )
    @app_commands.autocomplete(
        action=_admin_action_autocomplete,
        request_id=_admin_request_id_autocomplete,
        relationship_type=_admin_relationship_type_autocomplete,
    )
    async def admin_relationship(
        self,
        interaction: discord.Interaction,
        action: str | None = None,
        user: discord.User | None = None,
        target_user: discord.User | None = None,
        request_id: str | None = None,
        relationship_type: str | None = None,
    ) -> None:
        audit_id = generate_admin_audit_id(prefix="RELADM")
        if not self._is_admin_user(interaction):
            await interaction.response.send_message(
                embed=build_admin_embed(
                    title="Not Authorized",
                    description="You are not authorized to use this command.",
                    style="error",
                    action="relationship.admin",
                    reason_code="NOT_AUTHORIZED",
                    audit_id=audit_id,
                ),
                ephemeral=True,
            )
            return

        # Update display name cache
        self.relationship_service.update_user_display_name(
            user_id=interaction.user.id,
            display_name=interaction.user.display_name,
        )
        for selected_user in (user, target_user):
            if selected_user is None:
                continue
            self.relationship_service.update_user_display_name(
                user_id=selected_user.id,
                display_name=selected_user.display_name,
            )
        if action is None:
            await interaction.response.send_message(
                embed=self._build_admin_dashboard_embed(),
                ephemeral=True,
                view=AdminRelationshipGuidedFlowView(cog=self),
            )
            return

        valid_admin_actions = {value for value, _label, _description in ADMIN_ACTION_CHOICES}
        if action not in valid_admin_actions:
            await interaction.response.send_message(
                embed=build_admin_embed(
                    title="Invalid Action",
                    description="Use action autocomplete to choose a valid admin workflow.",
                    style="error",
                    action="relationship.admin",
                    reason_code="INVALID_ACTION",
                    audit_id=audit_id,
                    next_step="Re-run `/admin_relationship` and choose an action from autocomplete.",
                ),
                ephemeral=True,
            )
            return

        if action == "create_for_users":
            await self._admin_relationship_create_for_users(
                interaction,
                initiator=user,
                target=target_user,
                relationship_type=relationship_type,
            )
            return
        if action == "approve_for_user":
            await self._admin_relationship_approve_for_user(
                interaction,
                request_id=request_id,
                approver=user,
            )
            return

        await interaction.response.send_message("Unsupported admin action selected.", ephemeral=True)

    @app_commands.command(name="admin_relationship_type", description="Admin relationship type management.")
    @app_commands.describe(
        action="Type management action",
        relationship_type="Type key for add/remove actions",
        reverse_type="Reverse type key for add action (optional)",
        display_name="Display name for add action (optional)",
        type_preset="Preset arguments bundle for add action",
    )
    @app_commands.autocomplete(
        relationship_type=_admin_relationship_type_autocomplete,
        reverse_type=_admin_relationship_type_autocomplete,
    )
    @app_commands.choices(
        action=[
            app_commands.Choice(name="add", value="add"),
            app_commands.Choice(name="remove", value="remove"),
            app_commands.Choice(name="list", value="list"),
        ],
        type_preset=[
            app_commands.Choice(name="Directional Default", value="directional_default"),
            app_commands.Choice(name="Reciprocal Shared", value="reciprocal_shared"),
            app_commands.Choice(name="Exclusive Pair", value="exclusive_pair"),
            app_commands.Choice(name="Temporary Directional", value="temporary_directional"),
        ],
    )
    async def admin_relationship_type(
        self,
        interaction: discord.Interaction,
        action: str,
        relationship_type: str | None = None,
        reverse_type: str | None = None,
        display_name: str | None = None,
        type_preset: str = "directional_default",
    ) -> None:
        audit_id = generate_admin_audit_id(prefix="RELTYPE")
        if not self._is_admin_user(interaction):
            await interaction.response.send_message(
                embed=build_admin_embed(
                    title="Not Authorized",
                    description="You are not authorized to use this command.",
                    style="error",
                    action="relationship-type",
                    reason_code="NOT_AUTHORIZED",
                    audit_id=audit_id,
                ),
                ephemeral=True,
            )
            return
        if action == "add":
            if not relationship_type:
                await interaction.response.send_message(
                    embed=build_admin_embed(
                        title="Missing Required Input",
                        description="add requires `relationship_type`.",
                        style="error",
                        action="relationship-type.add",
                        reason_code="MISSING_RELATIONSHIP_TYPE",
                        audit_id=audit_id,
                    ),
                    ephemeral=True,
                )
                return
            await self._admin_relationship_type_upsert(
                interaction,
                relationship_type,
                reverse_type,
                display_name=display_name,
                type_preset=type_preset,
            )
            return
        if action == "remove":
            await self._admin_relationship_type_remove(interaction, relationship_type)
            return
        await self._admin_relationship_type_list(interaction)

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
                action="admin.relationship.create",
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
                action="admin.relationship.create",
                reason_code=create_decision.reason_code,
                style="error",
            )
            return
        if create_decision.request_id is None:
            await self._send_admin_embed_response(
                interaction,
                title="Request ID Missing",
                description="Relationship request was created but request_id is missing; cannot approve.",
                action="admin.relationship.create",
                reason_code="REQUEST_ID_MISSING",
                style="error",
            )
            return
        accept_decision = self.relationship_service.accept_request(
            request_id=create_decision.request_id,
            confirmer_id=target.id,
        )
        await self._send_admin_embed_response(
            interaction,
            title="Relationship Created",
            description=(
                f"Created request `{create_decision.request_id}`. "
                f"Auto-approve result: {accept_decision.reason}"
            ),
            action="admin.relationship.create",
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
        if request_id is None:
            await self._send_admin_embed_response(
                interaction,
                title="Missing Required Input",
                description="`approve_for_user` requires `request_id`.",
                action="admin.relationship.approve",
                reason_code="MISSING_REQUEST_ID",
                style="error",
            )
            return
        if approver is None:
            await self._send_admin_embed_response(
                interaction,
                title="Missing Required Input",
                description="`approve_for_user` requires `user`.",
                action="admin.relationship.approve",
                reason_code="MISSING_USER",
                style="error",
            )
            return
        decision = self.relationship_service.accept_request(request_id=request_id, confirmer_id=approver.id)
        await self._send_admin_embed_response(
            interaction,
            title="Relationship Request Approved" if decision.reason_code == "REQUEST_FINALIZED" else "Approval Result",
            description=decision.reason,
            action="admin.relationship.approve",
            reason_code=decision.reason_code,
            style="success" if getattr(decision, "allowed", True) else "error",
        )

    @app_commands.command(name="admin_relationship_request", description="Admin request workflow (view/update).")
    @app_commands.describe(
        action="Request action",
        user="User target for request actions",
        request_id="Request ID to update (optional for update; latest request for user will be used)",
        attribute="Attribute to update",
        attribute_value="Predefined value for selected attribute",
    )
    @app_commands.choices(
        action=[
            app_commands.Choice(name="view", value="view"),
            app_commands.Choice(name="update", value="update"),
        ],
        attribute=[
            app_commands.Choice(name="status", value="status"),
            app_commands.Choice(name="confirmed_at", value="confirmed_at"),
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
    async def admin_relationship_request(
        self,
        interaction: discord.Interaction,
        action: str,
        user: discord.User | None = None,
        request_id: str | None = None,
        attribute: str | None = None,
        attribute_value: str | None = None,
    ) -> None:
        audit_id = generate_admin_audit_id(prefix="RELREQ")
        if not self._is_admin_user(interaction):
            await interaction.response.send_message(
                embed=build_admin_embed(
                    title="Not Authorized",
                    description="You are not authorized to use this command.",
                    style="error",
                    action="relationship.request",
                    reason_code="NOT_AUTHORIZED",
                    audit_id=audit_id,
                ),
                ephemeral=True,
            )
            return
        if action == "view":
            await self._admin_debug_relationship(interaction, user=user, request_id=request_id)
            return
        resolved_request_id = request_id or (self._latest_request_id_for_user(user.id) if user else None)
        await self._admin_relationship_update_attribute(
            interaction=interaction,
            request_id=resolved_request_id,
            user=user,
            attribute=attribute,
            attribute_value=attribute_value,
        )

    @app_commands.command(name="admin_relationship_user", description="Admin user relationship workflow.")
    @app_commands.describe(
        action="User action",
        user="Target user",
    )
    @app_commands.choices(
        action=[
            app_commands.Choice(name="clear_history", value="clear_history"),
            app_commands.Choice(name="view", value="view"),
        ],
    )
    async def admin_relationship_user(
        self,
        interaction: discord.Interaction,
        action: str,
        user: discord.User,
    ) -> None:
        audit_id = generate_admin_audit_id(prefix="RELUSER")
        if not self._is_admin_user(interaction):
            await interaction.response.send_message(
                embed=build_admin_embed(
                    title="Not Authorized",
                    description="You are not authorized to use this command.",
                    style="error",
                    action="relationship.user",
                    reason_code="NOT_AUTHORIZED",
                    audit_id=audit_id,
                ),
                ephemeral=True,
            )
            return
        if action == "view":
            await self._admin_debug_relationship(interaction, user=user, request_id=None)
            return
        await self._admin_relationship_reset_user(interaction, user=user)


class _SafeTemplateValues(dict[str, object]):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


async def setup(bot: commands.Bot) -> None:
    service: RelationshipService = bot.relationship_service  # type: ignore[attr-defined]
    restart_service: RestartService = bot.restart_service  # type: ignore[attr-defined]
    command_guild_id = getattr(bot, "command_guild_id", None)
    if command_guild_id is None:
        raise ValueError("command_guild_id is required for RelationshipCog setup.")
    await bot.add_cog(RelationshipCog(bot, service, restart_service), guild=discord.Object(id=command_guild_id))


