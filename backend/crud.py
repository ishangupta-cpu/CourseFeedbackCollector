"""Parameterized SQLite CRUD, authentication, search, and analytics operations."""

import sqlite3
from typing import Any

from backend.auth import create_session_token, hash_secret, hash_token, verify_secret
from backend.schemas import (
    FeedbackCreate,
    FeedbackUpdate,
    StudentAuthRequest,
    TeacherLoginRequest,
    TeacherRegisterRequest,
)


class DuplicateFeedbackError(Exception):
    """Raised when attempting to store duplicate feedback for the same student and course."""


class DuplicateAccountError(Exception):
    """Raised when registering a student USN or teacher email that already exists."""


class InvalidCredentialsError(Exception):
    """Raised when login credentials do not match any stored account."""


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    """Convert a sqlite3.Row to a plain dictionary."""
    return dict(row)


def _escape_like(value: str) -> str:
    """Escape SQLite LIKE wildcards so user input is matched literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _create_session(conn: sqlite3.Connection, role: str, user_id: int) -> str:
    """Persist a hashed session token and return the raw bearer token."""
    raw_token, token_digest = create_session_token()
    conn.execute(
        "INSERT INTO sessions (token_hash, role, user_id) VALUES (?, ?, ?)",
        (token_digest, role, user_id),
    )
    conn.commit()
    return raw_token


def delete_session(conn: sqlite3.Connection, raw_token: str) -> None:
    """Invalidate a session token."""
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_token(raw_token),))
    conn.commit()


def register_student(conn: sqlite3.Connection, payload: StudentAuthRequest) -> dict[str, Any]:
    """Register a new student account and start a session."""
    id_hash, id_salt = hash_secret(payload.id_card_number)
    try:
        cursor = conn.execute(
            """
            INSERT INTO students (student_usn, birthdate, id_card_hash, id_card_salt)
            VALUES (?, ?, ?, ?)
            """,
            (payload.student_usn, payload.birthdate, id_hash, id_salt),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        if "unique" in str(exc).lower():
            raise DuplicateAccountError(
                f"A student account with USN '{payload.student_usn}' already exists. Please sign in."
            ) from exc
        raise ValueError("Database constraint violated while registering student.") from exc

    student_id = int(cursor.lastrowid)
    token = _create_session(conn, "student", student_id)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "role": "student",
            "id": student_id,
            "student_usn": payload.student_usn,
        },
    }


def login_student(conn: sqlite3.Connection, payload: StudentAuthRequest) -> dict[str, Any]:
    """Authenticate a student using USN, birthdate, and ID card number."""
    row = conn.execute(
        """
        SELECT id, student_usn, birthdate, id_card_hash, id_card_salt
        FROM students
        WHERE student_usn = ?
        """,
        (payload.student_usn,),
    ).fetchone()

    if (
        row is None
        or row["birthdate"] != payload.birthdate
        or not verify_secret(payload.id_card_number, row["id_card_salt"], row["id_card_hash"])
    ):
        raise InvalidCredentialsError("Invalid USN, birthdate, or ID card number.")

    student_id = int(row["id"])
    token = _create_session(conn, "student", student_id)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "role": "student",
            "id": student_id,
            "student_usn": row["student_usn"],
        },
    }


def register_teacher(conn: sqlite3.Connection, payload: TeacherRegisterRequest) -> dict[str, Any]:
    """Register a new teacher account and start a session."""
    pw_hash, pw_salt = hash_secret(payload.password)
    try:
        cursor = conn.execute(
            """
            INSERT INTO teachers (name, email, password_hash, password_salt)
            VALUES (?, ?, ?, ?)
            """,
            (payload.name, payload.email, pw_hash, pw_salt),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        if "unique" in str(exc).lower():
            raise DuplicateAccountError(
                f"A teacher account with email '{payload.email}' already exists. Please sign in."
            ) from exc
        raise ValueError("Database constraint violated while registering teacher.") from exc

    teacher_id = int(cursor.lastrowid)
    token = _create_session(conn, "teacher", teacher_id)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "role": "teacher",
            "id": teacher_id,
            "name": payload.name,
            "email": payload.email,
        },
    }


def login_teacher(conn: sqlite3.Connection, payload: TeacherLoginRequest) -> dict[str, Any]:
    """Authenticate a teacher using name, email, and password."""
    row = conn.execute(
        """
        SELECT id, name, email, password_hash, password_salt
        FROM teachers
        WHERE email = ?
        """,
        (payload.email,),
    ).fetchone()

    if (
        row is None
        or row["name"].strip().lower() != payload.name.strip().lower()
        or not verify_secret(payload.password, row["password_salt"], row["password_hash"])
    ):
        raise InvalidCredentialsError("Invalid name, email, or password.")

    teacher_id = int(row["id"])
    token = _create_session(conn, "teacher", teacher_id)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "role": "teacher",
            "id": teacher_id,
            "name": row["name"],
            "email": row["email"],
        },
    }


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


def get_feedback_for_student(conn: sqlite3.Connection, student_usn: str) -> list[dict[str, Any]]:
    """Retrieve feedback records belonging to a specific student USN."""
    rows = conn.execute(
        """
        SELECT id, student_usn, course, rating, comments, status, created_at, updated_at
        FROM feedback
        WHERE student_usn = ?
        ORDER BY id DESC
        """,
        (student_usn,),
    ).fetchall()
    return [_row_to_dict(row) for row in rows]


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


def update_feedback_status(
    conn: sqlite3.Connection, feedback_id: int, status_value: str
) -> dict[str, Any] | None:
    """Update only the review status and updated_at timestamp of a feedback record."""
    existing = get_feedback_by_id(conn, feedback_id)
    if existing is None:
        return None

    conn.execute(
        """
        UPDATE feedback
        SET status = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (status_value, feedback_id),
    )
    conn.commit()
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
    """Compute live dashboard statistics, course breakdown, and trends from feedback."""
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

    course_rows = conn.execute(
        """
        SELECT
            course,
            COUNT(*) AS count,
            ROUND(AVG(rating), 2) AS average_rating,
            COALESCE(SUM(CASE WHEN status = 'Reviewed' THEN 1 ELSE 0 END), 0) AS reviewed_count
        FROM feedback
        GROUP BY course COLLATE NOCASE
        ORDER BY average_rating DESC, count DESC, course ASC
        """
    ).fetchall()

    course_stats = [
        {
            "course": row["course"],
            "count": int(row["count"]),
            "average_rating": float(row["average_rating"]),
            "reviewed_count": int(row["reviewed_count"]),
        }
        for row in course_rows
    ]

    ordered_rows = conn.execute(
        """
        SELECT id, rating, status
        FROM feedback
        ORDER BY id ASC
        """
    ).fetchall()

    trend_points: list[dict[str, Any]] = []
    total_sparkline: list[int] = []
    submitted_sparkline: list[int] = []
    reviewed_sparkline: list[int] = []
    avg_rating_sparkline: list[float] = []

    running_sum = 0
    cum_submitted = 0
    cum_reviewed = 0
    for idx, row in enumerate(ordered_rows, start=1):
        rating_val = int(row["rating"])
        running_sum += rating_val
        running_avg = round(running_sum / idx, 2)
        if row["status"] == "Reviewed":
            cum_reviewed += 1
        else:
            cum_submitted += 1

        trend_points.append(
            {
                "label": f"#{row['id']}",
                "rating": rating_val,
                "running_average": running_avg,
            }
        )
        total_sparkline.append(idx)
        submitted_sparkline.append(cum_submitted)
        reviewed_sparkline.append(cum_reviewed)
        avg_rating_sparkline.append(running_avg)

    total_count = int(summary["total_feedback"])
    reviewed_count = int(summary["reviewed_count"])
    review_rate = round((reviewed_count / total_count) * 100, 1) if total_count > 0 else 0.0

    return {
        "total_feedback": total_count,
        "submitted_count": int(summary["submitted_count"]),
        "reviewed_count": reviewed_count,
        "review_rate": review_rate,
        "average_rating": float(summary["average_rating"]),
        "rating_distribution": distribution,
        "course_stats": course_stats,
        "trend_points": trend_points[-12:],
        "total_sparkline": total_sparkline[-12:],
        "submitted_sparkline": submitted_sparkline[-12:],
        "reviewed_sparkline": reviewed_sparkline[-12:],
        "avg_rating_sparkline": avg_rating_sparkline[-12:],
    }
