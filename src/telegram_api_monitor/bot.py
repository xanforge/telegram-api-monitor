from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
from telegram.request import HTTPXRequest

from .config import load_settings
from .service import monitor_endpoint
from .scheduler import monitor_all_endpoints
from .database import get_connection, get_recent_checks, add_endpoint, get_endpoints, remove_endpoint


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message is None:
        return

    await update.message.reply_text(
        "API Monitor is online.\n\n"
        "Use /check <URL> to check an API endpoint.\n"
        "Use /help to see available commands."
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message is None:
        return

    await update.message.reply_text(
        "Available commands:\n"
        "/start - Start the bot\n"
        "/help - Show this help message\n"
        "/check <URL> - Check an API endpoint\n"
        "/history <URL> - Show recent monitoring history"
    )


async def check_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message is None:
        return

    if not context.args:
        await update.message.reply_text(
            "Usage:\n/check https://example.com"
        )
        return

    url = context.args[0]

    if not url.startswith(("http://", "https://")):
        await update.message.reply_text(
            "Please provide a valid HTTP or HTTPS URL."
        )
        return

    await update.message.reply_text("Checking endpoint...")

    result = await monitor_endpoint(url)

    if result.success:
        status = "🟢 UP"
        details = (
            f"Status: {result.status_code}\n"
            f"Response time: {result.response_time_ms:.0f} ms"
        )
    else:
        status = "🔴 DOWN"
        details = (
            f"Status: {result.status_code or "No response"}\n"
            f"Error: {result.error or "Unknown error"}"
        )

    await update.message.reply_text(
        f"API Status\n\n"
        f"{status}\n"
        f"URL: {result.url}\n"
        f"{details}\n"
        f"Checked: {result.checked_at}"
    )



async def history_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    if update.message is None:
        return

    if not context.args:
        await update.message.reply_text(
            "Usage:\n/history https://example.com"
        )
        return

    url = context.args[0]
    checks = get_recent_checks(url, limit=10)

    if not checks:
        await update.message.reply_text(
            f"No monitoring history found for:\n{url}"
        )
        return

    lines = [
        "API History",
        "",
        f"URL: {url}",
        f"Showing {len(checks)} recent checks:",
        "",
    ]

    for check in checks:
        status = "UP" if check["success"] else "DOWN"
        status_code = check["status_code"] or "N/A"
        response_time = (
            f'{check["response_time_ms"]:.0f} ms'
            if check["response_time_ms"] is not None
            else "N/A"
        )

        lines.append(
            f'{status} | {status_code} | {response_time}'
        )
        lines.append(f'  {check["checked_at"]}')

    await update.message.reply_text("\n".join(lines))


async def add_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    if update.message is None:
        return

    if not context.args:
        await update.message.reply_text(
            "Usage:\n"
            "/add https://example.com "
            "[interval_seconds] [expected_status] "
            "[max_response_time_ms]\n\n"
            "Examples:\n"
            "/add https://example.com\n"
            "/add https://example.com 60\n"
            "/add https://example.com 60 200\n"
            "/add https://example.com 60 200 1000"
        )
        return

    url = context.args[0]

    if not url.startswith(("http://", "https://")):
        await update.message.reply_text(
            "Please provide a valid HTTP or HTTPS URL."
        )
        return

    interval = 300

    if len(context.args) > 1:
        try:
            interval = int(context.args[1])
        except ValueError:
            await update.message.reply_text(
                "Interval must be a whole number of seconds."
            )
            return

    if interval < 30:
        await update.message.reply_text(
            "Minimum monitoring interval is 30 seconds."
        )
        return

    if interval > 86400:
        await update.message.reply_text(
            "Maximum monitoring interval is 24 hours."
        )
        return

    expected_status = 200

    if len(context.args) > 2:
        try:
            expected_status = int(context.args[2])
        except ValueError:
            await update.message.reply_text(
                "Expected status must be a whole number, "
                "for example 200 or 404."
            )
            return

    if expected_status < 100 or expected_status > 599:
        await update.message.reply_text(
            "Expected HTTP status must be between 100 and 599."
        )
        return

    max_response_time_ms = None

    if len(context.args) > 3:
        try:
            max_response_time_ms = float(context.args[3])
        except ValueError:
            await update.message.reply_text(
                "Maximum response time must be a number "
                "in milliseconds, for example 1000."
            )
            return

        if max_response_time_ms <= 0:
            await update.message.reply_text(
                "Maximum response time must be greater than 0 ms."
            )
            return

    user_id = update.effective_user.id if update.effective_user else None

    if user_id is None:
        return

    added = add_endpoint(
        user_id,
        url,
        interval,
        expected_status,
        max_response_time_ms,
    )

    if added:
        threshold_text = (
            f"{max_response_time_ms:.0f} ms"
            if max_response_time_ms is not None
            else "Not configured"
        )

        await update.message.reply_text(
            f"✅ Endpoint added.\n\n"
            f"URL: {url}\n"
            f"Check interval: {interval} seconds\n"
            f"Expected status: HTTP {expected_status}\n"
            f"Max response time: {threshold_text}"
        )
    else:
        await update.message.reply_text(
            f"ℹ️ This endpoint is already being monitored.\n\n{url}"
        )


async def list_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    if update.message is None:
        return

    user_id = update.effective_user.id if update.effective_user else None

    if user_id is None:
        return

    endpoints = get_endpoints(user_id)

    if not endpoints:
        await update.message.reply_text(
            "You are not monitoring any endpoints."
        )
        return

    lines = ["📡 Monitored endpoints:\n"]

    for index, endpoint in enumerate(endpoints, start=1):
        threshold = endpoint["max_response_time_ms"]

        threshold_text = (
            f"{threshold:.0f} ms"
            if threshold is not None
            else "Not configured"
        )

        lines.append(
            f"{index}. {endpoint['url']}\n"
            f"   Interval: {endpoint['interval_seconds']} seconds\n"
            f"   Expected status: HTTP "
            f"{endpoint['expected_status']}\n"
            f"   Max response time: {threshold_text}"
        )

    await update.message.reply_text("\n\n".join(lines))


async def remove_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    if update.message is None:
        return

    if not context.args:
        await update.message.reply_text(
            "Usage:\n/remove https://example.com"
        )
        return

    url = context.args[0]

    if not url.startswith(("http://", "https://")):
        await update.message.reply_text(
            "Please provide a valid HTTP or HTTPS URL."
        )
        return

    user_id = update.effective_user.id if update.effective_user else None

    if user_id is None:
        return

    removed = remove_endpoint(user_id, url)

    if removed:
        await update.message.reply_text(
            f"🛑 Monitoring stopped.\n\nURL: {url}"
        )
    else:
        await update.message.reply_text(
            f"ℹ️ This endpoint is not currently being monitored.\n\n{url}"
        )

async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id

    with get_connection() as connection:
        endpoints = connection.execute(
            """
            SELECT url, interval_seconds, expected_status,
                   max_response_time_ms, last_status, last_checked_at
            FROM endpoints
            WHERE user_id = ? AND active = 1
            ORDER BY id
            """,
            (user_id,),
        ).fetchall()

    if not endpoints:
        await update.message.reply_text("📊 No active endpoints.")
        return

    lines = ["📊 MONITOR STATUS\n"]

    for i, endpoint in enumerate(endpoints, 1):
        status = endpoint["last_status"] or "PENDING"
        icon = {"UP": "🟢", "DEGRADED": "🟡", "DOWN": "🔴"}.get(status, "⚪")

        threshold = endpoint["max_response_time_ms"]
        threshold_text = f"{threshold:.0f} ms" if threshold is not None else "Not configured"

        lines.append(
            f"{i}. {icon} {status}\n"
            f"   URL: {endpoint['url']}\n"
            f"   Interval: {endpoint['interval_seconds']}s\n"
            f"   Expected: HTTP {endpoint['expected_status']}\n"
            f"   Max response: {threshold_text}\n"
            f"   Last checked: {endpoint['last_checked_at'] or 'Not checked'}\n"
        )

    await update.message.reply_text("\n".join(lines))


def build_application() -> Application:
    settings = load_settings()

    request = HTTPXRequest(
        connection_pool_size=8,
        connect_timeout=30.0,
        read_timeout=30.0,
        write_timeout=30.0,
        pool_timeout=30.0,
    )

    application = (
        Application.builder()
        .token(settings.telegram_bot_token)
        .request(request)
        .build()
    )

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("check", check_command))
    application.add_handler(CommandHandler("history", history_command))
    application.add_handler(CommandHandler("add", add_command))
    application.add_handler(CommandHandler("list", list_command))
    application.add_handler(CommandHandler("remove", remove_command))
    application.add_handler(CommandHandler("status", status_command))

    application.job_queue.run_repeating(
        monitor_all_endpoints,
        interval=1,
        first=10,
        name="endpoint_monitor",
    )
    application.add_handler(CommandHandler("add", add_command))
    application.add_handler(CommandHandler("list", list_command))
    application.add_handler(CommandHandler("remove", remove_command))

    application.job_queue.run_repeating(
        monitor_all_endpoints,
        interval=1,
        first=10,
        name="endpoint_monitor",
    )

    return application


def main() -> None:
    application = build_application()
    print("API Monitor bot is starting...")
    application.run_polling()


if __name__ == "__main__":
    main()