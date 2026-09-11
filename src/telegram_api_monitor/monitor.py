from dataclasses import dataclass
from datetime import datetime, timezone

import httpx


@dataclass(frozen=True)
class CheckResult:
    url: str
    success: bool
    status_code: int | None
    response_time_ms: float | None
    error: str | None
    checked_at: str
    status: str = "DOWN"


async def check_endpoint(
    url: str,
    timeout: float = 10.0,
    expected_status: int = 200,
    max_response_time_ms: float | None = None,
    retries: int = 3,
) -> CheckResult:
    last_error = None

    for attempt in range(retries):
        checked_at = datetime.now(timezone.utc).isoformat()

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.get(url)

            response_time_ms = response.elapsed.total_seconds() * 1000

            status_ok = response.status_code == expected_status
            response_time_ok = (
                max_response_time_ms is None
                or response_time_ms <= max_response_time_ms
            )

            if not status_ok:
                status = "DOWN"
                error = (
                    f"Expected HTTP {expected_status}, "
                    f"received HTTP {response.status_code}"
                )
            elif not response_time_ok:
                status = "DEGRADED"
                error = (
                    f"Response time {response_time_ms:.0f} ms "
                    f"exceeded maximum "
                    f"{max_response_time_ms:.0f} ms"
                )
            else:
                status = "UP"
                error = None

            return CheckResult(
                url=url,
                success=status == "UP",
                status_code=response.status_code,
                response_time_ms=response_time_ms,
                error=error,
                checked_at=checked_at,
                status=status,
            )

        except httpx.HTTPError as exc:
            last_error = exc

            if attempt < retries - 1:
                continue

    checked_at = datetime.now(timezone.utc).isoformat()

    return CheckResult(
        url=url,
        success=False,
        status_code=None,
        response_time_ms=None,
        error=f"Failed after {retries} attempts: {last_error}",
        checked_at=checked_at,
        status="DOWN",
    )
