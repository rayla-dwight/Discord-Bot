# EevieTheFox
#
# Adoption Bot
# Relationship Embeds
# This module hosts embed formatting for relationships



#********** TO DO **********#
# migrate relationship presentation/format methods

#********** Imports **********#
from solaar.ui.about.presenter import Presenter

#********** Class Definition **********#
class EmbedBuilder:
    def build_admin_dashboard_embed(self) -> discord.Embed:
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
                "Use /moderator relationship-type list for relationship-type management."
            )
        )
        return embed

    def build_admin_action_guidance_text(self, action: str) -> str:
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

    def build_dashboard_embed(self) -> discord.Embed:
        custom_dashboard_text = self._get_custom_template("RELATIONSHIP_DASHBOARD_TEXT")
        default_dashboard_text = (
            f"{EMOJIS['sparkles']} Use the buttons below for quick relationship actions.\n"
            f"{EMOJIS['info']} The dashboard message is public, but every button reply is private (ephemeral)."
        )
        description = custom_dashboard_text or default_dashboard_text
        embed = discord.Embed(
            title=f"{EMOJIS['heart']} Relationship Dashboard",
            description=description,
            color=EMBED_COLORS["primary"],
        )
        embed.set_footer(text=DASHBOARD_MARKER_TEXT)
        return embed