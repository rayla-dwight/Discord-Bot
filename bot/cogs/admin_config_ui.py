from __future__ import annotations

import logging
from typing import Protocol

import discord

from bot.utils.admin_ui import build_admin_embed, generate_admin_audit_id
from bot.utils.config import (
    ADMIN_SETUP_VISIBLE_ENV_VARS,
    ConfigError,
    validate_override_value,
    save_runtime_overrides,
)

logger = logging.getLogger(__name__)


class AdminConfigViewOwner(Protocol):
    def get_overrides(self) -> dict[str, str]: ...

    def get_current_value(self, key: str) -> str: ...


class OverrideValueModal(discord.ui.Modal, title="Update configuration value"):
    def __init__(self, *, key: str, current_value: str, owner: AdminConfigViewOwner) -> None:
        super().__init__()
        self.key = key
        self.owner = owner
        self.value = discord.ui.TextInput(
            label=f"{key} value",
            default=current_value,
            style=discord.TextStyle.paragraph,
            required=False,
            max_length=2000,
        )
        self.add_item(self.value)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        audit_id = generate_admin_audit_id(prefix="CFG")
        raw_value = str(self.value.value).strip()

        if raw_value:
            try:
                validate_override_value(self.key, raw_value)
            except ConfigError as exc:
                logger.info(
                    "audit.command.config.override_validation_failed user_id=%s key=%s reason_code=%s audit_id=%s",
                    interaction.user.id,
                    self.key,
                    exc.reason_code,
                    audit_id,
                )
                embed = build_admin_embed(
                    title="Validation Failed",
                    description=f"Invalid value: {exc}",
                    style="error",
                    action="config.set",
                    reason_code=exc.reason_code,
                    audit_id=audit_id,
                    next_step="Adjust the value and submit again, or clear it to remove the override.",
                )
                await interaction.response.send_message(embed=embed, ephemeral=True)
                return

        overrides = self.owner.get_overrides()
        if raw_value:
            overrides[self.key] = raw_value
        else:
            overrides.pop(self.key, None)

        path = save_runtime_overrides(overrides)
        embed = build_admin_embed(
            title="Override Saved",
            description=f"Saved override for `{self.key}`. Empty value removes the override.",
            style="success",
            action="config.set",
            reason_code="OVERRIDE_SAVED",
            audit_id=audit_id,
            next_step="Run `/admin restart` if this setting requires a fresh startup to take effect.",
        )
        embed.add_field(name="Config File", value=str(path)[:1024], inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)


class VariableSelect(discord.ui.Select):
    def __init__(self, *, owner: AdminConfigViewOwner) -> None:
        self.owner = owner
        options = [
            discord.SelectOption(label=key, value=key, description="Update runtime override")
            for key in sorted(ADMIN_SETUP_VISIBLE_ENV_VARS)
        ]
        super().__init__(placeholder="Select a variable to modify", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        key = self.values[0]
        current = self.owner.get_current_value(key)
        await interaction.response.send_modal(OverrideValueModal(key=key, current_value=current, owner=self.owner))


class VariableSelectView(discord.ui.View):
    def __init__(self, *, owner: AdminConfigViewOwner) -> None:
        super().__init__(timeout=300)
        self.add_item(VariableSelect(owner=owner))
