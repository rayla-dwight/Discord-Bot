from __future__ import annotations

import asyncio

import discord

from bot.services.status_service import StatusService


class DummyResponse:
    def __init__(self, status: int) -> None:
        self.status = status
        self.reason = "test"
        self.text = ""


class FakeMessage:
    def __init__(self, message_id: int) -> None:
        self.id = message_id
        self.raise_on_edit: Exception | None = None

    async def edit(self, *, content: str) -> None:
        if self.raise_on_edit:
            raise self.raise_on_edit


class FakeChannel:
    def __init__(self) -> None:
        self.msg = FakeMessage(1)
        self.raise_on_send: Exception | None = None

    async def fetch_message(self, _id: int):
        return self.msg

    async def send(self, _content: str, **_kwargs):
        if self.raise_on_send:
            raise self.raise_on_send
        return FakeMessage(2)


def test_update_status_returns_none_when_send_forbidden(tmp_path) -> None:
    file_path = tmp_path / "msg.txt"
    file_path.write_text("1\n", encoding="utf-8")
    service = StatusService(status_message_id_file=str(file_path))
    channel = FakeChannel()
    channel.msg.raise_on_edit = discord.Forbidden(response=DummyResponse(403), message="x")
    channel.raise_on_send = discord.Forbidden(response=DummyResponse(403), message="x")

    result = asyncio.run(service.update_status(channel, "hello"))
    assert result is None


def test_report_helpers(tmp_path) -> None:
    file_path = tmp_path / "msg.txt"
    service = StatusService(status_message_id_file=str(file_path))

    calls = []

    async def fake_update(_channel, content: str):
        calls.append(content)

    service.update_status = fake_update  # type: ignore[method-assign]
    asyncio.run(service.report_online(object()))
    asyncio.run(service.report_shutdown_start(object(), initiated_by=123))
    asyncio.run(service.report_shutdown_complete(object()))

    assert "online" in calls[0]
    assert "<@123>" in calls[1]
    assert "offline" in calls[2]
