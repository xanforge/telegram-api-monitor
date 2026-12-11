"""Monitor/classify tests with mocked network (no real requests)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from telegram_api_monitor.monitor import check_endpoint, classify  # noqa: E402


class ClassifyTests(unittest.TestCase):
    def test_up(self):
        self.assertEqual(classify(200, 120, 200, 1000), ("UP", None))

    def test_degraded_when_slow(self):
        status, error = classify(200, 2400, 200, 1000)
        self.assertEqual(status, "DEGRADED")
        self.assertIn("exceeded", error)

    def test_down_on_wrong_status(self):
        status, error = classify(503, 90, 200, 1000)
        self.assertEqual(status, "DOWN")
        self.assertIn("503", error)

    def test_no_threshold_means_never_degraded(self):
        self.assertEqual(classify(200, 99999, 200, None)[0], "UP")

    def test_expected_non_200(self):
        self.assertEqual(classify(404, 50, 404, None)[0], "UP")


class CheckEndpointTests(unittest.IsolatedAsyncioTestCase):
    async def test_up_via_mocked_fetch(self):
        result = await check_endpoint(
            "https://example.com", fetch=lambda url, timeout: (200, 42.0)
        )
        self.assertEqual(result.status, "UP")
        self.assertTrue(result.success)
        self.assertEqual(result.status_code, 200)

    async def test_degraded_via_mocked_fetch(self):
        result = await check_endpoint(
            "https://example.com", max_response_time_ms=100,
            fetch=lambda url, timeout: (200, 900.0),
        )
        self.assertEqual(result.status, "DEGRADED")
        self.assertFalse(result.success)

    async def test_http_error_status_is_down_without_retry(self):
        calls = []

        def fetch(url, timeout):
            calls.append(url)
            return 500, 30.0

        result = await check_endpoint("https://example.com", fetch=fetch)
        self.assertEqual(result.status, "DOWN")
        self.assertEqual(result.status_code, 500)
        self.assertEqual(len(calls), 1)

    async def test_connection_failure_retries_then_down(self):
        calls = []

        def fetch(url, timeout):
            calls.append(url)
            raise ConnectionError("refused")

        result = await check_endpoint(
            "https://example.com", retries=3, fetch=fetch
        )
        self.assertEqual(result.status, "DOWN")
        self.assertIsNone(result.status_code)
        self.assertEqual(len(calls), 3)
        self.assertIn("3 attempts", result.error)

    async def test_recovers_within_retries(self):
        attempts = {"n": 0}

        def fetch(url, timeout):
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise TimeoutError("slow")
            return 200, 80.0

        result = await check_endpoint("https://example.com", fetch=fetch)
        self.assertEqual(result.status, "UP")

    async def test_invalid_url_rejected(self):
        with self.assertRaises(ValueError):
            await check_endpoint("ftp://example.com")

    async def test_invalid_retries_rejected(self):
        with self.assertRaises(ValueError):
            await check_endpoint("https://example.com", retries=0)


if __name__ == "__main__":
    unittest.main()
