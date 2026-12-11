"""Allow ``python -m telegram_api_monitor``."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
