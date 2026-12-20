# Telegram API Monitor & Alert Bot

Know within a minute when your API, store checkout, or payment endpoint goes
down — or just gets slow — with a Telegram alert, a queryable history, and no
dashboard to babysit.

Built by **XanForge** (Blxkhearted Xvn). Python 3.10+, SQLite history, and a
core that runs on the standard library alone: the demo, one-off checks and
tests need **no token, no network mocks to configure, and no pip installs**.

## See it work in 10 seconds (simulated demo)

```bash
git clone https://github.com/xanforge/telegram-api-monitor
cd telegram-api-monitor
./telegram-api-monitor --demo        # or: ./run.sh --demo  (Windows: run.bat --demo)
```

The demo is a **clearly labelled simulation**: four fake endpoints run through
the real scheduler, database and alert formatting. Round 1 sets baselines
(🟢 UP, 🟡 DEGRADED slow checkout, 🔴 DOWN unreachable legacy service); round 2
shows a recovery alert and a DOWN alert exactly as Telegram would receive
them. It writes a demo SQLite database and a CSV history export under
`data/demo/`. No real endpoints, clients, or alerts are involved.

## What it does

- Monitor many HTTP/API endpoints, each with its own interval (30s–24h),
  expected HTTP status, and optional max response time
- Three states: 🟢 **UP**, 🟡 **DEGRADED** (right status, too slow),
  🔴 **DOWN** (wrong status or unreachable after retries)
- **Transition-only Telegram alerts** — DOWN, DEGRADED, and recovery
  messages; no spam while a state stays the same, no alert on first check
- Retry handling for transient connection failures (HTTP error statuses are
  recorded immediately, not retried)
- Per-endpoint failure isolation: one broken endpoint never stops the rest
- URLs are normalised before storage (`HTTP://EXAMPLE.com` is the same
  endpoint as `http://example.com`), and URLs with an embedded
  username/password are refused — they would otherwise be saved in SQLite,
  exported to CSV and echoed in alerts
- SQLite persistence of every check, per-user endpoint lists, CSV export
- Stdlib `asyncio` scheduler (no APScheduler/JobQueue dependency)

## Telegram commands (live mode)

| Command | What it does |
| --- | --- |
| `/start`, `/help` | Intro and command list |
| `/check <url>` | Check an endpoint right now |
| `/add <url> [interval_s] [expected_status] [max_ms]` | Start monitoring, e.g. `/add https://example.com 60 200 1000` |
| `/list` | Your monitored endpoints |
| `/status` | Current state of each endpoint |
| `/history <url>` | Recent checks for an endpoint |
| `/remove <url>` | Stop monitoring |

## CLI (no Telegram needed)

```bash
./telegram-api-monitor --check https://example.com --max-response-ms 1000
./telegram-api-monitor --history                 # recent checks from SQLite
./telegram-api-monitor --export-csv history.csv  # full history export
./telegram-api-monitor --help
```

`--check` exits `0` when UP and `1` otherwise, so it drops into cron/scripts.

## Live bot setup

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy the token.
2. Install the one live-mode dependency and configure:

   ```bash
   python -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env   # then put your real token in .env
   ```

3. Run it (polling mode; keep it running on any small VPS/host):

   ```bash
   ./telegram-api-monitor
   # or: PYTHONPATH=src python -m telegram_api_monitor
   # or: pip install . && telegram-api-monitor
   ```

Configuration (environment variables, or `.env` if `python-dotenv` is
installed):

| Variable | Required | Default | Meaning |
| --- | --- | --- | --- |
| `TELEGRAM_BOT_TOKEN` | Live mode only | — | BotFather token |
| `DATABASE_PATH` | No | `data/monitor.db` | SQLite history location |

Never commit your real `.env` or database — both are git-ignored.

## Single-file executable (.pyz)

```bash
python scripts/build_zipapp.py
./dist/telegram-api-monitor.pyz --demo
./dist/telegram-api-monitor.pyz --check https://example.com
```

The zipapp bundles the stdlib-only core, so demo/check/history/CSV work
anywhere Python 3.10+ exists. Live bot mode from the `.pyz` additionally
needs `python-telegram-bot` installed in that environment.

## Tests

```bash
python -m unittest discover -s tests -v
```

Standard-library `unittest` only, network fully mocked: state classification,
retry behaviour, SQLite CRUD + legacy-schema migration, CSV export, scheduler
due-logic, transition alerts, failure isolation, the simulated demo, config
and CLI. CI runs the suite plus demo/zipapp smoke tests on Python 3.10–3.12.

## Architecture

```text
Telegram commands ─┐
                   ├─► monitor (urllib check + UP/DEGRADED/DOWN classify)
asyncio scheduler ─┘            │
                                ▼
                        SQLite history ──► CSV export
                                │
                     state changed? ──► Telegram alert
```

```text
telegram-api-monitor/
├── src/telegram_api_monitor/
│   ├── monitor.py     # stdlib HTTP check + classification (injectable fetch)
│   ├── scheduler.py   # asyncio loop, transition alerts, failure isolation
│   ├── database.py    # SQLite endpoints/history, migrations, CSV export
│   ├── bot.py         # Telegram handlers (library imported lazily)
│   ├── demo.py        # token-free simulated demo
│   ├── cli.py         # --demo / --check / --history / --export-csv / live
│   └── config.py      # env/.env settings
├── tests/             # unittest, mocked network
├── scripts/build_zipapp.py
├── telegram-api-monitor   # executable launcher
├── run.sh / run.bat
└── .github/workflows/ # CI, manual demo, tag releases (.pyz)
```

## Honest limitations

- Checks run from wherever the bot is hosted — one vantage point, not a
  global multi-region uptime network. If the host loses network, everything
  looks DOWN.
- Polling mode, single process, SQLite: right-sized for a team/small
  business, not a high-availability monitoring platform. No web dashboard,
  no SMS/email channels, no status page (yet — see pilot below).
- It checks status code + response time of a GET request; it does not log
  in, submit forms, or validate response-body content.
- Alerts go to the Telegram user who added the endpoint.

## XanForge pilot — get this running for your endpoints

Want this monitoring your real API/store/payment endpoints, tuned to your
thresholds and alert chats, instead of setting it up yourself?

- **Pilot: $150–$250** depending on endpoint count and setup — deployment,
  endpoint/threshold configuration, alert routing, and a short handover.
  Final price confirmed before any work starts; no hidden fees.
- This is a new pilot offer, so no client logos or testimonials are claimed —
  judge it by the demo, the tests, and the code in this repo.
- Contact: **xandamaestro@gmail.com** · **+234 703 795 0212**
  (call/WhatsApp). Say which endpoints you want watched and where alerts
  should land.

## License

MIT © 2026 Blxkhearted Xvn — see [LICENSE](LICENSE).
