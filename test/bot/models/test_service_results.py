from bot.models.service_results import ServiceResult


def test_service_result_defaults() -> None:
    result = ServiceResult(success=True)
    assert result.success is True
    assert result.reason is None
