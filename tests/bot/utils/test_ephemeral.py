from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from bot.utils.ephemeral import EphemeralMessageManager, send_managed_ephemeral, send_managed_ephemeral_chunks


class DummyResponse:
    def __init__(self) -> None:
        self._done = False
        self.send_message = AsyncMock(side_effect=self._send_message)

    def is_done(self) -> bool:
        return self._done

    async def _send_message(self, *_args, **_kwargs) -> None:
        self._done = True


def _make_interaction(*, manager: EphemeralMessageManager, user_id: int) -> SimpleNamespace:
    followup_messages: list[SimpleNamespace] = []

    async def send_followup(*_args, **_kwargs):
        message = SimpleNamespace(delete=AsyncMock())
        followup_messages.append(message)
        return message

    interaction = SimpleNamespace(
        user=SimpleNamespace(id=user_id),
        response=DummyResponse(),
        followup=SimpleNamespace(send=AsyncMock(side_effect=send_followup)),
        delete_original_response=AsyncMock(),
        client=SimpleNamespace(ephemeral_message_manager=manager),
    )
    interaction._followup_messages = followup_messages
    return interaction


def test_send_managed_ephemeral_replaces_previous_response() -> None:
    async def scenario() -> None:
        manager = EphemeralMessageManager(dismiss_after_seconds=60.0)
        first = _make_interaction(manager=manager, user_id=101)
        second = _make_interaction(manager=manager, user_id=101)

        await send_managed_ephemeral(first, content="first")
        assert first.delete_original_response.await_count == 0

        await send_managed_ephemeral(second, content="second")

        assert first.delete_original_response.await_count == 1
        assert second.response.send_message.await_count == 1
        await manager.shutdown()

    asyncio.run(scenario())


def test_send_managed_ephemeral_chunks_cleans_all_messages_on_shutdown() -> None:
    async def scenario() -> None:
        manager = EphemeralMessageManager(dismiss_after_seconds=60.0)
        interaction = _make_interaction(manager=manager, user_id=202)

        await send_managed_ephemeral_chunks(interaction, lines=["a" * 1000, "b" * 1000, "c" * 1000])
        await manager.shutdown()

        assert interaction.delete_original_response.await_count == 1
        assert len(interaction._followup_messages) == 2
        assert interaction._followup_messages[0].delete.await_count == 1
        assert interaction._followup_messages[1].delete.await_count == 1

    asyncio.run(scenario())
