from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest


class DummyInteraction:
    def __init__(self, *, guild=None, user=None) -> None:
        self.guild = guild
        self.user = user
        self.response = SimpleNamespace(send_message=AsyncMock(), send_modal=AsyncMock())


@pytest.fixture
def fake_member():
    return SimpleNamespace(
        id=42,
        roles=[SimpleNamespace(id=7), SimpleNamespace(id=8)],
        guild_permissions=SimpleNamespace(administrator=False),
    )


@pytest.fixture
def fake_interaction(fake_member):
    return DummyInteraction(guild=SimpleNamespace(id=1), user=fake_member)
