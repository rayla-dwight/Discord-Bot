from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import bot.cogs.admin_config_ui as admin_config_ui
from bot.cogs.admin_setup_cog import AdminSetupCog, OverrideValueModal, VariableSelect, VariableSelectView
from bot.services.restart_service import RestartDecision


class DummyInteraction:
    def __init__(self, *, guild=None, user=None) -> None:
        self.guild = guild
        self.user = user
        self.response = SimpleNamespace(send_message=AsyncMock(), send_modal=AsyncMock())


def test_is_admin_user_paths() -> None:
    service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=True, reason="ok"))
    cog = AdminSetupCog(bot=SimpleNamespace(), restart_service=service)

    assert cog._is_admin_user(DummyInteraction(guild=None, user=SimpleNamespace(id=1))) is False

    member = SimpleNamespace(
        id=1,
        roles=[SimpleNamespace(id=10)],
        guild_permissions=SimpleNamespace(administrator=True),
    )
    interaction = DummyInteraction(guild=object(), user=member)
    assert cog._is_admin_user(interaction) is True


def test_admin_setup_denied_and_success() -> None:
    service = SimpleNamespace(validate_restart_request=lambda _req: RestartDecision(allowed=False, reason="no"))
    cog = AdminSetupCog(bot=SimpleNamespace(), restart_service=service)
    user = SimpleNamespace(id=1, roles=[], guild_permissions=SimpleNamespace(administrator=False))
    interaction = DummyInteraction(guild=object(), user=user)

    asyncio.run(cog.admin_setup.callback(cog, interaction))
    kwargs = interaction.response.send_message.await_args.kwargs
    embed = kwargs["embed"]
    assert "not authorized" in embed.description.lower()
    assert "Reason Code: NOT_AUTHORIZED" in embed.footer.text
    assert "Audit ID" in embed.footer.text


def test_admin_setup_in_guild_success(monkeypatch) -> None:
    cog = AdminSetupCog(bot=SimpleNamespace(), restart_service=SimpleNamespace())
    monkeypatch.setattr(cog, "_is_admin_user", lambda _i: True)
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))
    asyncio.run(cog.admin_setup.callback(cog, interaction))
    kwargs = interaction.response.send_message.await_args.kwargs
    embed = kwargs["embed"]
    assert "Select a variable" in embed.description
    assert "Reason Code: CONFIG_MENU_OPENED" in embed.footer.text


def test_get_current_value_and_get_overrides(monkeypatch) -> None:
    cog = AdminSetupCog(bot=SimpleNamespace(), restart_service=SimpleNamespace())
    monkeypatch.setattr(
        "bot.cogs.admin_setup_cog.get_effective_config_values",
        lambda: {"LOG_LEVEL": "DEBUG", "DISCORD_BOT_TOKEN": "super-secret"},
    )
    monkeypatch.setattr("bot.cogs.admin_setup_cog.load_runtime_overrides", lambda: {"LOG_LEVEL": "DEBUG"})
    assert cog.get_current_value("LOG_LEVEL") == "DEBUG"
    assert cog.get_current_value("DISCORD_BOT_TOKEN") == "<hidden>"
    assert cog.get_overrides() == {"LOG_LEVEL": "DEBUG"}


def test_variable_select_excludes_sensitive_keys() -> None:
    cog = AdminSetupCog(bot=SimpleNamespace(), restart_service=SimpleNamespace())
    select = VariableSelect(owner=cog)
    option_values = {option.value for option in select.options}
    assert "DISCORD_BOT_TOKEN" not in option_values


def test_variable_select_and_modal_submit(monkeypatch) -> None:
    cog = AdminSetupCog(bot=SimpleNamespace(), restart_service=SimpleNamespace())
    monkeypatch.setattr(cog, "get_current_value", lambda _k: "old")
    monkeypatch.setattr(cog, "get_overrides", lambda: {"LOG_LEVEL": "INFO"})

    select = VariableSelect(owner=cog)
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))
    select._values = ["LOG_LEVEL"]
    asyncio.run(select.callback(interaction))
    interaction.response.send_modal.assert_awaited_once()

    modal = OverrideValueModal(key="LOG_LEVEL", current_value="INFO", owner=cog)
    modal.value._value = "DEBUG"
    monkeypatch.setattr(admin_config_ui, "save_runtime_overrides", lambda _o: "x.json")
    submit_interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))
    asyncio.run(modal.on_submit(submit_interaction))
    submit_interaction.response.send_message.assert_awaited_once()
    embed = submit_interaction.response.send_message.await_args.kwargs["embed"]
    assert "Reason Code: OVERRIDE_SAVED" in embed.footer.text
    assert any(field.name == "Config File" for field in embed.fields)


def test_modal_rejects_invalid_value(monkeypatch) -> None:
    cog = AdminSetupCog(bot=SimpleNamespace(), restart_service=SimpleNamespace())
    modal = OverrideValueModal(key="STATUS_CHANNEL_ID", current_value="", owner=cog)
    modal.value._value = "not-int"
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))
    asyncio.run(modal.on_submit(interaction))
    kwargs = interaction.response.send_message.await_args.kwargs
    embed = kwargs["embed"]
    assert "Invalid value" in embed.description
    assert "Reason Code" in embed.footer.text
    assert "Audit ID" in embed.footer.text


def test_variable_select_view_contains_selector() -> None:
    cog = AdminSetupCog(bot=SimpleNamespace(), restart_service=SimpleNamespace())
    view = VariableSelectView(owner=cog)
    assert len(view.children) == 1
