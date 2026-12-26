"""Pydantic request and response schemas for the Course Feedback Collector API."""

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

FeedbackStatus = Literal["Submitted", "Reviewed"]
UserRole = Literal["student", "teacher"]

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _strip_and_require_text(value: str, field_label: str) -> str:
    """Strip surrounding whitespace and reject empty or whitespace-only text."""
    if not isinstance(value, str):
        raise ValueError(f"{field_label} must be a text value.")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_label} cannot be empty or whitespace-only.")
    return cleaned


def _validate_exact_int_rating(value: object) -> int:
    """Ensure rating is a genuine integer between 1 and 5 (reject booleans and floats)."""
    if isinstance(value, bool):
        raise ValueError("Rating must be an integer between 1 and 5.")
    if isinstance(value, float):
        raise ValueError("Rating must be a whole number between 1 and 5.")
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped.lstrip("+-").isdigit():
            raise ValueError("Rating must be an integer between 1 and 5.")
        num = int(stripped)
    elif isinstance(value, int):
        num = value
    else:
        raise ValueError("Rating must be an integer between 1 and 5.")
    if not (1 <= num <= 5):
        raise ValueError("Rating must be between 1 and 5.")
    return num


def _validate_birthdate(value: object) -> str:
    """Validate birthdate string in YYYY-MM-DD format and reject future dates."""
    if isinstance(value, date):
        parsed = value
    elif isinstance(value, str):
        cleaned = value.strip()
        try:
            parsed = date.fromisoformat(cleaned)
        except ValueError as exc:
            raise ValueError("Birthdate must be in YYYY-MM-DD format.") from exc
    else:
        raise ValueError("Birthdate must be in YYYY-MM-DD format.")
    if parsed > date.today():
        raise ValueError("Birthdate cannot be in the future.")
    return parsed.isoformat()


def _validate_email(value: str) -> str:
    """Validate basic email structure and normalize to lowercase."""
    cleaned = _strip_and_require_text(value, "Email").lower()
    if not _EMAIL_PATTERN.match(cleaned):
        raise ValueError("Please enter a valid email address.")
    return cleaned


class StudentAuthRequest(BaseModel):
    """Schema for student registration and login."""

    model_config = ConfigDict(str_strip_whitespace=True)

    student_usn: str = Field(..., max_length=50, description="Student University Seat Number")
    birthdate: str = Field(..., description="Birthdate in YYYY-MM-DD format")
    id_card_number: str = Field(..., max_length=50, description="Student ID card number")

    @field_validator("student_usn", mode="before")
    @classmethod
    def validate_usn(cls, value: str) -> str:
        return _strip_and_require_text(value, "Student USN")

    @field_validator("birthdate", mode="before")
    @classmethod
    def validate_dob(cls, value: object) -> str:
        return _validate_birthdate(value)

    @field_validator("id_card_number", mode="before")
    @classmethod
    def validate_id_card(cls, value: str) -> str:
        return _strip_and_require_text(value, "ID card number")


class TeacherRegisterRequest(BaseModel):
    """Schema for teacher registration."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., max_length=100, description="Teacher full name")
    email: str = Field(..., max_length=120, description="Teacher email address")
    password: str = Field(..., max_length=128, description="Password (at least 6 characters)")

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return _strip_and_require_text(value, "Name")

    @field_validator("email", mode="before")
    @classmethod
    def validate_email_field(cls, value: str) -> str:
        return _validate_email(value)

    @field_validator("password", mode="before")
    @classmethod
    def validate_password(cls, value: str) -> str:
        cleaned = _strip_and_require_text(value, "Password")
        if len(cleaned) < 6:
            raise ValueError("Password must be at least 6 characters long.")
        return cleaned


class TeacherLoginRequest(BaseModel):
    """Schema for teacher login."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., max_length=100, description="Teacher full name")
    email: str = Field(..., max_length=120, description="Teacher email address")
    password: str = Field(..., max_length=128, description="Teacher password")

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return _strip_and_require_text(value, "Name")

    @field_validator("email", mode="before")
    @classmethod
    def validate_email_field(cls, value: str) -> str:
        return _validate_email(value)

    @field_validator("password", mode="before")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return _strip_and_require_text(value, "Password")


class UserInfo(BaseModel):
    """Authenticated user profile returned by auth endpoints."""

    role: UserRole
    id: int
    student_usn: str | None = None
    name: str | None = None
    email: str | None = None


class AuthResponse(BaseModel):
    """Response returned upon successful login or registration."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserInfo


class FeedbackCreate(BaseModel):
    """Schema for creating a new feedback record."""

    model_config = ConfigDict(str_strip_whitespace=True)

    student_usn: str = Field(..., max_length=50, description="Student University Seat Number")
    course: str = Field(..., max_length=120, description="Course name or code")
    rating: int = Field(..., ge=1, le=5, description="Integer rating from 1 to 5")
    comments: str = Field(..., max_length=2000, description="Student feedback comments")

    @field_validator("student_usn", mode="before")
    @classmethod
    def validate_usn(cls, value: str) -> str:
        return _strip_and_require_text(value, "Student USN")

    @field_validator("course", mode="before")
    @classmethod
    def validate_course(cls, value: str) -> str:
        return _strip_and_require_text(value, "Course")

    @field_validator("comments", mode="before")
    @classmethod
    def validate_comments(cls, value: str) -> str:
        return _strip_and_require_text(value, "Comments")

    @field_validator("rating", mode="before")
    @classmethod
    def validate_rating(cls, value: object) -> int:
        return _validate_exact_int_rating(value)


class FeedbackUpdate(BaseModel):
    """Schema for updating an existing feedback record."""

    model_config = ConfigDict(str_strip_whitespace=True)

    student_usn: str = Field(..., max_length=50, description="Student University Seat Number")
    course: str = Field(..., max_length=120, description="Course name or code")
    rating: int = Field(..., ge=1, le=5, description="Integer rating from 1 to 5")
    comments: str = Field(..., max_length=2000, description="Student feedback comments")
    status: FeedbackStatus = Field(..., description="Review status: Submitted or Reviewed")

    @field_validator("student_usn", mode="before")
    @classmethod
    def validate_usn(cls, value: str) -> str:
        return _strip_and_require_text(value, "Student USN")

    @field_validator("course", mode="before")
    @classmethod
    def validate_course(cls, value: str) -> str:
        return _strip_and_require_text(value, "Course")

    @field_validator("comments", mode="before")
    @classmethod
    def validate_comments(cls, value: str) -> str:
        return _strip_and_require_text(value, "Comments")

    @field_validator("rating", mode="before")
    @classmethod
    def validate_rating(cls, value: object) -> int:
        return _validate_exact_int_rating(value)


class FeedbackStatusUpdate(BaseModel):
    """Schema for teachers updating only a feedback record's review status."""

    status: FeedbackStatus = Field(..., description="Review status: Submitted or Reviewed")


class FeedbackResponse(BaseModel):
    """Schema returned for a feedback record."""

    id: int
    student_usn: str
    course: str
    rating: int
    comments: str
    status: FeedbackStatus
    created_at: str
    updated_at: str


class CourseStat(BaseModel):
    """Per-course aggregated feedback metrics."""

    course: str
    count: int
    average_rating: float
    reviewed_count: int


class TrendPoint(BaseModel):
    """Single submission-order point for rating and growth trend charts."""

    label: str
    rating: int
    running_average: float


class DashboardStats(BaseModel):
    """Schema returned by the dashboard statistics endpoint."""

    total_feedback: int
    submitted_count: int
    reviewed_count: int
    review_rate: float = 0.0
    average_rating: float
    rating_distribution: dict[str, int]
    course_stats: list[CourseStat] = []
    trend_points: list[TrendPoint] = []
    total_sparkline: list[int] = []
    submitted_sparkline: list[int] = []
    reviewed_sparkline: list[int] = []
    avg_rating_sparkline: list[float] = []
