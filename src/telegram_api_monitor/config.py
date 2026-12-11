"""Configuration from environment variables (``.env`` optional)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional

try:  # python-dotenv is optional; plain environment variables always work.
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - depends on install extras
    load_dotenv = None  # type: ignore[assignment]

DEFAULT_DB_PATH = Path("data/monitor.db")


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    database_path: Path = DEFAULT_DB_PATH


def load_settings(env: Optional[Mapping[str, str]] = None) -> Settings:
    """Load settings, raising a clear error when the token is missing.

    Only the live bot needs a token; the demo and tests never call this.
    """
    if env is None:
        if load_dotenv is not None:
            load_dotenv()
        env = os.environ
    token = (env.get("TELEGRAM_BOT_TOKEN") or "").strip()
    if not token:
        raise ValueError(
            "TELEGRAM_BOT_TOKEN is not set. Copy .env.example to .env and add "
            "the token from @BotFather, or run the token-free demo: "
            "python -m telegram_api_monitor --demo"
        )
    db_path = (env.get("DATABASE_PATH") or "").strip()
    return Settings(
        telegram_bot_token=token,
        database_path=Path(db_path) if db_path else DEFAULT_DB_PATH,
    )
