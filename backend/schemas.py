"""Pydantic request and response schemas for the Course Feedback Collector API."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

FeedbackStatus = Literal["Submitted", "Reviewed"]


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


class DashboardStats(BaseModel):
    """Schema returned by the dashboard statistics endpoint."""

    total_feedback: int
    submitted_count: int
    reviewed_count: int
    average_rating: float
    rating_distribution: dict[str, int]
