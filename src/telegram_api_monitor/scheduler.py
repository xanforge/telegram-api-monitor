from datetime import datetime, timezone

from .database import get_connection, save_check
from .monitor import check_endpoint


async def monitor_all_endpoints(context) -> None:
    now = datetime.now(timezone.utc)

    with get_connection() as connection:
        columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(endpoints)"
            ).fetchall()
        }

        if "last_status" not in columns:
            connection.execute(
                """
                ALTER TABLE endpoints
                ADD COLUMN last_status TEXT
                """
            )
            connection.commit()

        endpoints = connection.execute(
            """
            SELECT
                id,
                user_id,
                url,
                interval_seconds,
                expected_status,
                max_response_time_ms,
                last_status,
                last_checked_at
            FROM endpoints
            WHERE active = 1
            """
        ).fetchall()

    for endpoint in endpoints:
        try:
            if endpoint["last_checked_at"]:
                last_checked = datetime.fromisoformat(
                    endpoint["last_checked_at"]
                )

                elapsed = (now - last_checked).total_seconds()

                if elapsed < endpoint["interval_seconds"]:
                    continue

            result = await check_endpoint(
                endpoint["url"],
                expected_status=endpoint["expected_status"],
                max_response_time_ms=endpoint["max_response_time_ms"],
            )

            save_check(result)

            previous_status = endpoint["last_status"]
            current_status = result.status

            with get_connection() as connection:
                connection.execute(
                    """
                    UPDATE endpoints
                    SET last_success = ?,
                        last_status = ?,
                        last_checked_at = ?
                    WHERE id = ?
                    """,
                    (
                        int(result.success),
                        current_status,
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
                f"MONITOR | {endpoint['url']} | "
                f"{current_status} | "
                f"HTTP={result.status_code or 'NONE'} | "
                f"expected={endpoint['expected_status']} | "
                f"response={response_text}"
            )

            if previous_status is None:
                continue

            if previous_status == current_status:
                continue

            try:
                if current_status == "DOWN":
                    await context.bot.send_message(
                        chat_id=endpoint["user_id"],
                        text=(
                            "🔴 API DOWN\n\n"
                            f"URL: {endpoint['url']}\n"
                            f"Expected: HTTP {endpoint['expected_status']}\n"
                            f"Received: "
                            f"{result.status_code or 'No response'}\n"
                            f"Error: {result.error or 'Unknown error'}\n"
                            f"Detected: {result.checked_at}"
                        ),
                    )

                elif current_status == "DEGRADED":
                    await context.bot.send_message(
                        chat_id=endpoint["user_id"],
                        text=(
                            "🟡 API DEGRADED\n\n"
                            f"URL: {endpoint['url']}\n"
                            f"HTTP status: {result.status_code}\n"
                            f"Response time: "
                            f"{result.response_time_ms:.0f} ms\n"
                            f"Maximum allowed: "
                            f"{endpoint['max_response_time_ms']:.0f} ms\n"
                            f"Detected: {result.checked_at}"
                        ),
                    )

                elif current_status == "UP":
                    if previous_status == "DOWN":
                        title = "🟢 API RECOVERED"
                    else:
                        title = "🟢 API PERFORMANCE RECOVERED"

                    await context.bot.send_message(
                        chat_id=endpoint["user_id"],
                        text=(
                            f"{title}\n\n"
                            f"URL: {endpoint['url']}\n"
                            f"HTTP status: {result.status_code}\n"
                            f"Response time: "
                            f"{result.response_time_ms:.0f} ms\n"
                            f"Recovered: {result.checked_at}"
                        ),
                    )

            except Exception as exc:
                print(
                    f"ALERT ERROR | {endpoint['url']} | "
                    f"{type(exc).__name__}: {exc}"
                )

        except Exception as exc:
            print(
                f"MONITOR ERROR | {endpoint['url']} | "
                f"{type(exc).__name__}: {exc}"
            )
            continue
