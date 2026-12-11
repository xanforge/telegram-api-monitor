"""Token-free simulated demo.

Runs the real scheduler, database and alert formatting against simulated
endpoint responses — no Telegram token, no network, no third-party packages.
Everything printed is labelled SIMULATION; nothing here is a real client,
real endpoint or real alert delivery.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Dict, List, Tuple, Union

from .database import (
    add_endpoint,
    export_checks_csv,
    get_recent_checks,
    initialize_database,
)
from .scheduler import monitor_all_endpoints

DEMO_USER_ID = 1001

# url -> list of (status_code, response_time_ms) per round; Exception = outage
_SCENARIOS: Dict[str, List[object]] = {
    "https://api.example.com/health": [(200, 120.0), (200, 135.0)],
    "https://shop.example.com/checkout": [(200, 2400.0), (200, 180.0)],
    "https://payments.example.com/status": [(200, 210.0), (503, 90.0)],
    "https://legacy.example.com/ping": [ConnectionError("simulated outage")] * 2,
}


class _SimulatedFetch:
    """Deterministic fake transport: round 1 baseline, round 2 transitions."""

    def __init__(self) -> None:
        self.round = 0

    def __call__(self, url: str, timeout: float) -> Tuple[int, float]:
        outcome = _SCENARIOS[url][min(self.round, 1)]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome  # type: ignore[return-value]


class _FakeBot:
    """Collects alerts instead of sending them to Telegram."""

    def __init__(self) -> None:
        self.messages: List[Tuple[int, str]] = []

    async def send_message(self, chat_id: int, text: str) -> None:
        self.messages.append((chat_id, text))


async def _run(output_dir: Path) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    db_path = output_dir / "demo-monitor.db"
    csv_path = output_dir / "demo-history.csv"
    if db_path.exists():
        db_path.unlink()  # demo always starts from a clean simulated history
    initialize_database(db_path)

    for url in _SCENARIOS:
        add_endpoint(
            DEMO_USER_ID, url,
            interval_seconds=60, expected_status=200,
            max_response_time_ms=1000, db_path=db_path,
        )

    fetch = _SimulatedFetch()
    bot = _FakeBot()

    print("=== SIMULATION DEMO — no token, no network, no real alerts ===")
    print("Round 1: baseline checks (first check never alerts)")
    fetch.round = 0
    await monitor_all_endpoints(bot=bot, db_path=db_path, fetch=fetch, force=True)

    print("\nRound 2: one endpoint recovers, one goes DOWN")
    fetch.round = 1
    await monitor_all_endpoints(bot=bot, db_path=db_path, fetch=fetch, force=True)

    print(f"\n--- Simulated Telegram alerts ({len(bot.messages)}) ---")
    for chat_id, text in bot.messages:
        print(f"[to chat {chat_id}]\n{text}\n")

    rows = export_checks_csv(csv_path, db_path=db_path)
    history = get_recent_checks(limit=50, db_path=db_path)
    states = sorted({row["status"] for row in history})
    print("--- History ---")
    print(f"SQLite: {db_path} ({len(history)} checks, states seen: "
          f"{', '.join(states)})")
    print(f"CSV export: {csv_path} ({rows} rows)")
    print("Demo complete. Live mode needs a real TELEGRAM_BOT_TOKEN "
          "(see README).")
    return {
        "db_path": db_path,
        "csv_path": csv_path,
        "checks": len(history),
        "csv_rows": rows,
        "alerts": bot.messages,
        "states": states,
    }


def run_demo(output_dir: Union[str, Path] = "data/demo") -> dict:
    return asyncio.run(_run(Path(output_dir)))
