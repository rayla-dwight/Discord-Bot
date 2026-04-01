from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
import logging

from bot.utils.permissions import is_restart_admin

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class RestartRequest:
    user_id: int
    role_ids: set[int]


@dataclass(slots=True)
class RestartDecision:
    allowed: bool
    reason: str
    reason_code: str = "UNSPECIFIED"


class RestartService:
    def __init__(self, *, allowed_users: set[int], allowed_roles: set[int]) -> None:
        self._allowed_users = allowed_users
        self._allowed_roles = allowed_roles
        self._in_progress = False
        self._restart_requested = False

    def validate_restart_request(self, request: RestartRequest) -> RestartDecision:
        if self._in_progress:
            return RestartDecision(allowed=False, reason="Restart already in progress.", reason_code="RESTART_IN_PROGRESS")

        allowed = is_restart_admin(
            user_id=request.user_id,
            role_ids=request.role_ids,
            allowed_users=self._allowed_users,
            allowed_roles=self._allowed_roles,
        )

        if not allowed:
            return RestartDecision(
                allowed=False,
                reason="You are not authorized to restart the bot.",
                reason_code="NOT_AUTHORIZED",
            )

        return RestartDecision(allowed=True, reason="Authorized", reason_code="AUTHORIZED")

    @property
    def restart_requested(self) -> bool:
        return self._restart_requested

    def begin_restart(self) -> None:
        self._in_progress = True
        self._restart_requested = True

    def _mark_restart_failed(self) -> None:
        self._in_progress = False
        self._restart_requested = False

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
        try:
            await announce_restart(request.user_id)
        except Exception:
            logger.exception("Restart announce step failed for user_id=%s", request.user_id)
            self._mark_restart_failed()
            return RestartDecision(allowed=False, reason="Failed to announce restart.", reason_code="ANNOUNCE_FAILED")

        try:
            await shutdown()
        except Exception:
            logger.exception("Restart shutdown step failed for user_id=%s", request.user_id)
            self._mark_restart_failed()
            return RestartDecision(allowed=False, reason="Failed to perform graceful shutdown.", reason_code="SHUTDOWN_FAILED")

        return RestartDecision(allowed=True, reason="Restart initiated.", reason_code="RESTART_INITIATED")
