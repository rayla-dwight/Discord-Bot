import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord

from bot.services.status_service import StatusService


class DummyResponse:
    def __init__(self, status: int) -> None:
        self.status = status
        self.reason = "test"
        self.text = ""


def make_not_found() -> discord.NotFound:
    return discord.NotFound(response=DummyResponse(404), message="missing")


def make_forbidden(message: str = "forbidden") -> discord.Forbidden:
    return discord.Forbidden(response=DummyResponse(403), message=message)


def make_http_error(status: int = 500, message: str = "http error") -> discord.HTTPException:
    return discord.HTTPException(response=DummyResponse(status), message=message)


class FakeMessage:
    def __init__(self, message_id: int, content: str = "") -> None:
        self.id = message_id
        self.content = content
        self.raise_on_edit: Exception | None = None

    async def edit(self, *, content: str) -> None:
        if self.raise_on_edit is not None:
            raise self.raise_on_edit
        self.content = content


class FakeChannel:
    def __init__(self) -> None:
        self.messages: dict[int, FakeMessage] = {}
        self.next_id = 100
        self.sent_contents: list[str] = []
        self.raise_on_send: Exception | None = None
        self.send_failures: list[Exception] = []

    async def fetch_message(self, message_id: int) -> FakeMessage:
        message = self.messages.get(message_id)
        if message is None:
            raise make_not_found()
        return message

    async def send(self, content: str, **_: object) -> FakeMessage:
        if self.send_failures:
            raise self.send_failures.pop(0)
        if self.raise_on_send is not None:
            raise self.raise_on_send
        message = FakeMessage(self.next_id, content=content)
        self.messages[self.next_id] = message
        self.next_id += 1
        self.sent_contents.append(content)
        return message


def test_get_or_create_reuses_existing_message(tmp_path) -> None:
    message_id_file = tmp_path / "status_message_id.txt"
    message_id_file.write_text("555\n", encoding="utf-8")

    channel = FakeChannel()
    existing = FakeMessage(555)
    channel.messages[555] = existing

    service = StatusService(status_message_id_file=str(message_id_file))
    result = asyncio.run(service.get_or_create_status_message(channel, fallback_content="x"))

    assert result is existing
    assert channel.sent_contents == []


def test_get_or_create_replaces_deleted_message(tmp_path) -> None:
    message_id_file = tmp_path / "status_message_id.txt"
    message_id_file.write_text("555\n", encoding="utf-8")

    channel = FakeChannel()
    service = StatusService(status_message_id_file=str(message_id_file))

    replacement = asyncio.run(service.get_or_create_status_message(channel, fallback_content="online"))

    assert replacement.id == 100
    assert message_id_file.read_text(encoding="utf-8").strip() == "100"


def test_update_status_sends_new_message_when_edit_forbidden(tmp_path) -> None:
    message_id_file = tmp_path / "status_message_id.txt"
    message_id_file.write_text("555\n", encoding="utf-8")

    channel = FakeChannel()
    existing = FakeMessage(555)
    existing.raise_on_edit = make_forbidden("no edit")
    channel.messages[555] = existing

    service = StatusService(status_message_id_file=str(message_id_file))
    replacement = asyncio.run(service.update_status(channel, "🔄 Bot is restarting…"))

    assert replacement is not None
    assert replacement.id == 100
    assert replacement.content == "🔄 Bot is restarting…"
    assert message_id_file.read_text(encoding="utf-8").strip() == "100"


def test_update_status_handles_invalid_stored_id(tmp_path) -> None:
    message_id_file = tmp_path / "status_message_id.txt"
    message_id_file.write_text("invalid\n", encoding="utf-8")

    channel = FakeChannel()
    service = StatusService(status_message_id_file=str(message_id_file))

    result = asyncio.run(service.update_status(channel, "✅ Bot is online"))

    assert result is not None
    assert result.id == 100
    assert message_id_file.read_text(encoding="utf-8").strip() == "100"


def test_update_status_retries_transient_http_errors_on_send(tmp_path) -> None:
    message_id_file = tmp_path / "status_message_id.txt"
    channel = FakeChannel()
    channel.send_failures = [make_http_error(), make_http_error()]
    service = StatusService(status_message_id_file=str(message_id_file), max_retries=2, retry_backoff_seconds=0)

    result = asyncio.run(service.update_status(channel, "✅ Bot is online"))

    assert result is not None
    assert result.id == 100
    assert channel.sent_contents == ["✅ Bot is online"]


def test_update_status_returns_none_when_replacement_send_exhausts_retries(tmp_path) -> None:
    message_id_file = tmp_path / "status_message_id.txt"
    message_id_file.write_text("555\n", encoding="utf-8")

    channel = FakeChannel()
    existing = FakeMessage(555)
    existing.raise_on_edit = make_not_found()
    channel.messages[555] = existing
    channel.raise_on_send = make_http_error()
    service = StatusService(status_message_id_file=str(message_id_file), max_retries=1, retry_backoff_seconds=0)

    result = asyncio.run(service.update_status(channel, "🔄 Bot is restarting…"))

    assert result is None


def test_record_pending_restart_ack_and_clear(tmp_path) -> None:
    runtime_state_file = tmp_path / "status_runtime_state.json"
    service = StatusService(runtime_state_file=str(runtime_state_file))

    service.record_pending_restart_ack(
        application_id=123,
        interaction_token="token-123",
        action="admin.restart",
        audit_id="RST-12345678",
    )

    assert service.has_pending_restart_ack() is True
    payload = runtime_state_file.read_text(encoding="utf-8")
    assert "pending_restart_application_id" in payload
    assert "token-123" in payload

    service.clear_pending_restart_ack()

    assert service.has_pending_restart_ack() is False


def test_report_pending_restart_success_clears_state(tmp_path, monkeypatch) -> None:
    runtime_state_file = tmp_path / "status_runtime_state.json"
    service = StatusService(runtime_state_file=str(runtime_state_file))
    service.record_pending_restart_ack(
        application_id=123,
        interaction_token="token-123",
        action="restart",
        audit_id="RST-12345678",
    )

    editor = AsyncMock(return_value=True)
    monkeypatch.setattr(service, "_edit_pending_restart_response", editor)

    result = asyncio.run(service.report_pending_restart_success(SimpleNamespace()))

    assert result is True
    assert service.has_pending_restart_ack() is False
    kwargs = editor.await_args.kwargs
    assert kwargs["title"] == "Restart Complete"
    assert kwargs["reason_code"] == "RESTART_COMPLETED"


def test_report_pending_restart_success_clears_state_when_edit_fails(tmp_path, monkeypatch) -> None:
    runtime_state_file = tmp_path / "status_runtime_state.json"
    service = StatusService(runtime_state_file=str(runtime_state_file))
    service.record_pending_restart_ack(
        application_id=123,
        interaction_token="token-123",
        action="restart",
        audit_id="RST-12345678",
    )

    async def fail_editor(*_args, **_kwargs):
        raise make_http_error()

    monkeypatch.setattr(service, "_edit_pending_restart_response", fail_editor)

    result = asyncio.run(service.report_pending_restart_success(SimpleNamespace()))

    assert result is False
    assert service.has_pending_restart_ack() is False


def test_report_pending_restart_failure_includes_last_error(tmp_path, monkeypatch) -> None:
    runtime_state_file = tmp_path / "status_runtime_state.json"
    service = StatusService(runtime_state_file=str(runtime_state_file))
    service.record_pending_restart_ack(
        application_id=123,
        interaction_token="token-123",
        action="restart",
        audit_id="RST-12345678",
    )
    service.record_runtime_error("Boot exploded")

    editor = AsyncMock(return_value=True)
    monkeypatch.setattr(service, "_edit_pending_restart_response", editor)

    result = asyncio.run(service.report_pending_restart_failure(SimpleNamespace(), reason="The bot did not come back."))

    assert result is True
    assert service.has_pending_restart_ack() is False
    kwargs = editor.await_args.kwargs
    assert kwargs["title"] == "Restart Failed"
    assert "Boot exploded" in kwargs["description"]


def test_report_pending_restart_failure_clears_state_when_edit_fails(tmp_path, monkeypatch) -> None:
    runtime_state_file = tmp_path / "status_runtime_state.json"
    service = StatusService(runtime_state_file=str(runtime_state_file))
    service.record_pending_restart_ack(
        application_id=123,
        interaction_token="token-123",
        action="restart",
        audit_id="RST-12345678",
    )

    async def fail_editor(*_args, **_kwargs):
        raise make_http_error()

    monkeypatch.setattr(service, "_edit_pending_restart_response", fail_editor)

    result = asyncio.run(service.report_pending_restart_failure(SimpleNamespace(), reason="The bot did not come back."))

    assert result is False
    assert service.has_pending_restart_ack() is False


def test_report_pending_restart_failure_falls_back_to_git_pull_failure(tmp_path, monkeypatch) -> None:
    runtime_state_file = tmp_path / "status_runtime_state.json"
    git_pull_log_file = tmp_path / "git_pull.log"
    git_pull_log_file.write_text(
        "==== 2026-04-05 21:00:00 ====\nGit pull failed\nfatal: remote hung up unexpectedly\n",
        encoding="utf-8",
    )
    service = StatusService(runtime_state_file=str(runtime_state_file), git_pull_log_file=str(git_pull_log_file))
    service.record_pending_restart_ack(
        application_id=123,
        interaction_token="token-123",
        action="restart",
        audit_id="RST-12345678",
    )

    editor = AsyncMock(return_value=True)
    monkeypatch.setattr(service, "_edit_pending_restart_response", editor)

    result = asyncio.run(service.report_pending_restart_failure(SimpleNamespace(), reason="The bot did not come back."))

    assert result is True
    kwargs = editor.await_args.kwargs
    assert kwargs["title"] == "Restart Failed"
    assert "Last deploy error" in kwargs["description"]
    assert "fatal: remote hung up unexpectedly" in kwargs["description"]
