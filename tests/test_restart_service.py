import asyncio

from bot.services.restart_service import RestartRequest, RestartService


def test_restart_service_denies_unauthorized_user() -> None:
    service = RestartService(allowed_users={1}, allowed_roles={2})
    decision = service.validate_restart_request(RestartRequest(user_id=3, role_ids={4}))

    assert not decision.allowed


def test_restart_service_allows_authorized_user() -> None:
    service = RestartService(allowed_users={1}, allowed_roles=set())
    decision = service.validate_restart_request(RestartRequest(user_id=1, role_ids=set()))

    assert decision.allowed


def test_restart_service_blocks_when_in_progress() -> None:
    service = RestartService(allowed_users={1}, allowed_roles=set())
    service.begin_restart()
    assert service.restart_requested is True

    decision = service.validate_restart_request(RestartRequest(user_id=1, role_ids=set()))
    assert not decision.allowed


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
    assert calls == ["announce:1", "shutdown"]
