"""Live Telegram bot handlers.

``python-telegram-bot`` is imported lazily inside :func:`build_application`
so the demo, CLI checks, tests and zipapp work without it installed.
Background monitoring uses the stdlib asyncio scheduler in
``scheduler.py`` (started via ``post_init``), not APScheduler/JobQueue.
"""

from __future__ import annotations

import asyncio
from typing import Any, Optional

from .config import Settings, load_settings
from .database import (
    add_endpoint,
    get_endpoints,
    get_recent_checks,
    initialize_database,
    remove_endpoint,
)
from .monitor import normalize_url
from .scheduler import run_scheduler
from .service import monitor_endpoint

_ICONS = {"UP": "🟢", "DEGRADED": "🟡", "DOWN": "🔴"}
_settings: Optional[Settings] = None


def _db_path():
    return _settings.database_path if _settings else None


def _db_kwargs() -> dict:
    path = _db_path()
    return {} if path is None else {"db_path": path}


async def start(update: Any, context: Any) -> None:
    if update.message is None:
        return
    await update.message.reply_text(
        "API Monitor is online.\n\n"
        "Use /check <URL> to check an API endpoint.\n"
        "Use /help to see available commands."
    )


async def help_command(update: Any, context: Any) -> None:
    if update.message is None:
        return
    await update.message.reply_text(
        "Available commands:\n"
        "/start - Start the bot\n"
        "/help - Show this help message\n"
        "/check <URL> - Check an endpoint now\n"
        "/add <URL> [interval_s] [expected_status] [max_ms] - Monitor it\n"
        "/list - List monitored endpoints\n"
        "/status - Current state of each endpoint\n"
        "/history <URL> - Recent check history\n"
        "/remove <URL> - Stop monitoring an endpoint"
    )


def _normalized_url(url: str) -> Optional[str]:
    """Canonical endpoint URL, or None if it is not monitorable.

    Storing the canonical form means /add HTTP://EXAMPLE.com and
    /remove http://example.com refer to the same endpoint, and a URL
    with an embedded password is refused instead of saved and echoed
    back in alerts.
    """
    try:
        return normalize_url(url)
    except ValueError:
        return None


_INVALID_URL = (
    "Please provide a valid HTTP or HTTPS URL, without an embedded "
    "username or password."
)


async def check_command(update: Any, context: Any) -> None:
    if update.message is None:
        return
    if not context.args:
        await update.message.reply_text("Usage:\n/check https://example.com")
        return
    url = _normalized_url(context.args[0])
    if url is None:
        await update.message.reply_text(_INVALID_URL)
        return
    await update.message.reply_text("Checking endpoint...")
    result = await monitor_endpoint(url, **_db_kwargs())
    icon = _ICONS.get(result.status, "⚪")
    response = (
        f"{result.response_time_ms:.0f} ms"
        if result.response_time_ms is not None else "n/a"
    )
    lines = [
        "API Status",
        "",
        f"{icon} {result.status}",
        f"URL: {result.url}",
        f"Status: {result.status_code or 'No response'}",
        f"Response time: {response}",
    ]
    if result.error:
        lines.append(f"Error: {result.error}")
    lines.append(f"Checked: {result.checked_at}")
    await update.message.reply_text("\n".join(lines))


async def history_command(update: Any, context: Any) -> None:
    if update.message is None:
        return
    if not context.args:
        await update.message.reply_text("Usage:\n/history https://example.com")
        return
    url = _normalized_url(context.args[0]) or context.args[0]
    checks = get_recent_checks(url, limit=10, **_db_kwargs())
    if not checks:
        await update.message.reply_text(f"No monitoring history found for:\n{url}")
        return
    lines = ["API History", "", f"URL: {url}",
             f"Showing {len(checks)} recent checks:", ""]
    for check in checks:
        response = (
            f"{check['response_time_ms']:.0f} ms"
            if check["response_time_ms"] is not None else "N/A"
        )
        lines.append(
            f"{check['status']} | {check['status_code'] or 'N/A'} | {response}"
        )
        lines.append(f"  {check['checked_at']}")
    await update.message.reply_text("\n".join(lines))


async def add_command(update: Any, context: Any) -> None:
    if update.message is None:
        return
    if not context.args:
        await update.message.reply_text(
            "Usage:\n/add https://example.com [interval_seconds] "
            "[expected_status] [max_response_time_ms]\n\n"
            "Examples:\n/add https://example.com\n"
            "/add https://example.com 60\n"
            "/add https://example.com 60 200\n"
            "/add https://example.com 60 200 1000"
        )
        return
    url = _normalized_url(context.args[0])
    if url is None:
        await update.message.reply_text(_INVALID_URL)
        return

    try:
        interval = int(context.args[1]) if len(context.args) > 1 else 300
        expected_status = int(context.args[2]) if len(context.args) > 2 else 200
        max_response_time_ms = (
            float(context.args[3]) if len(context.args) > 3 else None
        )
    except ValueError:
        await update.message.reply_text(
            "Interval and expected status must be whole numbers; "
            "max response time must be a number of milliseconds."
        )
        return
    if not 30 <= interval <= 86400:
        await update.message.reply_text(
            "Monitoring interval must be between 30 seconds and 24 hours."
        )
        return
    if not 100 <= expected_status <= 599:
        await update.message.reply_text(
            "Expected HTTP status must be between 100 and 599."
        )
        return
    if max_response_time_ms is not None and max_response_time_ms <= 0:
        await update.message.reply_text(
            "Maximum response time must be greater than 0 ms."
        )
        return

    user_id = update.effective_user.id if update.effective_user else None
    if user_id is None:
        return
    added = add_endpoint(
        user_id, url, interval, expected_status, max_response_time_ms,
        **_db_kwargs(),
    )
    threshold = (
        f"{max_response_time_ms:.0f} ms"
        if max_response_time_ms is not None else "Not configured"
    )
    heading = (
        "✅ Endpoint added."
        if added
        else "ℹ️ Already monitored — settings updated."
    )
    await update.message.reply_text(
        f"{heading}\n\nURL: {url}\nCheck interval: {interval} seconds\n"
        f"Expected status: HTTP {expected_status}\n"
        f"Max response time: {threshold}"
    )


async def list_command(update: Any, context: Any) -> None:
    if update.message is None:
        return
    user_id = update.effective_user.id if update.effective_user else None
    if user_id is None:
        return
    endpoints = get_endpoints(user_id, **_db_kwargs())
    if not endpoints:
        await update.message.reply_text("You are not monitoring any endpoints.")
        return
    lines = ["📡 Monitored endpoints:\n"]
    for index, endpoint in enumerate(endpoints, start=1):
        threshold = endpoint["max_response_time_ms"]
        threshold_text = (
            f"{threshold:.0f} ms" if threshold is not None else "Not configured"
        )
        lines.append(
            f"{index}. {endpoint['url']}\n"
            f"   Interval: {endpoint['interval_seconds']} seconds\n"
            f"   Expected status: HTTP {endpoint['expected_status']}\n"
            f"   Max response time: {threshold_text}"
        )
    await update.message.reply_text("\n\n".join(lines))


async def remove_command(update: Any, context: Any) -> None:
    if update.message is None:
        return
    if not context.args:
        await update.message.reply_text("Usage:\n/remove https://example.com")
        return
    url = _normalized_url(context.args[0])
    if url is None:
        await update.message.reply_text(_INVALID_URL)
        return
    user_id = update.effective_user.id if update.effective_user else None
    if user_id is None:
        return
    if remove_endpoint(user_id, url, **_db_kwargs()):
        await update.message.reply_text(f"🛑 Monitoring stopped.\n\nURL: {url}")
    else:
        await update.message.reply_text(
            f"ℹ️ This endpoint is not currently being monitored.\n\n{url}"
        )


async def status_command(update: Any, context: Any) -> None:
    if update.message is None:
        return
    user_id = update.effective_user.id if update.effective_user else None
    if user_id is None:
        return
    endpoints = get_endpoints(user_id, **_db_kwargs())
    if not endpoints:
        await update.message.reply_text("📊 No active endpoints.")
        return
    lines = ["📊 MONITOR STATUS\n"]
    for index, endpoint in enumerate(endpoints, start=1):
        status = endpoint["last_status"] or "PENDING"
        icon = _ICONS.get(status, "⚪")
        threshold = endpoint["max_response_time_ms"]
        threshold_text = (
            f"{threshold:.0f} ms" if threshold is not None else "Not configured"
        )
        lines.append(
            f"{index}. {icon} {status}\n"
            f"   URL: {endpoint['url']}\n"
            f"   Interval: {endpoint['interval_seconds']}s\n"
            f"   Expected: HTTP {endpoint['expected_status']}\n"
            f"   Max response: {threshold_text}\n"
            f"   Last checked: {endpoint['last_checked_at'] or 'Not checked'}\n"
        )
    await update.message.reply_text("\n".join(lines))


def build_application(settings: Optional[Settings] = None):
    """Build the python-telegram-bot application (live mode only)."""
    global _settings
    try:
        from telegram.ext import Application, CommandHandler
        from telegram.request import HTTPXRequest
    except ImportError as exc:
        raise RuntimeError(
            "python-telegram-bot is not installed. Run "
            "`pip install -r requirements.txt` for live mode, or use "
            "`--demo` which needs no dependencies."
        ) from exc

    _settings = settings or load_settings()
    initialize_database(_settings.database_path)

    request = HTTPXRequest(
        connection_pool_size=8,
        connect_timeout=30.0,
        read_timeout=30.0,
        write_timeout=30.0,
        pool_timeout=30.0,
    )

    async def _post_init(application) -> None:
        application.bot_data["scheduler_task"] = asyncio.create_task(
            run_scheduler(application.bot, db_path=_settings.database_path)
        )

    async def _post_shutdown(application) -> None:
        task = application.bot_data.get("scheduler_task")
        if task is not None:
            task.cancel()

    application = (
        Application.builder()
        .token(_settings.telegram_bot_token)
        .request(request)
        .post_init(_post_init)
        .post_shutdown(_post_shutdown)
        .build()
    )
    for name, handler in [
        ("start", start),
        ("help", help_command),
        ("check", check_command),
        ("history", history_command),
        ("add", add_command),
        ("list", list_command),
        ("remove", remove_command),
        ("status", status_command),
    ]:
        application.add_handler(CommandHandler(name, handler))
    return application


def main() -> None:
    application = build_application()
    print("API Monitor bot is starting...")
    application.run_polling()


if __name__ == "__main__":
    main()
