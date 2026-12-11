"""Stdlib asyncio scheduler: periodic checks plus transition alerts.

No APScheduler / JobQueue dependency: a plain ``asyncio`` loop wakes every
second, checks whichever endpoints are due, and sends a Telegram message
only when an endpoint's state changes (DOWN / DEGRADED / recovered).
One endpoint failing never stops the others.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Awaitable, Callable, Optional

from .database import DbPath, get_connection, initialize_database, save_check
from .monitor import DEGRADED, DOWN, UP, CheckResult, Fetch, check_endpoint

CheckFn = Callable[..., Awaitable[CheckResult]]


def is_due(
    last_checked_at: Optional[str],
    interval_seconds: int,
    now: Optional[datetime] = None,
) -> bool:
    if not last_checked_at:
        return True
    now = now or datetime.now(timezone.utc)
    try:
        last_checked = datetime.fromisoformat(last_checked_at)
    except ValueError:
        return True
    if last_checked.tzinfo is None:
        last_checked = last_checked.replace(tzinfo=timezone.utc)
    return (now - last_checked).total_seconds() >= interval_seconds


def format_alert(previous_status: str, result: CheckResult, endpoint) -> str:
    """Alert text for a state transition (never called for the first check)."""
    if result.status == DOWN:
        return (
            "🔴 API DOWN\n\n"
            f"URL: {result.url}\n"
            f"Expected: HTTP {endpoint['expected_status']}\n"
            f"Received: {result.status_code or 'No response'}\n"
            f"Error: {result.error or 'Unknown error'}\n"
            f"Detected: {result.checked_at}"
        )
    if result.status == DEGRADED:
        threshold = endpoint["max_response_time_ms"]
        threshold_text = f"{threshold:.0f} ms" if threshold is not None else "n/a"
        response_text = (
            f"{result.response_time_ms:.0f} ms"
            if result.response_time_ms is not None
            else "n/a"
        )
        return (
            "🟡 API DEGRADED\n\n"
            f"URL: {result.url}\n"
            f"HTTP status: {result.status_code}\n"
            f"Response time: {response_text}\n"
            f"Maximum allowed: {threshold_text}\n"
            f"Detected: {result.checked_at}"
        )
    title = (
        "🟢 API RECOVERED"
        if previous_status == DOWN
        else "🟢 API PERFORMANCE RECOVERED"
    )
    response_text = (
        f"{result.response_time_ms:.0f} ms"
        if result.response_time_ms is not None
        else "n/a"
    )
    return (
        f"{title}\n\n"
        f"URL: {result.url}\n"
        f"HTTP status: {result.status_code}\n"
        f"Response time: {response_text}\n"
        f"Recovered: {result.checked_at}"
    )


async def monitor_all_endpoints(
    bot=None,
    db_path: Optional[DbPath] = None,
    check_fn: Optional[CheckFn] = None,
    fetch: Optional[Fetch] = None,
    now: Optional[datetime] = None,
    force: bool = False,
) -> list[CheckResult]:
    """Run one scheduler pass over due endpoints; returns their results.

    ``bot`` is anything with ``async send_message(chat_id, text)`` (the real
    Telegram bot, or a fake in the demo/tests). With ``bot=None`` results are
    only recorded. ``force=True`` ignores intervals (used by the demo).
    """
    kwargs = {} if db_path is None else {"db_path": db_path}
    initialize_database(**kwargs)
    now = now or datetime.now(timezone.utc)

    with get_connection(**kwargs) as connection:
        endpoints = connection.execute(
            """
            SELECT id, user_id, url, interval_seconds, expected_status,
                   max_response_time_ms, last_status, last_checked_at
            FROM endpoints WHERE active = 1 ORDER BY id
            """
        ).fetchall()

    results: list[CheckResult] = []
    for endpoint in endpoints:
        try:
            if not force and not is_due(
                endpoint["last_checked_at"], endpoint["interval_seconds"], now
            ):
                continue

            if check_fn is not None:
                result = await check_fn(
                    endpoint["url"],
                    expected_status=endpoint["expected_status"],
                    max_response_time_ms=endpoint["max_response_time_ms"],
                )
            else:
                result = await check_endpoint(
                    endpoint["url"],
                    expected_status=endpoint["expected_status"],
                    max_response_time_ms=endpoint["max_response_time_ms"],
                    fetch=fetch,
                )
            results.append(result)
            save_check(result, **kwargs)

            previous_status = endpoint["last_status"]
            with get_connection(**kwargs) as connection:
                connection.execute(
                    """
                    UPDATE endpoints
                    SET last_success = ?, last_status = ?, last_checked_at = ?
                    WHERE id = ?
                    """,
                    (
                        int(result.success),
                        result.status,
                        result.checked_at,
                        endpoint["id"],
                    ),
                )
                connection.commit()

            response_text = (
                f"{result.response_time_ms:.0f} ms"
                if result.response_time_ms is not None
                else "NONE"
            )
            print(
                f"MONITOR | {endpoint['url']} | {result.status} | "
                f"HTTP={result.status_code or 'NONE'} | "
                f"expected={endpoint['expected_status']} | "
                f"response={response_text}"
            )

            # First check only establishes a baseline; alert on transitions.
            if (
                bot is None
                or previous_status is None
                or previous_status == result.status
            ):
                continue
            try:
                await bot.send_message(
                    chat_id=endpoint["user_id"],
                    text=format_alert(previous_status, result, endpoint),
                )
            except Exception as exc:  # alert failure must not stop monitoring
                print(
                    f"ALERT ERROR | {endpoint['url']} | "
                    f"{type(exc).__name__}: {exc}"
                )
        except Exception as exc:  # failure isolation between endpoints
            print(
                f"MONITOR ERROR | {endpoint['url']} | "
                f"{type(exc).__name__}: {exc}"
            )
            continue
    return results


async def run_scheduler(
    bot,
    db_path: Optional[DbPath] = None,
    tick_seconds: float = 1.0,
) -> None:
    """Loop forever (until cancelled), checking due endpoints each tick."""
    while True:
        try:
            await monitor_all_endpoints(bot=bot, db_path=db_path)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # keep the loop alive across passes
            print(f"SCHEDULER ERROR | {type(exc).__name__}: {exc}")
        await asyncio.sleep(tick_seconds)
