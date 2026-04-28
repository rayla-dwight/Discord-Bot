# EevieTheFox
#
# Adoption Bot
# Relationship Views
# This module hosts UI functions called in cogs

#********** TO DO **********#
# import UI functions from relationship_cog and admin_cog

#********** Imports **********#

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