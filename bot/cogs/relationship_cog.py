from __future__ import annotations

import json
import logging
from datetime import datetime

import discord
from discord import app_commands
from discord.ext import commands

from bot.services.relationship_service import RelationshipService
from bot.services.restart_service import RestartRequest, RestartService
from bot.utils.config import load_runtime_overrides, save_runtime_overrides


logger = logging.getLogger(__name__)
DASHBOARD_MARKER_TEXT = "relationship-dashboard-static-v1"
RELATIONSHIP_VIEW_PAGE_SIZE = 8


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
        )

        embed = discord.Embed(
            title=self.title,
            description="\n".join(
                [
                    f"Showing active relationships {((self.page_index * self.page_size) + 1)}–"
                    f"{min((self.page_index + 1) * self.page_size, len(self.rows))} of {len(self.rows)}.",
                    "```",
                    *table_lines,
                    "```",
                ]
            ),
            color=discord.Color.blurple(),
        )
        embed.set_footer(text=f"Page {self.page_index + 1}/{self.total_pages}")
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
        await self.cog._create_relationship_request(
            interaction=interaction,
            user=self.target_user,
            relationship_type=relationship_type,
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


class AdminRelationshipGuidedFlowView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=240)
        self.add_item(AdminRelationshipActionSelect())


class AdminRelationshipActionSelect(discord.ui.Select):
    def __init__(self) -> None:
        options = [
            discord.SelectOption(
                label="Debug",
                value="debug",
                description="Inspect relationship rows for one user or request ID.",
                emoji="🔎",
            ),
            discord.SelectOption(
                label="Edit",
                value="edit",
                description="Update one relationship by ID (or initiator+target pair).",
                emoji="🛠️",
            ),
            discord.SelectOption(
                label="Reset User",
                value="reset_user",
                description="Delete all relationship history for a specific user.",
                emoji="🧹",
            ),
            discord.SelectOption(
                label="Type Upsert",
                value="type_upsert",
                description="Create or update a relationship type definition.",
                emoji="🧩",
            ),
            discord.SelectOption(
                label="Type Remove",
                value="type_remove",
                description="Delete a relationship type definition by key.",
                emoji="🗑️",
            ),
            discord.SelectOption(
                label="Type List",
                value="type_list",
                description="List all relationship type definitions.",
                emoji="📚",
            ),
            discord.SelectOption(
                label="Set Updates Channel",
                value="set_updates_channel",
                description="Pick where relationship update announcements are posted.",
                emoji="📣",
            ),
            discord.SelectOption(
                label="Set Dashboard Channel",
                value="set_dashboard_channel",
                description="Pick where the static relationship dashboard lives.",
                emoji="📌",
            ),
        ]
        super().__init__(
            placeholder="Pick an admin workflow...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        selected = self.values[0]
        guidance = {
            "debug": (
                "### Admin: debug\n"
                "Use one of these patterns:\n"
                "- `/admin_relationship action:debug user:@member`\n"
                "- `/admin_relationship action:debug request_id:REL-000123`"
            ),
            "edit": (
                "### Admin: edit\n"
                "Target selection (required):\n"
                "- `relationship_id`, OR\n"
                "- both `initiator` + `target`.\n\n"
                "Then include only fields you want to change:\n"
                "- `subject`, `relationship_type`, `object_user`, `status`,\n"
                "- `created_at`, `confirmed_at_mode`, `metadata_json`."
            ),
            "reset_user": (
                "### Admin: reset_user\n"
                "Required:\n"
                "- `/admin_relationship action:reset_user user:@member`"
            ),
            "type_upsert": (
                "### Admin: type_upsert\n"
                "Required:\n"
                "- `relationship_type`, `reverse_type`\n\n"
                "Optional:\n"
                "- `display_name`, `creatable`, `exclusive`, `allow_self`, `temporary`, `active`"
            ),
            "type_remove": (
                "### Admin: type_remove\n"
                "Required:\n"
                "- `/admin_relationship action:type_remove relationship_type:<key>`"
            ),
            "type_list": (
                "### Admin: type_list\n"
                "No additional options needed:\n"
                "- `/admin_relationship action:type_list`"
            ),
            "set_updates_channel": (
                "### Admin: set_updates_channel\n"
                "Required:\n"
                "- `/admin_relationship action:set_updates_channel announcement_channel:#channel`"
            ),
            "set_dashboard_channel": (
                "### Admin: set_dashboard_channel\n"
                "Required:\n"
                "- `/admin_relationship action:set_dashboard_channel announcement_channel:#channel`"
            ),
        }
        await interaction.response.edit_message(content=guidance[selected], view=None)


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

    def _format_relationship_card_line(self, *, row: object, perspective_user_id: int) -> str:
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
            f"{direction_emoji} <@{partner_id}> · **{relationship_label}** · "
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
            partner = f"<@{partner_id}>"
            lines.append(f"{index:<3} {partner:<18} {relationship_type[:16]:<16} {since:<10}")

        return lines

    def _build_relationship_view_lines(
        self, *, rows: list[object], perspective_user_id: int, title: str, max_rows: int = 20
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
                self._format_relationship_card_line(row=row, perspective_user_id=perspective_user_id)
                for row in grouped_rows["accepted"]
            )
        if grouped_rows["pending"]:
            lines.append("\n**Pending relationships**")
            lines.extend(
                self._format_relationship_card_line(row=row, perspective_user_id=perspective_user_id)
                for row in grouped_rows["pending"]
            )
        if grouped_rows["other"]:
            lines.append("\n**History**")
            lines.extend(
                self._format_relationship_card_line(row=row, perspective_user_id=perspective_user_id)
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

    def _build_dashboard_embed(self) -> discord.Embed:
        embed = discord.Embed(
            title="Relationship Dashboard",
            description=(
                "Use the buttons below for quick relationship actions.\n"
                "The dashboard message is public, but every button reply is private (ephemeral)."
            ),
            color=discord.Color.blurple(),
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

    @app_commands.command(name="relationship", description="Relationship hub with guided actions.")
    @app_commands.describe(
        action="Choose an action, or omit for an interactive menu",
        user="Target user for the selected action",
    )
    @app_commands.choices(
        action=[
            app_commands.Choice(name="create", value="create"),
            app_commands.Choice(name="end", value="end"),
            app_commands.Choice(name="view", value="view"),
            app_commands.Choice(name="accept", value="accept"),
            app_commands.Choice(name="reject", value="reject"),
            app_commands.Choice(name="cancel_request", value="cancel_request"),
        ],
    )
    async def relationship(
        self,
        interaction: discord.Interaction,
        action: str | None = None,
        user: discord.User | None = None,
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("This command is only available in servers.", ephemeral=True)
            return

        if action is None:
            await interaction.response.send_message(
                "### Relationship hub\n"
                "Flow: `create` → `end` → `view` → `accept` → `reject` → `cancel_request`.\n"
                "Choose a goal below and I'll show only the relevant command options.",
                ephemeral=True,
                view=RelationshipGuidedFlowView(),
            )
            return

        await self._run_relationship_action(interaction, action=action, user=user)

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

    async def _run_relationship_action(
        self,
        interaction: discord.Interaction,
        *,
        action: str,
        user: discord.User | discord.Member | None = None,
    ) -> None:
        if action == "create":
            if user is None:
                await interaction.response.send_message(
                    "Choose who you want to start this relationship with:",
                    ephemeral=True,
                    view=RelationshipActionUserSelectView(cog=self, action="create"),
                )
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
                await self._post_relationship_update(
                    guild=interaction.guild,
                    title="🎉 New relationship started",
                    description=f"<@{user.id}> and <@{interaction.user.id}> are now connected.",
                    color=discord.Color.green(),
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
                await self._post_relationship_update(
                    guild=interaction.guild,
                    title="💔 Relationship ended",
                    description=f"<@{interaction.user.id}> and <@{user.id}> are no longer in that relationship.",
                    color=discord.Color.red(),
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
    ) -> None:
        decision = self.relationship_service.create_request(
            subject_id=interaction.user.id,
            relationship_type=relationship_type,
            object_id=user.id,
            metadata={
                "guild_id": getattr(interaction.guild, "id", None),
                "channel_id": getattr(interaction.channel, "id", None),
            },
        )
        if decision.allowed and decision.request_id and self.relationship_requests_channel_id is not None:
            await self._post_relationship_request_message(
                interaction=interaction,
                target=user,
                relationship_type=relationship_type,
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
            color=discord.Color.blurple(),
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
                    await self._post_relationship_update(
                        guild=interaction.guild,
                        title="🎉 New relationship started",
                        description=f"<@{row.subject_id}> and <@{row.object_id}> are now connected.",
                        color=discord.Color.green(),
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
        await self._post_relationship_update(
            guild=member.guild,
            title="😢 Relationship update",
            description=(
                f"{member.mention} left the server, so {result.ended_pairs} active relationship(s) "
                "were automatically ended."
            ),
            color=discord.Color.orange(),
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

    async def _admin_debug_relationship(
        self, interaction: discord.Interaction, user: discord.User | None, request_id: str | None
    ) -> None:
        rows = self.relationship_service.debug_relationships(
            user_id=user.id if user is not None else None,
            request_id=request_id,
        )
        if not rows:
            await interaction.response.send_message("No relationship rows found.", ephemeral=True)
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
            await interaction.response.send_message("You are not authorized to use this command.", ephemeral=True)
            return

        resolved_relationship_id = relationship_id
        if resolved_relationship_id is None and initiator is not None and target is not None:
            pair_decision = self.relationship_service.get_pending_request_id_for_users(
                initiator_id=initiator.id,
                target_id=target.id,
            )
            if pair_decision.reason_code == "PENDING_REQUEST_NOT_FOUND":
                await interaction.response.send_message(
                    "No pending relationship request was found for that initiator/target pair.",
                    ephemeral=True,
                )
                return
            if pair_decision.reason_code == "MULTIPLE_PENDING_REQUESTS":
                await interaction.response.send_message(
                    "Multiple pending relationship requests were found for that initiator/target pair. "
                    "Please provide relationship_id.",
                    ephemeral=True,
                )
                return
            if pair_decision.request_id is None:
                await interaction.response.send_message(
                    "Could not resolve a relationship ID for that initiator/target pair.",
                    ephemeral=True,
                )
                return
            resolved_relationship_id = pair_decision.request_id

        if resolved_relationship_id is None:
            await interaction.response.send_message(
                "Provide relationship_id, or provide both initiator and target to select by user.",
                ephemeral=True,
            )
            return

        metadata: dict[str, object] | None = None
        if metadata_json is not None:
            try:
                parsed = json.loads(metadata_json)
            except json.JSONDecodeError:
                await interaction.response.send_message("metadata_json must be valid JSON.", ephemeral=True)
                return
            if not isinstance(parsed, dict):
                await interaction.response.send_message("metadata_json must decode to a JSON object.", ephemeral=True)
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
        await interaction.response.send_message(
            f"{decision.reason} (code: {decision.reason_code})",
            ephemeral=True,
        )

    async def _admin_relationship_reset_user(self, interaction: discord.Interaction, user: discord.User | None) -> None:
        if user is None:
            await interaction.response.send_message("Reset requires `user`.", ephemeral=True)
            return
        decision = self.relationship_service.admin_reset_relationship_history_for_user(user_id=user.id)
        await interaction.response.send_message(
            f"{decision.reason} (code: {decision.reason_code})",
            ephemeral=True,
        )

    async def _admin_relationship_type_upsert(
        self,
        interaction: discord.Interaction,
        relationship_type: str | None,
        reverse_type: str | None,
        display_name: str | None = None,
        creatable: bool = True,
        exclusive: bool = False,
        allow_self: bool = False,
        temporary: bool = False,
        active: bool = True,
    ) -> None:
        if not relationship_type or not reverse_type:
            await interaction.response.send_message(
                "type_upsert requires `relationship_type` and `reverse_type`.",
                ephemeral=True,
            )
            return
        decision = self.relationship_service.admin_upsert_relationship_type(
            relationship_type=relationship_type.strip(),
            reverse_type=reverse_type.strip(),
            display_name=display_name.strip() if display_name else None,
            creatable=creatable,
            exclusive=exclusive,
            allow_self=allow_self,
            attributes={"temporary": temporary, "active": active},
        )
        await interaction.response.send_message(
            f"{decision.reason} (code: {decision.reason_code})",
            ephemeral=True,
        )

    async def _admin_relationship_type_remove(
        self, interaction: discord.Interaction, relationship_type: str | None
    ) -> None:
        if not relationship_type:
            await interaction.response.send_message("type_remove requires `relationship_type`.", ephemeral=True)
            return
        decision = self.relationship_service.admin_remove_relationship_type(
            relationship_type=relationship_type.strip(),
        )
        await interaction.response.send_message(
            f"{decision.reason} (code: {decision.reason_code})",
            ephemeral=True,
        )

    async def _admin_relationship_type_list(self, interaction: discord.Interaction) -> None:
        definitions = self.relationship_service.list_relationship_types()
        if not definitions:
            await interaction.response.send_message("No relationship types configured.", ephemeral=True)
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

    @app_commands.command(name="admin_relationship", description="Admin relationship hub.")
    @app_commands.describe(
        action="Admin action, or omit for usage help",
        user="User target for debug/reset/edit workflows",
        request_id="Relationship request ID for debug/edit",
        relationship_id="Relationship request ID for edit",
    )
    @app_commands.choices(
        action=[
            app_commands.Choice(name="debug", value="debug"),
            app_commands.Choice(name="edit", value="edit"),
            app_commands.Choice(name="reset_user", value="reset_user"),
            app_commands.Choice(name="type_upsert", value="type_upsert"),
            app_commands.Choice(name="type_remove", value="type_remove"),
            app_commands.Choice(name="type_list", value="type_list"),
            app_commands.Choice(name="set_updates_channel", value="set_updates_channel"),
            app_commands.Choice(name="set_dashboard_channel", value="set_dashboard_channel"),
        ],
        status=[
            app_commands.Choice(name="pending", value="pending"),
            app_commands.Choice(name="accepted", value="accepted"),
            app_commands.Choice(name="rejected", value="rejected"),
        ],
        confirmed_at_mode=[
            app_commands.Choice(name="keep", value="keep"),
            app_commands.Choice(name="set_now", value="set_now"),
            app_commands.Choice(name="clear", value="clear"),
        ],
    )
    async def admin_relationship(
        self,
        interaction: discord.Interaction,
        action: str | None = None,
        user: discord.User | None = None,
        request_id: str | None = None,
        relationship_id: str | None = None,
        initiator: discord.User | None = None,
        target: discord.User | None = None,
        subject: discord.User | None = None,
        relationship_type: str | None = None,
        reverse_type: str | None = None,
        object_user: discord.User | None = None,
        status: str | None = None,
        created_at: str | None = None,
        confirmed_at_mode: str = "keep",
        metadata_json: str | None = None,
        display_name: str | None = None,
        creatable: bool = True,
        exclusive: bool = False,
        allow_self: bool = False,
        temporary: bool = False,
        active: bool = True,
        announcement_channel: discord.TextChannel | None = None,
    ) -> None:
        if not self._is_admin_user(interaction):
            await interaction.response.send_message("You are not authorized to use this command.", ephemeral=True)
            return

        if action is None:
            await interaction.response.send_message(
                "### Admin relationship hub\n"
                "Choose a workflow below and I'll show only the parameters relevant to that action.",
                ephemeral=True,
                view=AdminRelationshipGuidedFlowView(),
            )
            return

        if action == "debug":
            await self._admin_debug_relationship(interaction, user, request_id)
            return
        if action == "edit":
            await self._admin_relationship_edit(
                interaction=interaction,
                relationship_id=relationship_id,
                initiator=initiator,
                target=target,
                subject=subject,
                relationship_type=relationship_type,
                object_user=object_user,
                status=status,
                created_at=created_at,
                confirmed_at_mode=confirmed_at_mode,
                metadata_json=metadata_json,
            )
            return
        if action == "reset_user":
            await self._admin_relationship_reset_user(interaction, user)
            return
        if action == "type_upsert":
            await self._admin_relationship_type_upsert(
                interaction,
                relationship_type,
                reverse_type,
                display_name=display_name,
                creatable=creatable,
                exclusive=exclusive,
                allow_self=allow_self,
                temporary=temporary,
                active=active,
            )
            return
        if action == "type_remove":
            await self._admin_relationship_type_remove(interaction, relationship_type)
            return
        if action == "type_list":
            await self._admin_relationship_type_list(interaction)
            return
        if action == "set_updates_channel":
            await self._admin_updates_channel_set(interaction, announcement_channel)
            return
        if action == "set_dashboard_channel":
            await self._admin_dashboard_channel_set(interaction, announcement_channel)
            return

        await interaction.response.send_message("Unsupported admin action selected.", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    service: RelationshipService = bot.relationship_service  # type: ignore[attr-defined]
    restart_service: RestartService = bot.restart_service  # type: ignore[attr-defined]
    command_guild_id = getattr(bot, "command_guild_id", None)
    if command_guild_id is not None:
        await bot.add_cog(RelationshipCog(bot, service, restart_service), guild=discord.Object(id=command_guild_id))
        return

    await bot.add_cog(RelationshipCog(bot, service, restart_service))
