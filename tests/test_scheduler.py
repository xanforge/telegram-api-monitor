"""Scheduler due-logic, transition alerts and failure isolation tests."""

import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from telegram_api_monitor.database import add_endpoint, get_recent_checks  # noqa: E402
from telegram_api_monitor.scheduler import (  # noqa: E402
    is_due,
    monitor_all_endpoints,
)

NOW = datetime(2026, 12, 11, 20, 0, tzinfo=timezone.utc)


class FakeBot:
    def __init__(self):
        self.messages = []

    async def send_message(self, chat_id, text):
        self.messages.append((chat_id, text))


class IsDueTests(unittest.TestCase):
    def test_never_checked_is_due(self):
        self.assertTrue(is_due(None, 60, NOW))

    def test_within_interval_not_due(self):
        last = (NOW - timedelta(seconds=30)).isoformat()
        self.assertFalse(is_due(last, 60, NOW))

    def test_after_interval_due(self):
        last = (NOW - timedelta(seconds=61)).isoformat()
        self.assertTrue(is_due(last, 60, NOW))

    def test_garbage_timestamp_is_due(self):
        self.assertTrue(is_due("not-a-date", 60, NOW))


class MonitorAllTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "monitor.db"
        self.bot = FakeBot()

    def tearDown(self):
        self.tmp.cleanup()

    async def test_first_check_no_alert_then_transition_alerts(self):
        add_endpoint(7, "https://api.example", 60, 200, 1000, db_path=self.db)
        state = {"outcome": (200, 100.0)}

        def fetch(url, timeout):
            return state["outcome"]

        await monitor_all_endpoints(
            bot=self.bot, db_path=self.db, fetch=fetch, force=True)
        self.assertEqual(self.bot.messages, [])  # baseline only

        state["outcome"] = (503, 50.0)
        await monitor_all_endpoints(
            bot=self.bot, db_path=self.db, fetch=fetch, force=True)
        self.assertEqual(len(self.bot.messages), 1)
        chat_id, text = self.bot.messages[0]
        self.assertEqual(chat_id, 7)
        self.assertIn("API DOWN", text)

        # Same state again: no repeat alert.
        await monitor_all_endpoints(
            bot=self.bot, db_path=self.db, fetch=fetch, force=True)
        self.assertEqual(len(self.bot.messages), 1)

        state["outcome"] = (200, 90.0)
        await monitor_all_endpoints(
            bot=self.bot, db_path=self.db, fetch=fetch, force=True)
        self.assertEqual(len(self.bot.messages), 2)
        self.assertIn("RECOVERED", self.bot.messages[1][1])
        self.assertEqual(len(get_recent_checks(db_path=self.db)), 4)

    async def test_degraded_transition_alert(self):
        add_endpoint(7, "https://slow.example", 60, 200, 1000, db_path=self.db)
        outcomes = iter([(200, 100.0), (200, 5000.0)])
        fetch = lambda url, timeout: next(outcomes)  # noqa: E731
        await monitor_all_endpoints(
            bot=self.bot, db_path=self.db, fetch=fetch, force=True)
        await monitor_all_endpoints(
            bot=self.bot, db_path=self.db, fetch=fetch, force=True)
        self.assertEqual(len(self.bot.messages), 1)
        self.assertIn("DEGRADED", self.bot.messages[0][1])

    async def test_not_due_endpoints_skipped(self):
        add_endpoint(7, "https://api.example", 3600, 200, None, db_path=self.db)
        fetch = lambda url, timeout: (200, 10.0)  # noqa: E731
        first = await monitor_all_endpoints(
            bot=self.bot, db_path=self.db, fetch=fetch)
        second = await monitor_all_endpoints(
            bot=self.bot, db_path=self.db, fetch=fetch)
        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])

    async def test_one_bad_endpoint_does_not_block_others(self):
        add_endpoint(7, "https://bad.example", 60, 200, None, db_path=self.db)
        add_endpoint(7, "https://good.example", 60, 200, None, db_path=self.db)

        async def flaky_check(url, expected_status=200,
                              max_response_time_ms=None):
            if "bad" in url:
                raise RuntimeError("unexpected explosion")
            from telegram_api_monitor.monitor import check_endpoint
            return await check_endpoint(
                url, fetch=lambda u, t: (200, 10.0))

        results = await monitor_all_endpoints(
            bot=self.bot, db_path=self.db, check_fn=flaky_check, force=True)
        self.assertEqual([r.url for r in results], ["https://good.example/"])


if __name__ == "__main__":
    unittest.main()
