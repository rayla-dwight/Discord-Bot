from __future__ import annotations

import logging
import os
import asyncio
from pathlib import Path
from collections.abc import Awaitable, Callable
from typing import Protocol, TypeVar

import discord

logger = logging.getLogger(__name__)
T = TypeVar("T")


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
    ) -> None:
        path = status_message_id_file or os.getenv("STATUS_MESSAGE_ID_FILE", "status_message_id.txt")
        self._status_message_id_file = Path(path)
        self._max_retries = max_retries
        self._retry_backoff_seconds = retry_backoff_seconds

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
        await self.update_status(channel, "✅ Bot is online")

    async def report_shutdown_start(self, channel: StatusChannel, initiated_by: int | None = None) -> None:
        suffix = f" by <@{initiated_by}>" if initiated_by else ""
        await self.update_status(channel, f"🔄 Bot is restarting{suffix}…")

    async def report_shutdown_complete(self, channel: StatusChannel) -> None:
        await self.update_status(channel, "🛑 Bot is now offline.")
