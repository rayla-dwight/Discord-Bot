from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from bot.cogs.admin_cog import AdminCog
from bot.services.restart_service import RestartDecision


class DummyInteraction:
    def __init__(self, *, guild=None, user=None) -> None:
        self.guild = guild
        self.user = user
        self.response = SimpleNamespace(send_message=AsyncMock())
        self.followup = SimpleNamespace(send=AsyncMock())


def test_admin_restart_rejects_unauthorized() -> None:
    restart_service = SimpleNamespace(
        validate_restart_request=lambda _req: RestartDecision(
            allowed=False,
            reason="denied",
            reason_code="NOT_AUTHORIZED",
        ),
        execute_restart=AsyncMock(),
    )
    bot = SimpleNamespace(status_service=SimpleNamespace(), shutdown_grace_seconds=15)
    cog = AdminCog(bot=bot, restart_service=restart_service)
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1, roles=[]))

    asyncio.run(cog.admin_restart.callback(cog, interaction))

    embed = interaction.response.send_message.await_args.kwargs["embed"]
    assert embed.title == "Restart Denied"
    assert "Reason Code: NOT_AUTHORIZED" in embed.footer.text
    restart_service.execute_restart.assert_not_called()


def test_admin_config_view_opens_selector(monkeypatch) -> None:
    cog = AdminCog(bot=SimpleNamespace(), restart_service=SimpleNamespace())
    monkeypatch.setattr(cog, "_is_admin_user", lambda _i: True)
    interaction = DummyInteraction(guild=object(), user=SimpleNamespace(id=1))

    asyncio.run(cog.config_view.callback(cog, interaction))

    kwargs = interaction.response.send_message.await_args.kwargs
    assert kwargs["view"] is not None
    assert kwargs["embed"].title == "Config Overrides"


def test_admin_relationship_create_delegates_to_relationship_cog(monkeypatch) -> None:
    relationship_cog = SimpleNamespace(
        _admin_relationship_create_for_users=AsyncMock(),
        relationship_service=SimpleNamespace(update_user_display_name=lambda **_kwargs: None),
    )
    bot = SimpleNamespace(get_cog=lambda name: relationship_cog if name == "RelationshipCog" else None)
    cog = AdminCog(bot=bot, restart_service=SimpleNamespace())
    monkeypatch.setattr(cog, "_is_admin_user", lambda _i: True)
    interaction = DummyInteraction(
        guild=object(),
        user=SimpleNamespace(id=1, display_name="Admin"),
    )
    user = SimpleNamespace(id=2, display_name="User2")
    target_user = SimpleNamespace(id=3, display_name="User3")

    asyncio.run(
        cog.relationship_create.callback(
            cog,
            interaction,
            user=user,
            target_user=target_user,
            relationship_type="owns_pet",
        )
    )

    relationship_cog._admin_relationship_create_for_users.assert_awaited_once()
