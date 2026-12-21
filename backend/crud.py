"""Parameterized SQLite CRUD, search, and analytics operations."""

import sqlite3
from typing import Any

from backend.schemas import FeedbackCreate, FeedbackUpdate


class DuplicateFeedbackError(Exception):
    """Raised when attempting to store duplicate feedback for the same student and course."""


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    """Convert a sqlite3.Row to a plain dictionary."""
    return dict(row)


def _escape_like(value: str) -> str:
    """Escape SQLite LIKE wildcards so user input is matched literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def create_feedback(conn: sqlite3.Connection, payload: FeedbackCreate) -> dict[str, Any]:
    """Insert a new feedback record with default status 'Submitted'."""
    try:
        cursor = conn.execute(
            """
            INSERT INTO feedback (student_usn, course, rating, comments, status)
            VALUES (?, ?, ?, ?, 'Submitted')
            """,
            (payload.student_usn, payload.course, payload.rating, payload.comments),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        message = str(exc).lower()
        if "unique" in message:
            raise DuplicateFeedbackError(
                f"Feedback already exists for student '{payload.student_usn}' "
                f"and course '{payload.course}'."
            ) from exc
        raise ValueError("Database constraint violated while creating feedback.") from exc

    row = conn.execute(
        """
        SELECT id, student_usn, course, rating, comments, status, created_at, updated_at
        FROM feedback
        WHERE id = ?
        """,
        (cursor.lastrowid,),
    ).fetchone()
    return _row_to_dict(row)


def get_all_feedback(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Retrieve all feedback records ordered newest first."""
    rows = conn.execute(
        """
        SELECT id, student_usn, course, rating, comments, status, created_at, updated_at
        FROM feedback
        ORDER BY id DESC
        """
    ).fetchall()
    return [_row_to_dict(row) for row in rows]


def get_feedback_by_id(conn: sqlite3.Connection, feedback_id: int) -> dict[str, Any] | None:
    """Retrieve a single feedback record by its primary key."""
    row = conn.execute(
        """
        SELECT id, student_usn, course, rating, comments, status, created_at, updated_at
        FROM feedback
        WHERE id = ?
        """,
        (feedback_id,),
    ).fetchone()
    return _row_to_dict(row) if row else None


def update_feedback(
    conn: sqlite3.Connection, feedback_id: int, payload: FeedbackUpdate
) -> dict[str, Any] | None:
    """Update an existing feedback record and refresh its updated_at timestamp."""
    existing = get_feedback_by_id(conn, feedback_id)
    if existing is None:
        return None

    try:
        conn.execute(
            """
            UPDATE feedback
            SET student_usn = ?,
                course = ?,
                rating = ?,
                comments = ?,
                status = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                payload.student_usn,
                payload.course,
                payload.rating,
                payload.comments,
                payload.status,
                feedback_id,
            ),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        message = str(exc).lower()
        if "unique" in message:
            raise DuplicateFeedbackError(
                f"Another feedback record already exists for student '{payload.student_usn}' "
                f"and course '{payload.course}'."
            ) from exc
        raise ValueError("Database constraint violated while updating feedback.") from exc

    return get_feedback_by_id(conn, feedback_id)


def delete_feedback(conn: sqlite3.Connection, feedback_id: int) -> bool:
    """Delete a feedback record by ID. Returns True if a row was deleted."""
    cursor = conn.execute("DELETE FROM feedback WHERE id = ?", (feedback_id,))
    conn.commit()
    return cursor.rowcount > 0


def search_feedback(
    conn: sqlite3.Connection,
    feedback_id: str | None = None,
    student_usn: str | None = None,
    course: str | None = None,
    comments: str | None = None,
    rating: int | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    """Search and filter feedback records using parameterized LIKE and exact clauses."""
    clauses: list[str] = []
    params: list[Any] = []

    if feedback_id is not None and feedback_id.strip():
        clauses.append("CAST(id AS TEXT) LIKE ? ESCAPE '\\'")
        params.append(f"%{_escape_like(feedback_id.strip())}%")

    if student_usn is not None and student_usn.strip():
        clauses.append("student_usn LIKE ? ESCAPE '\\'")
        params.append(f"%{_escape_like(student_usn.strip())}%")

    if course is not None and course.strip():
        clauses.append("course LIKE ? ESCAPE '\\'")
        params.append(f"%{_escape_like(course.strip())}%")

    if comments is not None and comments.strip():
        clauses.append("comments LIKE ? ESCAPE '\\'")
        params.append(f"%{_escape_like(comments.strip())}%")

    if rating is not None:
        clauses.append("rating = ?")
        params.append(rating)

    if status is not None and status.strip():
        clauses.append("status = ?")
        params.append(status.strip())

    query = """
        SELECT id, student_usn, course, rating, comments, status, created_at, updated_at
        FROM feedback
    """
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY id DESC"

    rows = conn.execute(query, params).fetchall()
    return [_row_to_dict(row) for row in rows]


def get_dashboard_stats(conn: sqlite3.Connection) -> dict[str, Any]:
    """Compute live dashboard statistics directly from the feedback table."""
    summary = conn.execute(
        """
        SELECT
            COUNT(*) AS total_feedback,
            COALESCE(SUM(CASE WHEN status = 'Submitted' THEN 1 ELSE 0 END), 0) AS submitted_count,
            COALESCE(SUM(CASE WHEN status = 'Reviewed' THEN 1 ELSE 0 END), 0) AS reviewed_count,
            COALESCE(ROUND(AVG(rating), 2), 0.0) AS average_rating
        FROM feedback
        """
    ).fetchone()

    dist_rows = conn.execute(
        """
        SELECT rating, COUNT(*) AS count
        FROM feedback
        GROUP BY rating
        """
    ).fetchall()

    distribution = {str(score): 0 for score in range(1, 6)}
    for row in dist_rows:
        rating_key = str(row["rating"])
        if rating_key in distribution:
            distribution[rating_key] = int(row["count"])

    return {
        "total_feedback": int(summary["total_feedback"]),
        "submitted_count": int(summary["submitted_count"]),
        "reviewed_count": int(summary["reviewed_count"]),
        "average_rating": float(summary["average_rating"]),
        "rating_distribution": distribution,
    }
