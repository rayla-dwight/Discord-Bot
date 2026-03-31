from dataclasses import dataclass


@dataclass(slots=True)
class ServiceResult:
    success: bool
    reason: str | None = None
