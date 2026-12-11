#!/usr/bin/env python3
"""Build dist/telegram-api-monitor.pyz — a single-file executable zipapp.

The .pyz contains the stdlib-only core, so ``--demo``, ``--check``,
``--history`` and ``--export-csv`` run anywhere Python 3.10+ exists.
Live bot mode still needs python-telegram-bot installed in the
environment that runs the .pyz, plus a TELEGRAM_BOT_TOKEN.
"""

from __future__ import annotations

import shutil
import tempfile
import zipapp
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "telegram_api_monitor"
OUTPUT = ROOT / "dist" / "telegram-api-monitor.pyz"

MAIN = '''\
"""Zipapp entry point."""
from telegram_api_monitor.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
'''


def build(output: Path = OUTPUT) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        staging = Path(tmp)
        shutil.copytree(
            PACKAGE,
            staging / "telegram_api_monitor",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        (staging / "__main__.py").write_text(MAIN, encoding="utf-8")
        zipapp.create_archive(
            staging, target=output, interpreter="/usr/bin/env python3"
        )
    output.chmod(0o755)
    return output


if __name__ == "__main__":
    print(f"Built {build()}")
