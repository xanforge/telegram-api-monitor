"""One-off check-and-record service used by the bot and CLI."""

from __future__ import annotations

from typing import Optional

from .database import DbPath, save_check
from .monitor import CheckResult, Fetch, check_endpoint


async def monitor_endpoint(
    url: str,
    db_path: Optional[DbPath] = None,
    expected_status: int = 200,
    max_response_time_ms: Optional[float] = None,
    fetch: Optional[Fetch] = None,
) -> CheckResult:
    result = await check_endpoint(
        url,
        expected_status=expected_status,
        max_response_time_ms=max_response_time_ms,
        fetch=fetch,
    )
    save_check(result, **({} if db_path is None else {"db_path": db_path}))
    return result
