"""Command-line entry point.

    python -m telegram_api_monitor --demo           # simulated, no token
    python -m telegram_api_monitor --check URL      # one real check + record
    python -m telegram_api_monitor --history [URL]  # recent SQLite history
    python -m telegram_api_monitor --export-csv F   # dump history to CSV
    python -m telegram_api_monitor                  # live Telegram bot
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Optional, Sequence

from .database import DEFAULT_DB_PATH, export_checks_csv, get_recent_checks
from .demo import run_demo
from .service import monitor_endpoint

_ICONS = {"UP": "🟢", "DEGRADED": "🟡", "DOWN": "🔴"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="telegram-api-monitor",
        description="Monitor HTTP/API endpoints and alert via Telegram.",
    )
    parser.add_argument("--demo", action="store_true",
                        help="run the simulated demo (no token or network)")
    parser.add_argument("--demo-dir", default="data/demo",
                        help="where demo SQLite/CSV files are written")
    parser.add_argument("--check", metavar="URL",
                        help="check one endpoint now and record the result")
    parser.add_argument("--expected-status", type=int, default=200)
    parser.add_argument("--max-response-ms", type=float, default=None)
    parser.add_argument("--history", nargs="?", const="", metavar="URL",
                        help="show recent checks (optionally for one URL)")
    parser.add_argument("--export-csv", metavar="FILE",
                        help="export full check history to a CSV file")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH),
                        help="SQLite database path")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)

    if args.demo:
        run_demo(Path(args.demo_dir))
        return 0

    if args.check:
        try:
            result = asyncio.run(
                monitor_endpoint(
                    args.check,
                    db_path=args.db,
                    expected_status=args.expected_status,
                    max_response_time_ms=args.max_response_ms,
                )
            )
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        icon = _ICONS.get(result.status, "⚪")
        response = (
            f"{result.response_time_ms:.0f} ms"
            if result.response_time_ms is not None else "n/a"
        )
        print(f"{icon} {result.status} | {result.url} | "
              f"HTTP={result.status_code or 'NONE'} | response={response}")
        if result.error:
            print(f"   {result.error}")
        return 0 if result.status == "UP" else 1

    if args.history is not None:
        checks = get_recent_checks(args.history or None, limit=20, db_path=args.db)
        if not checks:
            print("No check history recorded yet. Try --demo or --check URL.")
            return 0
        for check in checks:
            icon = _ICONS.get(check["status"], "⚪")
            response = (
                f"{check['response_time_ms']:.0f} ms"
                if check["response_time_ms"] is not None else "n/a"
            )
            print(f"{icon} {check['status']:<8} {check['url']} | "
                  f"HTTP={check['status_code'] or 'NONE'} | {response} | "
                  f"{check['checked_at']}")
        return 0

    if args.export_csv:
        rows = export_checks_csv(args.export_csv, db_path=args.db)
        print(f"Exported {rows} checks to {args.export_csv}")
        return 0

    # Live bot (needs TELEGRAM_BOT_TOKEN + python-telegram-bot installed).
    from .bot import main as bot_main

    try:
        bot_main()
    except (ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
