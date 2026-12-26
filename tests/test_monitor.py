"""Monitor/classify tests with mocked network (no real requests)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from telegram_api_monitor.monitor import (  # noqa: E402
    check_endpoint,
    classify,
    normalize_url,
)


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


class NormalizeUrlTests(unittest.TestCase):
    def test_scheme_and_host_lowercased_path_kept(self):
        self.assertEqual(
            normalize_url("  HTTPS://Shop.Example.COM/Checkout?Ref=A1 "),
            "https://shop.example.com/Checkout?Ref=A1",
        )

    def test_port_and_ipv6_kept(self):
        self.assertEqual(
            normalize_url("http://EXAMPLE.com:8080/health"),
            "http://example.com:8080/health",
        )
        self.assertEqual(
            normalize_url("http://[::1]:8000/health"),
            "http://[::1]:8000/health",
        )

    def test_default_port_fragment_and_empty_path_canonicalised(self):
        # Same endpoint, three spellings: one monitored row, not three.
        self.assertEqual(
            normalize_url("https://shop.example.com:443/health#top"),
            "https://shop.example.com/health",
        )
        self.assertEqual(
            normalize_url("http://shop.example.com:80"),
            "http://shop.example.com/",
        )
        # A non-default port is a different endpoint and stays.
        self.assertEqual(
            normalize_url("https://shop.example.com:8443/health"),
            "https://shop.example.com:8443/health",
        )

    def test_embedded_credentials_rejected(self):
        # The URL is stored, exported to CSV and echoed in alerts; a
        # password inside it would be copied to all three.
        for url in (
            "https://user:secret@example.com/health",
            "https://user@example.com/health",
        ):
            with self.assertRaises(ValueError):
                normalize_url(url)

    def test_hostless_and_spaced_urls_rejected(self):
        for url in ("https://", "https:///health", "https://exa mple.com"):
            with self.assertRaises(ValueError):
                normalize_url(url)


class CheckEndpointTests(unittest.IsolatedAsyncioTestCase):
    async def test_check_uses_normalized_url(self):
        seen = []

        def fetch(url, timeout):
            seen.append(url)
            return 200, 42.0

        result = await check_endpoint("HTTP://EXAMPLE.com/Health", fetch=fetch)
        self.assertEqual(seen, ["http://example.com/Health"])
        self.assertEqual(result.url, "http://example.com/Health")

    async def test_credential_url_rejected_before_fetch(self):
        def fetch(url, timeout):  # pragma: no cover - must not be called
            raise AssertionError("fetch called with a credential URL")

        with self.assertRaises(ValueError):
            await check_endpoint(
                "https://user:secret@example.com", fetch=fetch
            )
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
        delays = []

        def fetch(url, timeout):
            calls.append(url)
            raise ConnectionError("refused")

        async def fake_sleep(seconds):
            delays.append(seconds)

        result = await check_endpoint(
            "https://example.com", retries=3, fetch=fetch, sleep=fake_sleep
        )
        self.assertEqual(result.status, "DOWN")
        self.assertIsNone(result.status_code)
        self.assertEqual(len(calls), 3)
        self.assertIn("3 attempts", result.error)
        # Pauses between attempts, doubling; none after the final attempt.
        self.assertEqual(delays, [0.5, 1.0])

    async def test_backoff_is_capped(self):
        delays = []

        def fetch(url, timeout):
            raise ConnectionError("refused")

        async def fake_sleep(seconds):
            delays.append(seconds)

        await check_endpoint(
            "https://example.com", retries=5, fetch=fetch,
            retry_backoff_seconds=4.0, sleep=fake_sleep,
        )
        self.assertEqual(delays, [4.0, 8.0, 8.0, 8.0])

    async def test_zero_backoff_retries_immediately(self):
        delays = []

        def fetch(url, timeout):
            raise ConnectionError("refused")

        async def fake_sleep(seconds):
            delays.append(seconds)

        result = await check_endpoint(
            "https://example.com", retries=3, fetch=fetch,
            retry_backoff_seconds=0, sleep=fake_sleep,
        )
        self.assertEqual(result.status, "DOWN")
        self.assertEqual(delays, [])

    async def test_no_sleep_when_endpoint_answers(self):
        delays = []

        async def fake_sleep(seconds):
            delays.append(seconds)

        result = await check_endpoint(
            "https://example.com",
            fetch=lambda url, timeout: (500, 30.0), sleep=fake_sleep,
        )
        self.assertEqual(result.status, "DOWN")
        self.assertEqual(delays, [])

    async def test_recovers_within_retries(self):
        attempts = {"n": 0}

        def fetch(url, timeout):
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise TimeoutError("slow")
            return 200, 80.0

        result = await check_endpoint(
            "https://example.com", fetch=fetch, retry_backoff_seconds=0
        )
        self.assertEqual(result.status, "UP")

    async def test_invalid_url_rejected(self):
        with self.assertRaises(ValueError):
            await check_endpoint("ftp://example.com")

    async def test_invalid_retries_rejected(self):
        with self.assertRaises(ValueError):
            await check_endpoint("https://example.com", retries=0)

    async def test_negative_backoff_rejected(self):
        with self.assertRaises(ValueError):
            await check_endpoint(
                "https://example.com", retry_backoff_seconds=-1
            )


if __name__ == "__main__":
    unittest.main()
