"""Authentication, hashing, and role-based authorization helpers (stdlib only)."""

import hashlib
import hmac
import os
import secrets
import sqlite3
from typing import Any

from fastapi import Depends, Header, HTTPException, status

from backend.database import get_db

_PBKDF2_ITERATIONS = 120_000


def hash_secret(plain_value: str) -> tuple[str, str]:
    """Return (hash_hex, salt_hex) using PBKDF2-HMAC-SHA256 with a random salt."""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        plain_value.encode("utf-8"),
        salt,
        _PBKDF2_ITERATIONS,
    )
    return digest.hex(), salt.hex()


def verify_secret(plain_value: str, salt_hex: str, expected_hash_hex: str) -> bool:
    """Verify a secret against a stored PBKDF2-HMAC-SHA256 hash in constant time."""
    try:
        salt = bytes.fromhex(salt_hex)
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        plain_value.encode("utf-8"),
        salt,
        _PBKDF2_ITERATIONS,
    )
    return hmac.compare_digest(digest.hex(), expected_hash_hex)


def hash_token(raw_token: str) -> str:
    """Return the SHA-256 hex digest for storing or looking up a session token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_session_token() -> tuple[str, str]:
    """Generate a cryptographically secure token and its database hash."""
    raw_token = secrets.token_urlsafe(32)
    return raw_token, hash_token(raw_token)


def extract_bearer_token(authorization: str | None) -> str:
    """Extract the bearer token from an Authorization header or raise 401."""
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please log in.",
        )
    parts = authorization.strip().split()
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authorization header format.",
        )
    return parts[1]


def get_current_user(
    authorization: str | None = Header(default=None),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    """Resolve the currently authenticated student or teacher from the session token."""
    raw_token = extract_bearer_token(authorization)
    token_digest = hash_token(raw_token)

    session_row = conn.execute(
        "SELECT role, user_id FROM sessions WHERE token_hash = ?",
        (token_digest,),
    ).fetchone()
    if session_row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session. Please log in again.",
        )

    role = session_row["role"]
    user_id = session_row["user_id"]

    if role == "student":
        student = conn.execute(
            "SELECT id, student_usn FROM students WHERE id = ?",
            (user_id,),
        ).fetchone()
        if student is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Account not found. Please log in again.",
            )
        return {
            "role": "student",
            "id": int(student["id"]),
            "student_usn": student["student_usn"],
        }

    if role == "teacher":
        teacher = conn.execute(
            "SELECT id, name, email FROM teachers WHERE id = ?",
            (user_id,),
        ).fetchone()
        if teacher is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Account not found. Please log in again.",
            )
        return {
            "role": "teacher",
            "id": int(teacher["id"]),
            "name": teacher["name"],
            "email": teacher["email"],
        }

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid session role.",
    )


def require_student(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    """Allow access only to authenticated students."""
    if user.get("role") != "student":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This action is restricted to student accounts.",
        )
    return user


def require_teacher(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    """Allow access only to authenticated teachers."""
    if user.get("role") != "teacher":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This action is restricted to teacher accounts.",
        )
    return user
