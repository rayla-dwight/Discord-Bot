# EevieTheFox
#
# Adoption Bot
# Relationship Views
# This module hosts user level UI classes called in cogs

#********** TO DO **********#
# refactor calls in relationship_cog

#********** Imports **********#
from __future__ import annotations
from typing import TYPE_CHECKING, Optional

# Discord Imports
import discord
from discord import ui
from discord import SelectOption

# Utils Imports
from bot.utils.ephemeral import send_managed_ephemeral

# Cog Imports
if TYPE_CHECKING:
    from bot.cogs.relationship_cog import RelationshipCog

#********** Global Constants **********#
RELATIONSHIP_VIEW_PAGE_SIZE = 8

# UI Constants
RELATIONSHIP_VIEW_FILTERS: dict[str, tuple[str, tuple[str, ...]]] = {
    "active": ("Active relationships", ("accepted",)),
    "pending": ("Pending relationships", ("pending",)),
    "history": ("Previous / ended relationships", ("ended", "rejected", "cancelled", "expired")),
    "all": ("All relationships", ("accepted", "pending", "ended", "rejected", "cancelled", "expired")),
}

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

#********** UI Classes ***********#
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
            await self.cog._send_ephemeral(interaction, embed=embed)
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
                await self.cog._send_ephemeral(interaction, embed=embed)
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
        self.filter_mode = "active"
        self.page_index = 0
        self.page_size = RELATIONSHIP_VIEW_PAGE_SIZE
        # Collect display names for all users in the relationships
        user_ids = set()
        for row in rows:
            user_ids.add(row.subject_id)
            user_ids.add(row.object_id)
        self.display_names = {user_id: self.cog.relationship_service.get_user_display_name(user_id=user_id) or f"<@{user_id}>" for user_id in user_ids}
        self.add_item(RelationshipViewFilterSelect(parent_view=self))
        self._sync_button_states()

    @property
    def filtered_rows(self) -> list[object]:
        _label, statuses = RELATIONSHIP_VIEW_FILTERS.get(self.filter_mode, RELATIONSHIP_VIEW_FILTERS["active"])
        return [row for row in self.rows if getattr(row, "status", None) in statuses]

    @property
    def current_filter_label(self) -> str:
        label, _statuses = RELATIONSHIP_VIEW_FILTERS.get(self.filter_mode, RELATIONSHIP_VIEW_FILTERS["active"])
        return label

    @property
    def total_pages(self) -> int:
        return max(1, (len(self.filtered_rows) + self.page_size - 1) // self.page_size)

    def _sync_button_states(self) -> None:
        self.prev_page.disabled = self.page_index <= 0
        self.next_page.disabled = self.page_index >= self.total_pages - 1

    def build_embed_for_page(self) -> discord.Embed:
        filtered_rows = self.filtered_rows
        page_rows = self.cog.presenter.slice_relationship_page(rows=filtered_rows, page_index=self.page_index, page_size=self.page_size)
        total_rows = len(filtered_rows)
        start_index = (self.page_index * self.page_size) + 1 if total_rows > 0 else 0
        end_index = min((self.page_index + 1) * self.page_size, total_rows) if total_rows > 0 else 0
        page_records = self.cog.relationship_queries.to_relationship_record_views(page_rows)
        entry_lines = self.cog.presenter.build_relationship_view_entry_lines(
            records=page_records,
            perspective_user_id=self.perspective_user_id,
            start_index=start_index if start_index > 0 else 1,
            display_names=self.display_names,
        )

        description_lines = [
            f"{EMOJIS['info']} Showing {self.current_filter_label.lower()} {start_index}–{end_index} of {total_rows}."
            if total_rows > 0
            else f"{EMOJIS['info']} No {self.current_filter_label.lower()} found.",
        ]
        if total_rows > 0:
            description_lines.extend(["", *entry_lines])

        embed = discord.Embed(
            title=f"{EMOJIS['family']} {self.title} · {self.current_filter_label}",
            description="\n".join(description_lines),
            color=EMBED_COLORS["primary"],
        )
        embed.set_footer(text=f"{EMOJIS['arrow_left']} Page {self.page_index + 1}/{self.total_pages} {EMOJIS['arrow_right']}")
        return embed

    async def _ensure_owner(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.viewer_id:
            return True
        await self.cog._send_ephemeral(interaction, content="Only the command invoker can use these pagination buttons.")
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

class RelationshipViewFilterSelect(discord.ui.Select):
    def __init__(self, *, parent_view: RelationshipViewPagination) -> None:
        self.parent_view = parent_view
        options = [
            discord.SelectOption(
                label=label,
                value=value,
                default=value == parent_view.filter_mode,
            )
            for value, (label, _statuses) in RELATIONSHIP_VIEW_FILTERS.items()
        ]
        super().__init__(
            placeholder="Choose which relationships to view...",
            min_values=1,
            max_values=1,
            row=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await self.parent_view._ensure_owner(interaction):
            return
        self.parent_view.filter_mode = self.values[0]
        self.parent_view.page_index = 0
        for option in self.options:
            option.default = option.value == self.parent_view.filter_mode
        self.parent_view._sync_button_states()
        await interaction.response.edit_message(embed=self.parent_view.build_embed_for_page(), view=self.parent_view)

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
