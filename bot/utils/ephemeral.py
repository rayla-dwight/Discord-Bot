from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Awaitable, Callable

import discord

logger = logging.getLogger(__name__)
DEFAULT_EPHEMERAL_DISMISS_SECONDS = 90.0

DeleteCallback = Callable[[], Awaitable[object | None]]


@dataclass(slots=True)
class _EphemeralHandle:
    delete_callbacks: list[DeleteCallback]
    cleanup_task: asyncio.Task[None] | None = field(default=None, repr=False)


class EphemeralMessageManager:
    def __init__(self, *, dismiss_after_seconds: float = DEFAULT_EPHEMERAL_DISMISS_SECONDS) -> None:
        self.dismiss_after_seconds = dismiss_after_seconds
        self._handles: dict[int, _EphemeralHandle] = {}

    async def send(
        self,
        interaction: discord.Interaction,
        *,
        content: str | None = None,
        **kwargs: object,
    ) -> object | None:
        await self.clear_for_user(interaction.user.id)
        callbacks = await self._dispatch_single(interaction, content=content, **kwargs)
        self._register(interaction.user.id, callbacks)
        return None

    async def send_chunks(self, interaction: discord.Interaction, *, chunks: list[str]) -> None:
        await self.clear_for_user(interaction.user.id)
        callbacks = await self._dispatch_chunks(interaction, chunks=chunks)
        self._register(interaction.user.id, callbacks)

    async def clear_for_user(self, user_id: int) -> None:
        handle = self._handles.pop(user_id, None)
        if handle is None:
            return
        if handle.cleanup_task is not None:
            handle.cleanup_task.cancel()
        await self._delete_callbacks(handle.delete_callbacks)

    async def shutdown(self) -> None:
        user_ids = list(self._handles.keys())
        for user_id in user_ids:
            await self.clear_for_user(user_id)

    async def _dispatch_single(
        self,
        interaction: discord.Interaction,
        *,
        content: str | None = None,
        **kwargs: object,
    ) -> list[DeleteCallback]:
        send_kwargs = _normalize_send_kwargs(kwargs)
        if interaction.response.is_done():
            message = await interaction.followup.send(content, ephemeral=True, wait=True, **send_kwargs)
            return [message.delete]

        await interaction.response.send_message(content, ephemeral=True, **send_kwargs)
        return [interaction.delete_original_response]

    async def _dispatch_chunks(self, interaction: discord.Interaction, *, chunks: list[str]) -> list[DeleteCallback]:
        delete_callbacks: list[DeleteCallback] = []
        first_chunk, *remaining_chunks = chunks

        if interaction.response.is_done():
            first_message = await interaction.followup.send(first_chunk, ephemeral=True, wait=True)
            delete_callbacks.append(first_message.delete)
        else:
            await interaction.response.send_message(first_chunk, ephemeral=True)
            delete_callbacks.append(interaction.delete_original_response)

        for chunk in remaining_chunks:
            followup_message = await interaction.followup.send(chunk, ephemeral=True, wait=True)
            delete_callbacks.append(followup_message.delete)
        return delete_callbacks

    def _register(self, user_id: int, delete_callbacks: list[DeleteCallback]) -> None:
        handle = _EphemeralHandle(delete_callbacks=delete_callbacks)
        handle.cleanup_task = asyncio.create_task(self._cleanup_after_delay(user_id, handle))
        self._handles[user_id] = handle

    async def _cleanup_after_delay(self, user_id: int, handle: _EphemeralHandle) -> None:
        try:
            await asyncio.sleep(self.dismiss_after_seconds)
            if self._handles.get(user_id) is not handle:
                return
            self._handles.pop(user_id, None)
            await self._delete_callbacks(handle.delete_callbacks)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.debug("Failed while cleaning up ephemeral responses for user_id=%s", user_id, exc_info=True)

    async def _delete_callbacks(self, callbacks: list[DeleteCallback]) -> None:
        for delete_callback in callbacks:
            try:
                await delete_callback()
            except (discord.HTTPException, discord.Forbidden, discord.NotFound):
                logger.debug("Skipping ephemeral response cleanup after Discord API rejection.", exc_info=True)
            except Exception:
                logger.debug("Unexpected error while cleaning up ephemeral response.", exc_info=True)


def _normalize_send_kwargs(kwargs: dict[str, object]) -> dict[str, object]:
    normalized = dict(kwargs)
    if normalized.get("view") is None:
        normalized.pop("view", None)
    return normalized


def _get_ephemeral_manager(interaction: discord.Interaction) -> EphemeralMessageManager | None:
    client = getattr(interaction, "client", None)
    manager = getattr(client, "ephemeral_message_manager", None)
    if isinstance(manager, EphemeralMessageManager):
        return manager
    return None


def _response_is_done(interaction: discord.Interaction) -> bool:
    response = getattr(interaction, "response", None)
    is_done = getattr(response, "is_done", None)
    if callable(is_done):
        return bool(is_done())
    return False


async def send_managed_ephemeral(
    interaction: discord.Interaction,
    *,
    content: str | None = None,
    **kwargs: object,
) -> object | None:
    manager = _get_ephemeral_manager(interaction)
    if manager is not None:
        return await manager.send(interaction, content=content, **kwargs)

    send_kwargs = _normalize_send_kwargs(kwargs)
    if _response_is_done(interaction):
        wait = bool(send_kwargs.pop("wait", False))
        return await interaction.followup.send(content, ephemeral=True, wait=wait, **send_kwargs)
    return await interaction.response.send_message(content, ephemeral=True, **send_kwargs)


async def send_managed_ephemeral_chunks(interaction: discord.Interaction, *, lines: list[str]) -> None:
    chunks = _chunk_message_lines(lines)
    if not chunks:
        await send_managed_ephemeral(interaction, content="No data to display.")
        return

    manager = _get_ephemeral_manager(interaction)
    if manager is not None:
        await manager.send_chunks(interaction, chunks=chunks)
        return

    await send_managed_ephemeral(interaction, content=chunks[0])
    for chunk in chunks[1:]:
        await interaction.followup.send(chunk, ephemeral=True)


def _chunk_message_lines(lines: list[str], limit: int = 1800) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    current_length = 0
    for line in lines:
        additional = len(line) + (1 if current else 0)
        if current and current_length + additional > limit:
            chunks.append("\n".join(current))
            current = [line]
            current_length = len(line)
        else:
            current.append(line)
            current_length += additional
    if current:
        chunks.append("\n".join(current))
    return chunks
