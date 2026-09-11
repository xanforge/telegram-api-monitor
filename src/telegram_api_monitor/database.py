import sqlite3
from pathlib import Path
from datetime import datetime, timezone

DEFAULT_DB_PATH = Path("data/monitor.db")


def get_connection(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    path = Path(db_path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    with get_connection(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT NOT NULL,
                success INTEGER NOT NULL,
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
                created_at TEXT NOT NULL,
                last_checked_at TEXT,
                UNIQUE(user_id, url)
            )
            """
        )

        columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(endpoints)"
            ).fetchall()
        }

        if "expected_status" not in columns:
            connection.execute(
                """
                ALTER TABLE endpoints
                ADD COLUMN expected_status INTEGER NOT NULL DEFAULT 200
                """
            )

        if "last_checked_at" not in columns:
            connection.execute(
                """
                ALTER TABLE endpoints
                ADD COLUMN last_checked_at TEXT
                """
            )

        if "max_response_time_ms" not in columns:
            connection.execute(
                """
                ALTER TABLE endpoints
                ADD COLUMN max_response_time_ms REAL
                """
            )

        connection.commit()


def save_check(result, db_path: str | Path = DEFAULT_DB_PATH) -> int:
    with get_connection(db_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO checks (
                url,
                success,
                status_code,
                response_time_ms,
                error,
                checked_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                result.url,
                int(result.success),
                result.status_code,
                result.response_time_ms,
                result.error,
                result.checked_at,
            ),
        )

        connection.commit()
        return cursor.lastrowid


def get_recent_checks(
    url: str,
    limit: int = 10,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> list[sqlite3.Row]:
    with get_connection(db_path) as connection:
        cursor = connection.execute(
            """
            SELECT *
            FROM checks
            WHERE url = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (url, limit),
        )

        return cursor.fetchall()


def add_endpoint(
    user_id: int,
    url: str,
    interval_seconds: int = 300,
    expected_status: int = 200,
    max_response_time_ms: float | None = None,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> bool:
    with get_connection(db_path) as connection:
        existing = connection.execute(
            """
            SELECT id, active
            FROM endpoints
            WHERE user_id = ? AND url = ?
            """,
            (user_id, url),
        ).fetchone()

        if existing:
            connection.execute(
                """
                UPDATE endpoints
                SET active = 1,
                    interval_seconds = ?,
                    expected_status = ?,
                    max_response_time_ms = ?,
                    last_success = NULL,
                    last_status = NULL,
                    last_checked_at = NULL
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
            return True

        connection.execute(
            """
            INSERT INTO endpoints (
                user_id,
                url,
                interval_seconds,
                expected_status,
                max_response_time_ms,
                active,
                created_at
            )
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
    user_id: int,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> list[sqlite3.Row]:
    with get_connection(db_path) as connection:
        cursor = connection.execute(
            """
            SELECT *
            FROM endpoints
            WHERE user_id = ? AND active = 1
            ORDER BY id
            """,
            (user_id,),
        )

        return cursor.fetchall()


def remove_endpoint(
    user_id: int,
    url: str,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> bool:
    with get_connection(db_path) as connection:
        cursor = connection.execute(
            """
            UPDATE endpoints
            SET active = 0
            WHERE user_id = ? AND url = ? AND active = 1
            """,
            (user_id, url),
        )

        connection.commit()
        return cursor.rowcount > 0
