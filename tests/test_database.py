"""SQLite persistence, endpoint lifecycle and CSV export tests."""

import csv
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from telegram_api_monitor.database import (  # noqa: E402
    add_endpoint,
    export_checks_csv,
    get_endpoints,
    get_recent_checks,
    initialize_database,
    remove_endpoint,
    save_check,
)
from telegram_api_monitor.monitor import CheckResult  # noqa: E402


def _result(status="UP", url="https://example.com"):
    return CheckResult(
        url=url,
        success=status == "UP",
        status_code=200 if status != "DOWN" else 503,
        response_time_ms=123.0,
        error=None if status == "UP" else "boom",
        checked_at="2026-12-11T20:00:00+00:00",
        status=status,
    )


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "monitor.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_and_read_history_with_state(self):
        save_check(_result("UP"), db_path=self.db)
        save_check(_result("DEGRADED"), db_path=self.db)
        checks = get_recent_checks("https://example.com", db_path=self.db)
        self.assertEqual([c["status"] for c in checks], ["DEGRADED", "UP"])

    def test_history_for_unknown_url_is_empty(self):
        self.assertEqual(
            get_recent_checks("https://nope.example", db_path=self.db), []
        )

    def test_add_readd_remove_reactivate(self):
        url = "https://example.com"
        self.assertTrue(add_endpoint(1, url, 60, 200, 1000, db_path=self.db))
        # Already active: settings update, returns False, no duplicate row.
        self.assertFalse(add_endpoint(1, url, 120, 201, 500, db_path=self.db))
        endpoints = get_endpoints(1, db_path=self.db)
        self.assertEqual(len(endpoints), 1)
        self.assertEqual(endpoints[0]["interval_seconds"], 120)
        self.assertEqual(endpoints[0]["expected_status"], 201)
        # Remove then re-add reactivates (regression: last_status column).
        self.assertTrue(remove_endpoint(1, url, db_path=self.db))
        self.assertEqual(get_endpoints(1, db_path=self.db), [])
        self.assertTrue(add_endpoint(1, url, db_path=self.db))
        self.assertFalse(remove_endpoint(1, "https://other.example",
                                          db_path=self.db))

    def test_endpoints_are_per_user(self):
        add_endpoint(1, "https://a.example", db_path=self.db)
        add_endpoint(2, "https://b.example", db_path=self.db)
        self.assertEqual(len(get_endpoints(1, db_path=self.db)), 1)
        self.assertEqual(len(get_endpoints(db_path=self.db)), 2)

    def test_csv_export(self):
        save_check(_result("UP"), db_path=self.db)
        save_check(_result("DOWN"), db_path=self.db)
        csv_path = Path(self.tmp.name) / "history.csv"
        self.assertEqual(export_checks_csv(csv_path, db_path=self.db), 2)
        with csv_path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual([r["status"] for r in rows], ["UP", "DOWN"])
        self.assertEqual(rows[0]["url"], "https://example.com")

    def test_migrates_legacy_database(self):
        # Schema from the original release (no status / last_status columns).
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                "CREATE TABLE checks (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " url TEXT NOT NULL, success INTEGER NOT NULL,"
                " status_code INTEGER, response_time_ms REAL, error TEXT,"
                " checked_at TEXT NOT NULL)"
            )
            conn.execute(
                "CREATE TABLE endpoints (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " user_id INTEGER NOT NULL, url TEXT NOT NULL,"
                " interval_seconds INTEGER NOT NULL DEFAULT 300,"
                " active INTEGER NOT NULL DEFAULT 1, last_success INTEGER,"
                " created_at TEXT NOT NULL, UNIQUE(user_id, url))"
            )
        initialize_database(self.db)
        save_check(_result("DEGRADED"), db_path=self.db)
        self.assertTrue(
            add_endpoint(1, "https://example.com", db_path=self.db)
        )
        self.assertEqual(
            get_recent_checks(db_path=self.db)[0]["status"], "DEGRADED"
        )


if __name__ == "__main__":
    unittest.main()
