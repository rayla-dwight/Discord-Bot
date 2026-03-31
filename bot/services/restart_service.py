from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from bot.utils.permissions import is_restart_admin


@dataclass(slots=True)
class RestartRequest:
    user_id: int
    role_ids: set[int]


@dataclass(slots=True)
class RestartDecision:
    allowed: bool
    reason: str


class RestartService:
    def __init__(self, *, allowed_users: set[int], allowed_roles: set[int]) -> None:
        self._allowed_users = allowed_users
        self._allowed_roles = allowed_roles
        self._in_progress = False
        self._restart_requested = False

    def validate_restart_request(self, request: RestartRequest) -> RestartDecision:
        if self._in_progress:
            return RestartDecision(allowed=False, reason="Restart already in progress.")

        allowed = is_restart_admin(
            user_id=request.user_id,
            role_ids=request.role_ids,
            allowed_users=self._allowed_users,
            allowed_roles=self._allowed_roles,
        )

        if not allowed:
            return RestartDecision(allowed=False, reason="You are not authorized to restart the bot.")

        return RestartDecision(allowed=True, reason="Authorized")

    @property
    def restart_requested(self) -> bool:
        return self._restart_requested

    def begin_restart(self) -> None:
        self._in_progress = True
        self._restart_requested = True

    async def execute_restart(
        self,
        *,
        request: RestartRequest,
        announce_restart: Callable[[int], Awaitable[None]],
        shutdown: Callable[[], Awaitable[None]],
    ) -> RestartDecision:
        decision = self.validate_restart_request(request)
        if not decision.allowed:
            return decision

        self.begin_restart()
        await announce_restart(request.user_id)
        await shutdown()
        return RestartDecision(allowed=True, reason="Restart initiated.")
