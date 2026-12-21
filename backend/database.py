"""SQLite database configuration, initialization, and connection management."""

import os
import sqlite3
from collections.abc import Generator
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "feedback.db"


def get_db_path() -> Path:
    """Return the active SQLite database path.

    Tests can override this by setting the DATABASE_PATH environment variable
    so automated tests never touch the main feedback.db file.
    """
    env_path = os.getenv("DATABASE_PATH")
    if env_path:
        return Path(env_path)
    return DEFAULT_DB_PATH


def get_connection() -> sqlite3.Connection:
    """Open and return a configured SQLite connection."""
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    """Create the feedback table if it does not already exist.

    Existing records are never overwritten or reset on startup.
    """
    conn = get_connection()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_usn TEXT NOT NULL COLLATE NOCASE CHECK (length(trim(student_usn)) > 0),
                course TEXT NOT NULL COLLATE NOCASE CHECK (length(trim(course)) > 0),
                rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
                comments TEXT NOT NULL CHECK (length(trim(comments)) > 0),
                status TEXT NOT NULL DEFAULT 'Submitted' CHECK (status IN ('Submitted', 'Reviewed')),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(student_usn, course)
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def get_db() -> Generator[sqlite3.Connection, None, None]:
    """FastAPI dependency that yields a SQLite connection per request."""
    conn = get_connection()
    try:
        yield conn
    finally:
        conn.close()
