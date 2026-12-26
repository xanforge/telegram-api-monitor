"""HTTP endpoint checking.

The core checker uses only the standard library (``urllib``) so the demo,
tests and the zipapp run with no third-party packages. Network access goes
through an injectable ``fetch`` callable, which tests and the demo replace
with simulated responses.
"""

from __future__ import annotations

import asyncio
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Awaitable, Callable, Optional, Tuple

# fetch(url, timeout) -> (status_code, response_time_ms); raise OSError on
# connection-level failure.
Fetch = Callable[[str, float], Tuple[int, float]]
# sleep(seconds) -> awaitable; injectable so tests record delays instead of
# actually waiting.
Sleep = Callable[[float], Awaitable[None]]

# Cap on the pause between retries, however large the backoff grows.
MAX_RETRY_BACKOFF_SECONDS = 8.0

UP = "UP"
DEGRADED = "DEGRADED"
DOWN = "DOWN"


@dataclass(frozen=True)
class CheckResult:
    url: str
    success: bool
    status_code: Optional[int]
    response_time_ms: Optional[float]
    error: Optional[str]
    checked_at: str
    status: str = DOWN


def normalize_url(url: str) -> str:
    """Return the canonical form of an endpoint URL, or raise ValueError.

    Scheme and host are case-insensitive, so ``HTTP://EXAMPLE.com`` and
    ``http://example.com`` are the same endpoint and must not become two
    monitored rows (or a history lookup that finds nothing). The path is
    case-sensitive and is left alone.

    URLs with an embedded username/password are rejected outright: the URL
    is stored in SQLite, written to CSV exports and echoed in Telegram
    alerts, so a password pasted into it would be copied to all three.
    """
    cleaned = url.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        raise ValueError("URL must not contain spaces")
    parts = urllib.parse.urlsplit(cleaned)
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        raise ValueError("URL must start with http:// or https://")
    if parts.username or parts.password:
        raise ValueError(
            "URL must not contain an embedded username or password; "
            "it would be stored and shown in alerts"
        )
    host = parts.hostname
    if not host:
        raise ValueError("URL must include a host, e.g. https://example.com")
    try:
        port = parts.port
    except ValueError:
        raise ValueError("URL port must be a number between 0 and 65535")
    netloc = f"[{host}]" if ":" in host else host  # IPv6 literal
    # A default port names the same endpoint as no port, so keeping it
    # would let https://shop.example.com:443/health and
    # https://shop.example.com/health become two monitored rows that
    # double-check (and double-alert for) one service.
    if port is not None and port != (443 if scheme == "https" else 80):
        netloc = f"{netloc}:{port}"
    # The fragment is never sent to the server, and an empty path is
    # requested as "/", so neither distinguishes an endpoint either:
    # /health#top, /health and a bare host must canonicalise together.
    return urllib.parse.urlunsplit(
        (scheme, netloc, parts.path or "/", parts.query, "")
    )


def classify(
    status_code: Optional[int],
    response_time_ms: Optional[float],
    expected_status: int = 200,
    max_response_time_ms: Optional[float] = None,
) -> Tuple[str, Optional[str]]:
    """Return (state, error) for one completed HTTP response."""
    if status_code is None:
        return DOWN, "No response"
    if status_code != expected_status:
        return DOWN, f"Expected HTTP {expected_status}, received HTTP {status_code}"
    if (
        max_response_time_ms is not None
        and response_time_ms is not None
        and response_time_ms > max_response_time_ms
    ):
        return DEGRADED, (
            f"Response time {response_time_ms:.0f} ms exceeded maximum "
            f"{max_response_time_ms:.0f} ms"
        )
    return UP, None


def urllib_fetch(url: str, timeout: float) -> Tuple[int, float]:
    """Default transport. HTTP error statuses are responses, not failures."""
    request = urllib.request.Request(
        url, headers={"User-Agent": "telegram-api-monitor/1.0"}
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response.read(1024)
            status_code = response.status
    except urllib.error.HTTPError as exc:  # 4xx/5xx still proves reachability
        status_code = exc.code
    return status_code, (time.perf_counter() - started) * 1000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def check_endpoint(
    url: str,
    timeout: float = 10.0,
    expected_status: int = 200,
    max_response_time_ms: Optional[float] = None,
    retries: int = 3,
    fetch: Optional[Fetch] = None,
    retry_backoff_seconds: float = 0.5,
    sleep: Optional[Sleep] = None,
) -> CheckResult:
    """Check one endpoint, retrying only connection-level failures.

    Retries pause between attempts, doubling the wait each time (0.5s, 1s,
    2s, ... capped at ``MAX_RETRY_BACKOFF_SECONDS``). Firing all attempts
    back-to-back just fails three times inside the same one-second blip --
    a restarting server or a dropped connection -- and reports DOWN for an
    endpoint that would have answered a moment later. Pass
    ``retry_backoff_seconds=0`` to retry immediately.
    """
    url = normalize_url(url)
    if retries < 1:
        raise ValueError("retries must be at least 1")
    if retry_backoff_seconds < 0:
        raise ValueError("retry_backoff_seconds must not be negative")
    fetch = fetch or urllib_fetch
    sleep = sleep or asyncio.sleep
    last_error: Optional[BaseException] = None

    for attempt in range(retries):
        try:
            status_code, response_time_ms = await asyncio.to_thread(
                fetch, url, timeout
            )
        except (OSError, ValueError) as exc:  # URLError/timeout subclass OSError
            last_error = exc
            if attempt + 1 < retries and retry_backoff_seconds:
                delay = min(
                    retry_backoff_seconds * 2**attempt,
                    MAX_RETRY_BACKOFF_SECONDS,
                )
                await sleep(delay)
            continue
        status, error = classify(
            status_code, response_time_ms, expected_status, max_response_time_ms
        )
        return CheckResult(
            url=url,
            success=status == UP,
            status_code=status_code,
            response_time_ms=response_time_ms,
            error=error,
            checked_at=_now(),
            status=status,
        )

    return CheckResult(
        url=url,
        success=False,
        status_code=None,
        response_time_ms=None,
        error=f"Failed after {retries} attempts: {last_error}",
        checked_at=_now(),
        status=DOWN,
    )
