# EevieTheFox
#
# Adoption Bot
# Admin Views
# This module hosts admin level UI classes called in cogs

#********** TO DO **********#
# import UI classes from admin_cog

#********** Imports **********#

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
