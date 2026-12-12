# Choosing alert thresholds that don't cry wolf

A monitor that alerts on every slow blip gets muted within a week — and then
it misses the outage that actually costs you sales. These are the settings
that work well for a small business watching a store checkout, a payment
endpoint, or a booking page, especially on connections where latency jumps
around during the day.

## Start from what "slow" means for your customers

The `max_ms` value is not a bragging number; it is the point where a real
customer starts giving up. Pick it per endpoint, not globally:

| Endpoint type | Suggested starting `max_ms` | Why |
| --- | ---: | --- |
| Health/status endpoint | 1000 | It does almost no work, so slow means trouble. |
| Product or menu page | 3000 | Images and scripts make honest pages slower. |
| Checkout / payment callback | 5000 | Payment providers add their own round-trips. |

Then watch the history for a few days (`--history`, or export the CSV) and
move the threshold to just above your normal busy-hour response times. If
DEGRADED alerts fire every afternoon at peak traffic, the threshold is
describing your normal, not a problem.

## Intervals: fast for money, slow for everything else

- **60s** for checkout/payment endpoints — a minute of downtime there is
  lost orders.
- **300s (5 min)** for ordinary pages.
- **900s+** for anything informational.

Shorter intervals do not make alerts smarter; they just sample noise more
often. Because alerts here are transition-only (DOWN, DEGRADED, and recovery
— never repeats while a state stays the same), a 60s interval on a flapping
endpoint can still mean a DOWN/recovery pair every few minutes. If you see
that pattern, the fix is usually a saner `max_ms` or investigating the host,
not muting the bot.

## A worked example

```text
/add https://shop.example.com/checkout 60 200 5000
/add https://shop.example.com/ 300 200 3000
/add https://api.example.com/health 60 200 1000
```

One-off check from cron or a script (exit code `0` = UP, `1` = otherwise):

```bash
./telegram-api-monitor --check https://shop.example.com/checkout --max-response-ms 5000
```

## Rules of thumb

1. **Expected status matters.** If an endpoint legitimately returns `401`
   or a redirect when healthy, monitor for that status — otherwise every
   check is a false DOWN.
2. **Monitor the page customers pay on**, not just the homepage. Homepages
   stay up while checkouts break.
3. **Re-tune after changes.** New host, new payment provider, or a big
   redesign invalidates yesterday's thresholds.
4. **Read the recovery alerts.** An endpoint that recovers by itself every
   night at the same time is telling you about a backup job, a restart, or
   a quota — that pattern is in your SQLite history and CSV export.

No threshold setup replaces backups or a provider status page; this just
makes sure the first person to know your checkout is down is you, not a
customer on WhatsApp.
