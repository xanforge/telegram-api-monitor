#!/usr/bin/env bash
# Run telegram-api-monitor from a checkout.
#   ./run.sh --demo          simulated demo, no token/network/deps
#   ./run.sh --check URL     one real check, recorded to SQLite
#   ./run.sh                 live Telegram bot (needs token + requirements)
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m telegram_api_monitor "$@"
