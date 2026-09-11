# Telegram API Monitoring & Alert Bot

A Python Telegram bot that continuously monitors HTTP/API endpoints and sends alerts when availability or performance changes.

## Features

- Monitor multiple API endpoints
- Configurable monitoring intervals
- Configurable expected HTTP status codes
- Response-time thresholds
- UP / DEGRADED / DOWN states
- State-aware Telegram alerts
- Recovery notifications
- SQLite persistence
- Endpoint history
- Automatic background monitoring
- Retry handling for transient HTTP failures
- Scheduler failure isolation

## Commands

- `/start` - Start the bot
- `/help` - Show help
- `/check` - Manually check an endpoint
- `/history` - View recent check history
- `/add` - Add or configure an endpoint
- `/list` - List monitored endpoints
- `/status` - View current monitoring status
- `/remove` - Remove an endpoint

## Add Endpoint

```text
/add <url> [interval_seconds] [expected_status] [max_response_time_ms]

Example:
/add https://example.com 60 200 1000
Monitoring States
🟢 UP — expected status and acceptable response time
🟡 DEGRADED — expected status but response is too slow
🔴 DOWN — unexpected status or connection failure
Architecture
External API → HTTP Monitor → Scheduler → SQLite → Telegram Bot → Alerts
Technologies
Python
python-telegram-bot
HTTPX
SQLite
APScheduler
python-dotenv
Installation
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
Create .env:
TELEGRAM_BOT_TOKEN=your_telegram_bot_token
Run:
python -m src.telegram_api_monitor.bot
Never commit your real .env or database.
Project Structure
telegram-api-monitor/
├── src/
│   └── telegram_api_monitor/
├── tests/
├── data/
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
Purpose
This project demonstrates practical Python automation, asynchronous HTTP monitoring, Telegram bot development, SQLite persistence, scheduling, error handling, and notification systems. 