import asyncio

from bot.services.restart_service import RestartRequest, RestartService


def test_restart_service_denies_unauthorized_user() -> None:
    service = RestartService(allowed_users={1}, allowed_roles={2})
    decision = service.validate_restart_request(RestartRequest(user_id=3, role_ids={4}))

    assert not decision.allowed
    assert decision.reason_code == "NOT_AUTHORIZED"


def test_restart_service_allows_authorized_user() -> None:
    service = RestartService(allowed_users={1}, allowed_roles=set())
    decision = service.validate_restart_request(RestartRequest(user_id=1, role_ids=set()))

    assert decision.allowed
    assert decision.reason_code == "AUTHORIZED"


def test_restart_service_blocks_when_in_progress() -> None:
    service = RestartService(allowed_users={1}, allowed_roles=set())
    service.begin_restart()
    assert service.restart_requested is True

    decision = service.validate_restart_request(RestartRequest(user_id=1, role_ids=set()))
    assert not decision.allowed
    assert decision.reason_code == "RESTART_IN_PROGRESS"


def test_restart_service_execute_restart_calls_hooks() -> None:
    service = RestartService(allowed_users={1}, allowed_roles=set())
    calls: list[str] = []

    async def announce_restart(user_id: int) -> None:
        calls.append(f"announce:{user_id}")

    async def shutdown() -> None:
        calls.append("shutdown")

    decision = asyncio.run(
        service.execute_restart(
            request=RestartRequest(user_id=1, role_ids=set()),
            announce_restart=announce_restart,
            shutdown=shutdown,
        )
    )

    assert decision.allowed
    assert decision.reason_code == "RESTART_INITIATED"
    assert calls == ["announce:1", "shutdown"]


def test_restart_service_execute_restart_handles_announce_failure() -> None:
    service = RestartService(allowed_users={1}, allowed_roles=set())

    async def announce_restart(_user_id: int) -> None:
        raise RuntimeError("cannot announce")

    async def shutdown() -> None:
        return None

    decision = asyncio.run(
        service.execute_restart(
            request=RestartRequest(user_id=1, role_ids=set()),
            announce_restart=announce_restart,
            shutdown=shutdown,
        )
    )

    assert not decision.allowed
    assert decision.reason_code == "ANNOUNCE_FAILED"
    assert service.restart_requested is False


def test_restart_service_execute_restart_handles_shutdown_failure() -> None:
    service = RestartService(allowed_users={1}, allowed_roles=set())

    async def announce_restart(_user_id: int) -> None:
        return None

    async def shutdown() -> None:
        raise RuntimeError("cannot shutdown")

    decision = asyncio.run(
        service.execute_restart(
            request=RestartRequest(user_id=1, role_ids=set()),
            announce_restart=announce_restart,
            shutdown=shutdown,
        )
    )

    assert not decision.allowed
    assert decision.reason_code == "SHUTDOWN_FAILED"
    assert service.restart_requested is False
