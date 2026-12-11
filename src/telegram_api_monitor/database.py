"""SQLite persistence for monitored endpoints and check history."""

from __future__ import annotations

import csv
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Union

DEFAULT_DB_PATH = Path("data/monitor.db")
DbPath = Union[str, Path]


def get_connection(db_path: DbPath = DEFAULT_DB_PATH) -> sqlite3.Connection:
    path = Path(db_path).expanduser()
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def _ensure_column(
    connection: sqlite3.Connection, table: str, column: str, ddl: str
) -> None:
    columns = {
        row["name"] for row in connection.execute(f"PRAGMA table_info({table})")
    }
    if column not in columns:
        connection.execute(f"ALTER TABLE {table} ADD COLUMN {ddl}")


def initialize_database(db_path: DbPath = DEFAULT_DB_PATH) -> None:
    """Create tables and migrate older databases in place."""
    with get_connection(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT NOT NULL,
                success INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'DOWN',
                status_code INTEGER,
                response_time_ms REAL,
                error TEXT,
                checked_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS endpoints (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                url TEXT NOT NULL,
                interval_seconds INTEGER NOT NULL DEFAULT 300,
                expected_status INTEGER NOT NULL DEFAULT 200,
                max_response_time_ms REAL,
                active INTEGER NOT NULL DEFAULT 1,
                last_success INTEGER,
                last_status TEXT,
                created_at TEXT NOT NULL,
                last_checked_at TEXT,
                UNIQUE(user_id, url)
            )
            """
        )
        # Migrations for databases created by earlier versions.
        _ensure_column(
            connection, "checks", "status", "status TEXT NOT NULL DEFAULT 'DOWN'"
        )
        _ensure_column(
            connection, "endpoints", "expected_status",
            "expected_status INTEGER NOT NULL DEFAULT 200",
        )
        _ensure_column(
            connection, "endpoints", "max_response_time_ms",
            "max_response_time_ms REAL",
        )
        _ensure_column(connection, "endpoints", "last_status", "last_status TEXT")
        _ensure_column(
            connection, "endpoints", "last_checked_at", "last_checked_at TEXT"
        )
        connection.commit()


def save_check(result, db_path: DbPath = DEFAULT_DB_PATH) -> int:
    initialize_database(db_path)
    with get_connection(db_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO checks
                (url, success, status, status_code, response_time_ms, error,
                 checked_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                result.url,
                int(result.success),
                result.status,
                result.status_code,
                result.response_time_ms,
                result.error,
                result.checked_at,
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)


def get_recent_checks(
    url: Optional[str] = None,
    limit: int = 10,
    db_path: DbPath = DEFAULT_DB_PATH,
) -> list[sqlite3.Row]:
    initialize_database(db_path)
    with get_connection(db_path) as connection:
        if url is None:
            return connection.execute(
                "SELECT * FROM checks ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return connection.execute(
            "SELECT * FROM checks WHERE url = ? ORDER BY id DESC LIMIT ?",
            (url, limit),
        ).fetchall()


def export_checks_csv(csv_path: DbPath, db_path: DbPath = DEFAULT_DB_PATH) -> int:
    """Write the full check history to CSV; returns the number of rows."""
    initialize_database(db_path)
    target = Path(csv_path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    with get_connection(db_path) as connection:
        rows = connection.execute("SELECT * FROM checks ORDER BY id").fetchall()
    fields = [
        "id", "url", "status", "success", "status_code",
        "response_time_ms", "error", "checked_at",
    ]
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row[field] for field in fields})
    return len(rows)


def add_endpoint(
    user_id: int,
    url: str,
    interval_seconds: int = 300,
    expected_status: int = 200,
    max_response_time_ms: Optional[float] = None,
    db_path: DbPath = DEFAULT_DB_PATH,
) -> bool:
    """Add or reactivate an endpoint.

    Returns True when monitoring newly starts (new or previously removed
    endpoint). Re-adding an already-active endpoint updates its settings
    and returns False.
    """
    initialize_database(db_path)
    with get_connection(db_path) as connection:
        existing = connection.execute(
            "SELECT id, active FROM endpoints WHERE user_id = ? AND url = ?",
            (user_id, url),
        ).fetchone()
        if existing:
            connection.execute(
                """
                UPDATE endpoints
                SET active = 1, interval_seconds = ?, expected_status = ?,
                    max_response_time_ms = ?,
                    last_success = CASE WHEN active = 1 THEN last_success
                                        ELSE NULL END,
                    last_status = CASE WHEN active = 1 THEN last_status
                                       ELSE NULL END,
                    last_checked_at = CASE WHEN active = 1 THEN last_checked_at
                                           ELSE NULL END
                WHERE id = ?
                """,
                (
                    interval_seconds,
                    expected_status,
                    max_response_time_ms,
                    existing["id"],
                ),
            )
            connection.commit()
            return not bool(existing["active"])
        connection.execute(
            """
            INSERT INTO endpoints
                (user_id, url, interval_seconds, expected_status,
                 max_response_time_ms, active, created_at)
            VALUES (?, ?, ?, ?, ?, 1, ?)
            """,
            (
                user_id,
                url,
                interval_seconds,
                expected_status,
                max_response_time_ms,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        connection.commit()
        return True


def get_endpoints(
    user_id: Optional[int] = None,
    db_path: DbPath = DEFAULT_DB_PATH,
) -> list[sqlite3.Row]:
    initialize_database(db_path)
    with get_connection(db_path) as connection:
        if user_id is None:
            return connection.execute(
                "SELECT * FROM endpoints WHERE active = 1 ORDER BY id"
            ).fetchall()
        return connection.execute(
            "SELECT * FROM endpoints WHERE user_id = ? AND active = 1 ORDER BY id",
            (user_id,),
        ).fetchall()


def remove_endpoint(
    user_id: int, url: str, db_path: DbPath = DEFAULT_DB_PATH
) -> bool:
    initialize_database(db_path)
    with get_connection(db_path) as connection:
        cursor = connection.execute(
            "UPDATE endpoints SET active = 0 "
            "WHERE user_id = ? AND url = ? AND active = 1",
            (user_id, url),
        )
        connection.commit()
        return cursor.rowcount > 0
