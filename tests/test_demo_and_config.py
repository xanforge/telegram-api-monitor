"""Demo (simulated, token-free), config and CLI tests."""

import contextlib
import csv
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from telegram_api_monitor.cli import main as cli_main  # noqa: E402
from telegram_api_monitor.config import load_settings  # noqa: E402
from telegram_api_monitor.demo import run_demo  # noqa: E402


class DemoTests(unittest.TestCase):
    def test_demo_covers_all_states_and_writes_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                summary = run_demo(Path(tmp) / "demo")
            self.assertEqual(summary["states"], ["DEGRADED", "DOWN", "UP"])
            self.assertEqual(summary["checks"], 8)  # 4 endpoints x 2 rounds
            self.assertEqual(summary["csv_rows"], 8)
            self.assertTrue(summary["db_path"].exists())
            # Recovery + DOWN transitions alert; baseline round does not.
            self.assertEqual(len(summary["alerts"]), 2)
            texts = [text for _chat, text in summary["alerts"]]
            self.assertTrue(any("RECOVERED" in t for t in texts))
            self.assertTrue(any("API DOWN" in t for t in texts))
            self.assertIn("SIMULATION", out.getvalue())
            with summary["csv_path"].open(newline="", encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 8)

    def test_demo_is_repeatable(self):
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(io.StringIO()):
                run_demo(Path(tmp))
                summary = run_demo(Path(tmp))
            self.assertEqual(summary["checks"], 8)  # clean slate each run


class ConfigTests(unittest.TestCase):
    def test_missing_token_raises_clear_error(self):
        with self.assertRaises(ValueError) as ctx:
            load_settings({})
        self.assertIn("TELEGRAM_BOT_TOKEN", str(ctx.exception))
        self.assertIn("--demo", str(ctx.exception))

    def test_token_and_db_path_from_env(self):
        settings = load_settings(
            {"TELEGRAM_BOT_TOKEN": "  abc:123  ", "DATABASE_PATH": "x/y.db"}
        )
        self.assertEqual(settings.telegram_bot_token, "abc:123")
        self.assertEqual(str(settings.database_path), "x/y.db")


class CliTests(unittest.TestCase):
    def test_cli_demo(self):
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(io.StringIO()):
                code = cli_main(["--demo", "--demo-dir", tmp])
            self.assertEqual(code, 0)
            self.assertTrue((Path(tmp) / "demo-history.csv").exists())

    def test_cli_history_empty_db(self):
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                code = cli_main(["--history", "--db", str(Path(tmp) / "m.db")])
            self.assertEqual(code, 0)
            self.assertIn("No check history", out.getvalue())

    def test_cli_check_rejects_bad_url(self):
        with contextlib.redirect_stderr(io.StringIO()):
            code = cli_main(["--check", "ftp://example.com"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
