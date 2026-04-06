from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol, TypeVar

import discord
from discord.webhook.async_ import async_context

from bot.utils.admin_ui import build_admin_embed

logger = logging.getLogger(__name__)
T = TypeVar("T")
RESTART_INTERACTION_STATE_KEYS = (
    "pending_restart_application_id",
    "pending_restart_token",
    "pending_restart_action",
    "pending_restart_audit_id",
    "pending_restart_started_at",
)


class StatusChannel(Protocol):
    async def fetch_message(self, id: int, /) -> discord.Message: ...

    async def send(self, content: str, /, **kwargs: object) -> discord.Message: ...


class StatusService:
    def __init__(
        self,
        *,
        status_message_id_file: str | None = None,
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.25,
        runtime_state_file: str | None = None,
        git_pull_log_file: str | None = None,
    ) -> None:
        path = status_message_id_file or os.getenv("STATUS_MESSAGE_ID_FILE", "status_message_id.txt")
        self._status_message_id_file = Path(path)
        self._max_retries = max_retries
        self._retry_backoff_seconds = retry_backoff_seconds
        self._runtime_state_file = Path(runtime_state_file or os.getenv("STATUS_RUNTIME_STATE_FILE", "status_runtime_state.json"))
        self._git_pull_log_file = Path(git_pull_log_file or os.getenv("GIT_PULL_LOG_FILE", "/home/ubuntu/adoption_bot/git_pull.log"))
        self._boot_started_at = self._now_iso()

    async def _run_with_http_retries(self, operation: str, action: Callable[[], Awaitable[T]]) -> T:
        attempt = 0
        while True:
            try:
                return await action()
            except discord.HTTPException:
                if attempt >= self._max_retries:
                    logger.warning(
                        "Status operation '%s' failed after %s retries.",
                        operation,
                        self._max_retries,
                        exc_info=True,
                    )
                    raise

                attempt += 1
                logger.warning(
                    "Status operation '%s' failed with HTTPException, retrying (%s/%s).",
                    operation,
                    attempt,
                    self._max_retries,
                    exc_info=True,
                )
                await asyncio.sleep(self._retry_backoff_seconds * attempt)

    def _load_status_message_id(self) -> int | None:
        if not self._status_message_id_file.exists():
            return None

        try:
            raw_value = self._status_message_id_file.read_text(encoding="utf-8").strip()
        except OSError:
            logger.warning("Failed reading status message id file: %s", self._status_message_id_file, exc_info=True)
            return None

        if not raw_value:
            return None

        try:
            return int(raw_value)
        except ValueError:
            logger.warning(
                "Ignoring invalid status message id '%s' from %s",
                raw_value,
                self._status_message_id_file,
            )
            return None

    def _save_status_message_id(self, message_id: int) -> None:
        try:
            self._status_message_id_file.parent.mkdir(parents=True, exist_ok=True)
            self._status_message_id_file.write_text(f"{message_id}\n", encoding="utf-8")
        except OSError:
            logger.warning(
                "Failed writing status message id (%s) to %s",
                message_id,
                self._status_message_id_file,
                exc_info=True,
            )

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    @staticmethod
    def _format_discord_timestamp(raw_value: str | None, *, style: str = "F") -> str:
        if raw_value is None:
            return "unknown"
        try:
            parsed = datetime.fromisoformat(raw_value.replace("Z", "+00:00"))
        except ValueError:
            return raw_value
        return f"<t:{int(parsed.timestamp())}:{style}>"

    def _load_runtime_state(self) -> dict[str, str]:
        if not self._runtime_state_file.exists():
            return {}
        try:
            payload = json.loads(self._runtime_state_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            logger.warning("Failed reading runtime state file: %s", self._runtime_state_file, exc_info=True)
            return {}
        if not isinstance(payload, dict):
            return {}
        return {str(key): str(value) for key, value in payload.items()}

    def _save_runtime_state(self, state: dict[str, str]) -> None:
        try:
            self._runtime_state_file.parent.mkdir(parents=True, exist_ok=True)
            self._runtime_state_file.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
        except OSError:
            logger.warning("Failed writing runtime state file: %s", self._runtime_state_file, exc_info=True)

    def record_pending_restart_ack(
        self,
        *,
        application_id: int,
        interaction_token: str,
        action: str,
        audit_id: str,
    ) -> None:
        state = self._load_runtime_state()
        state["pending_restart_application_id"] = str(application_id)
        state["pending_restart_token"] = interaction_token
        state["pending_restart_action"] = action
        state["pending_restart_audit_id"] = audit_id
        state["pending_restart_started_at"] = self._now_iso()
        self._save_runtime_state(state)

    def has_pending_restart_ack(self) -> bool:
        pending = self._load_pending_restart_ack()
        return pending is not None

    def clear_pending_restart_ack(self) -> None:
        state = self._load_runtime_state()
        for key in RESTART_INTERACTION_STATE_KEYS:
            state.pop(key, None)
        self._save_runtime_state(state)

    def _load_pending_restart_ack(self) -> dict[str, str] | None:
        state = self._load_runtime_state()
        pending = {key: state.get(key) for key in RESTART_INTERACTION_STATE_KEYS}
        if not pending["pending_restart_application_id"] or not pending["pending_restart_token"]:
            return None
        return {key: value for key, value in pending.items() if value is not None}

    def record_runtime_error(self, error: str) -> None:
        state = self._load_runtime_state()
        state["last_error"] = error
        state["last_error_at"] = self._now_iso()
        self._save_runtime_state(state)

    def _last_successful_git_pull(self) -> str:
        if not self._git_pull_log_file.exists():
            return "unknown"
        try:
            lines = self._git_pull_log_file.read_text(encoding="utf-8").splitlines()
        except OSError:
            logger.warning("Failed reading git pull log file: %s", self._git_pull_log_file, exc_info=True)
            return "unknown"
        current_block_timestamp: str | None = None
        last_success: str | None = None
        for line in lines:
            if line.startswith("==== ") and line.endswith(" ===="):
                current_block_timestamp = line[len("==== ") : -len(" ====")].strip()
                continue
            if "Git pull succeeded" in line and current_block_timestamp:
                last_success = current_block_timestamp
        return last_success or "unknown"

    def _last_git_pull_failure(self) -> str | None:
        if not self._git_pull_log_file.exists():
            return None
        try:
            lines = self._git_pull_log_file.read_text(encoding="utf-8").splitlines()
        except OSError:
            logger.warning("Failed reading git pull log file: %s", self._git_pull_log_file, exc_info=True)
            return None

        current_block_timestamp: str | None = None
        current_block_lines: list[str] = []
        last_failed_block: tuple[str, list[str]] | None = None
        for line in lines:
            if line.startswith("==== ") and line.endswith(" ===="):
                if current_block_timestamp and any("Git pull failed" in entry for entry in current_block_lines):
                    last_failed_block = (current_block_timestamp, current_block_lines[:])
                current_block_timestamp = line[len("==== ") : -len(" ====")].strip()
                current_block_lines = []
                continue
            current_block_lines.append(line)

        if current_block_timestamp and any("Git pull failed" in entry for entry in current_block_lines):
            last_failed_block = (current_block_timestamp, current_block_lines[:])

        if last_failed_block is None:
            return None

        timestamp, block_lines = last_failed_block
        useful_lines = [line.strip() for line in block_lines if line.strip() and "Git pull failed" not in line]
        summary = useful_lines[-1] if useful_lines else "Git pull failed before bot startup."
        return f"{timestamp} - {summary}"

    async def _edit_pending_restart_response(
        self,
        client: discord.Client,
        *,
        title: str,
        description: str,
        style: str,
        reason_code: str,
    ) -> bool:
        pending = self._load_pending_restart_ack()
        if pending is None:
            return False

        application_id = int(pending["pending_restart_application_id"])
        token = pending["pending_restart_token"]
        action = pending.get("pending_restart_action")
        audit_id = pending.get("pending_restart_audit_id")
        embed = build_admin_embed(
            title=title,
            description=description,
            style=style,
            action=action,
            reason_code=reason_code,
            audit_id=audit_id,
        )

        adapter = async_context.get()
        http = client.http
        await adapter.edit_original_interaction_response(
            application_id,
            token,
            session=http._HTTPClient__session,  # type: ignore[attr-defined]
            proxy=http.proxy,
            proxy_auth=http.proxy_auth,
            payload={"content": None, "embeds": [embed.to_dict()]},
        )
        return True

    async def report_pending_restart_success(self, client: discord.Client) -> bool:
        pending = self._load_pending_restart_ack()
        if pending is None:
            return False
        try:
            edited = await self._edit_pending_restart_response(
                client,
                title="Restart Complete",
                description="The bot rebooted successfully and is back online.",
                style="success",
                reason_code="RESTART_COMPLETED",
            )
        except discord.HTTPException:
            logger.warning("Failed to update pending restart acknowledgement as successful.", exc_info=True)
            edited = False
        self.clear_pending_restart_ack()
        return edited

    async def report_pending_restart_failure(self, client: discord.Client, *, reason: str | None = None) -> bool:
        pending = self._load_pending_restart_ack()
        if pending is None:
            return False

        state = self._load_runtime_state()
        error_at = state.get("last_error_at")
        last_error = state.get("last_error")
        git_pull_failure = self._last_git_pull_failure()
        failure_detail = reason or "The bot did not finish rebooting successfully."
        if last_error:
            failure_detail = f"{failure_detail}\n\nLast error: {error_at or 'unknown time'} - {last_error}"
        elif git_pull_failure:
            failure_detail = f"{failure_detail}\n\nLast deploy error: {git_pull_failure}"
        else:
            failure_detail = f"{failure_detail}\n\nCheck git pull logs and bot runtime logs for details."

        try:
            edited = await self._edit_pending_restart_response(
                client,
                title="Restart Failed",
                description=failure_detail,
                style="error",
                reason_code="BOOT_FAILED",
            )
        except discord.HTTPException:
            logger.warning("Failed to update pending restart acknowledgement as failed.", exc_info=True)
            edited = False
        self.clear_pending_restart_ack()
        return edited

    def _build_online_status_content(self) -> str:
        state = self._load_runtime_state()
        start_time = self._boot_started_at
        state["current_start_time"] = start_time
        state["last_online_at"] = self._now_iso()
        self._save_runtime_state(state)

        restart_time = state.get("last_restart_time", "unknown")
        restart_reason = state.get("last_restart_reason", "unknown")
        error_at = state.get("last_error_at")
        error = state.get("last_error", "none")
        error_text = f"{self._format_discord_timestamp(error_at)} - {error}" if error_at else error
        git_pull = self._last_successful_git_pull()

        return (
            "✅ Bot is online\n"
            f"• Start time: {self._format_discord_timestamp(start_time)}\n"
            f"• Last restart time: {self._format_discord_timestamp(restart_time)}\n"
            f"• Last restart reason: {restart_reason}\n"
            f"• Last error: {error_text}\n"
            f"• Last successful git pull: {git_pull}"
        )

    async def get_or_create_status_message(self, channel: StatusChannel, *, fallback_content: str) -> discord.Message:
        stored_message_id = self._load_status_message_id()
        if stored_message_id is not None:
            try:
                return await self._run_with_http_retries(
                    "fetch_message",
                    lambda: channel.fetch_message(stored_message_id),
                )
            except discord.NotFound:
                logger.info("Stored status message %s no longer exists; creating a replacement.", stored_message_id)
            except discord.Forbidden:
                logger.warning(
                    "Forbidden while fetching status message %s; creating a replacement.",
                    stored_message_id,
                )
            except discord.HTTPException:
                logger.warning(
                    "HTTP error while fetching status message %s; creating a replacement.",
                    stored_message_id,
                    exc_info=True,
                )

        message = await self._run_with_http_retries(
            "send_status_message",
            lambda: channel.send(fallback_content),
        )
        self._save_status_message_id(message.id)
        return message

    async def update_status(self, channel: StatusChannel, content: str) -> discord.Message | None:
        message = await self.get_or_create_status_message(channel, fallback_content=content)

        try:
            await self._run_with_http_retries(
                "edit_status_message",
                lambda: message.edit(content=content),
            )
            return message
        except discord.NotFound:
            logger.info("Status message %s vanished before edit; creating a replacement.", message.id)
        except discord.Forbidden:
            logger.warning("Missing permission to edit status message %s; sending a new status message.", message.id)
        except discord.HTTPException:
            logger.warning("HTTP error editing status message %s; sending a new status message.", message.id, exc_info=True)

        try:
            replacement = await self._run_with_http_retries(
                "send_replacement_status_message",
                lambda: channel.send(content),
            )
        except discord.Forbidden:
            logger.warning("Missing permission to send replacement status message.")
            return None
        except discord.HTTPException:
            return None

        self._save_status_message_id(replacement.id)
        return replacement

    async def report_online(self, channel: StatusChannel) -> None:
        await self.update_status(channel, self._build_online_status_content())

    async def report_shutdown_start(
        self,
        channel: StatusChannel,
        initiated_by: int | None = None,
        reason: str | None = None,
    ) -> None:
        state = self._load_runtime_state()
        state["last_restart_time"] = self._now_iso()
        state["last_restart_reason"] = reason or "Manual /restart command"
        if initiated_by is not None:
            state["last_restart_initiated_by"] = str(initiated_by)
        self._save_runtime_state(state)
        suffix = f" by <@{initiated_by}>" if initiated_by else ""
        await self.update_status(channel, f"🔄 Bot is restarting{suffix}...")

    async def report_shutdown_complete(self, channel: StatusChannel) -> None:
        await self.update_status(channel, "🛑 Bot is now offline.")
