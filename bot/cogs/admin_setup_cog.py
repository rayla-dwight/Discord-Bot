from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot.services.restart_service import RestartRequest, RestartService
from bot.utils.admin_ui import build_admin_embed, generate_admin_audit_id
from bot.utils.config import (
    ADMIN_SETUP_VISIBLE_ENV_VARS,
    ConfigError,
    SENSITIVE_ENV_VARS,
    get_effective_config_values,
    load_runtime_overrides,
    save_runtime_overrides,
    validate_override_value,
)

logger = logging.getLogger(__name__)


class OverrideValueModal(discord.ui.Modal, title="Update configuration value"):
    def __init__(self, *, key: str, current_value: str, cog: "AdminSetupCog") -> None:
        super().__init__()
        self.key = key
        self.cog = cog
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
                    "audit.command.admin_setup.override_validation_failed user_id=%s key=%s reason_code=%s audit_id=%s",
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

        overrides = self.cog.get_overrides()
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
            next_step="Run `/restart` if this setting requires a fresh startup to take effect.",
        )
        embed.add_field(name="Config File", value=str(path)[:1024], inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)


class VariableSelect(discord.ui.Select):
    def __init__(self, *, cog: "AdminSetupCog") -> None:
        self.cog = cog
        options = [
            discord.SelectOption(label=key, value=key, description="Update runtime override")
            for key in sorted(ADMIN_SETUP_VISIBLE_ENV_VARS)
        ]
        super().__init__(placeholder="Select a variable to modify", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        key = self.values[0]
        current = self.cog.get_current_value(key)
        await interaction.response.send_modal(OverrideValueModal(key=key, current_value=current, cog=self.cog))


class VariableSelectView(discord.ui.View):
    def __init__(self, *, cog: "AdminSetupCog") -> None:
        super().__init__(timeout=300)
        self.add_item(VariableSelect(cog=cog))


class AdminSetupCog(commands.Cog):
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

    def get_overrides(self) -> dict[str, str]:
        return load_runtime_overrides()

    def get_current_value(self, key: str) -> str:
        if key in SENSITIVE_ENV_VARS:
            return "<hidden>"
        raw = get_effective_config_values().get(key)
        return "" if raw is None else raw

    @app_commands.command(name="admin_setup", description="Admin-only runtime configuration overrides.")
    async def admin_setup(self, interaction: discord.Interaction) -> None:
        audit_id = generate_admin_audit_id(prefix="CFG")
        if interaction.guild is None:
            embed = build_admin_embed(
                title="Access Denied",
                description="This command is only available in servers.",
                style="error",
                action="config.view",
                reason_code="GUILD_ONLY",
                audit_id=audit_id,
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        if not self._is_admin_user(interaction):
            logger.info(
                "audit.command.admin_setup.denied user_id=%s guild_id=%s reason_code=%s audit_id=%s",
                interaction.user.id,
                getattr(interaction.guild, "id", None),
                "NOT_AUTHORIZED",
                audit_id,
            )
            embed = build_admin_embed(
                title="Not Authorized",
                description="You are not authorized to use /admin_setup.",
                style="error",
                action="config.view",
                reason_code="NOT_AUTHORIZED",
                audit_id=audit_id,
                next_step="Ask a server administrator or allowed staff role to run this command.",
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        logger.info(
            "audit.command.admin_setup.opened user_id=%s guild_id=%s audit_id=%s",
            interaction.user.id,
            getattr(interaction.guild, "id", None),
            audit_id,
        )
        embed = build_admin_embed(
            title="Admin Setup",
            description="Select a variable to override. Submit an empty value to remove an override.",
            style="info",
            action="config.view",
            reason_code="CONFIG_MENU_OPENED",
            audit_id=audit_id,
        )
        await interaction.response.send_message(
            embed=embed,
            view=VariableSelectView(cog=self),
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    service: RestartService = bot.restart_service  # type: ignore[attr-defined]
    command_guild_id = getattr(bot, "command_guild_id", None)
    if command_guild_id is None:
        raise ValueError("command_guild_id is required for AdminSetupCog setup.")
    await bot.add_cog(AdminSetupCog(bot, service), guild=discord.Object(id=command_guild_id))
