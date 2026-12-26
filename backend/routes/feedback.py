"""FastAPI route definitions for role-protected feedback CRUD, search, and analytics."""

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from backend import crud
from backend.auth import require_student, require_teacher
from backend.database import get_db
from backend.schemas import (
    DashboardStats,
    FeedbackCreate,
    FeedbackResponse,
    FeedbackStatusUpdate,
    FeedbackUpdate,
)

VALID_STATUSES = {"Submitted", "Reviewed"}

feedback_router = APIRouter(prefix="/feedback", tags=["Feedback"])
dashboard_router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@feedback_router.post(
    "",
    response_model=FeedbackResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit new course feedback (student only)",
)
def create_feedback_endpoint(
    payload: FeedbackCreate,
    current_student: dict[str, Any] = Depends(require_student),
    conn: sqlite3.Connection = Depends(get_db),
):
    if payload.student_usn.strip().lower() != current_student["student_usn"].strip().lower():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Students can only submit feedback under their own USN.",
        )

    scoped_payload = payload.model_copy(update={"student_usn": current_student["student_usn"]})
    try:
        return crud.create_feedback(conn, scoped_payload)
    except crud.DuplicateFeedbackError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@feedback_router.get(
    "/mine",
    response_model=list[FeedbackResponse],
    status_code=status.HTTP_200_OK,
    summary="Retrieve feedback submitted by the logged-in student",
)
def list_my_feedback_endpoint(
    current_student: dict[str, Any] = Depends(require_student),
    conn: sqlite3.Connection = Depends(get_db),
):
    return crud.get_feedback_for_student(conn, current_student["student_usn"])


@feedback_router.get(
    "",
    response_model=list[FeedbackResponse],
    status_code=status.HTTP_200_OK,
    summary="Retrieve all feedback records (teacher only)",
)
def list_feedback_endpoint(
    _: dict[str, Any] = Depends(require_teacher),
    conn: sqlite3.Connection = Depends(get_db),
):
    return crud.get_all_feedback(conn)


@feedback_router.get(
    "/search",
    response_model=list[FeedbackResponse],
    status_code=status.HTTP_200_OK,
    summary="Search and filter feedback records (teacher only)",
)
def search_feedback_endpoint(
    feedback_id: str | None = Query(
        default=None, description="Exact or partial Feedback ID (digits only)"
    ),
    student_usn: str | None = Query(
        default=None, description="Partial match for Student USN"
    ),
    course: str | None = Query(default=None, description="Partial match for Course"),
    comments: str | None = Query(default=None, description="Partial match for Comments"),
    rating: int | None = Query(default=None, ge=1, le=5, description="Filter by rating (1-5)"),
    feedback_status: str | None = Query(
        default=None,
        alias="status",
        description="Filter by status: Submitted or Reviewed",
    ),
    _: dict[str, Any] = Depends(require_teacher),
    conn: sqlite3.Connection = Depends(get_db),
):
    if feedback_id is not None and feedback_id.strip():
        cleaned_id = feedback_id.strip()
        if not cleaned_id.isdigit():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Feedback ID search must contain digits only.",
            )

    if feedback_status is not None and feedback_status.strip():
        cleaned_status = feedback_status.strip()
        if cleaned_status not in VALID_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Status filter must be either 'Submitted' or 'Reviewed'.",
            )
        feedback_status = cleaned_status
    else:
        feedback_status = None

    return crud.search_feedback(
        conn=conn,
        feedback_id=feedback_id,
        student_usn=student_usn,
        course=course,
        comments=comments,
        rating=rating,
        status=feedback_status,
    )


@feedback_router.get(
    "/{feedback_id}",
    response_model=FeedbackResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a single feedback record by ID (teacher only)",
)
def get_feedback_endpoint(
    feedback_id: int,
    _: dict[str, Any] = Depends(require_teacher),
    conn: sqlite3.Connection = Depends(get_db),
):
    if feedback_id <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Feedback ID must be a positive integer.",
        )
    record = crud.get_feedback_by_id(conn, feedback_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Feedback record with ID {feedback_id} was not found.",
        )
    return record


@feedback_router.put(
    "/{feedback_id}",
    response_model=FeedbackResponse,
    status_code=status.HTTP_403_FORBIDDEN,
    summary="Disabled: submitted feedback content cannot be edited by teachers",
)
def update_feedback_endpoint(
    feedback_id: int,
    payload: FeedbackUpdate,
    _: dict[str, Any] = Depends(require_teacher),
):
    del feedback_id, payload
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=(
            "Submitted feedback content cannot be edited by teachers. "
            "Use PATCH /feedback/{feedback_id}/status to update review status."
        ),
    )


@feedback_router.patch(
    "/{feedback_id}/status",
    response_model=FeedbackResponse,
    status_code=status.HTTP_200_OK,
    summary="Update only the review status of a feedback record (teacher only)",
)
def update_feedback_status_endpoint(
    feedback_id: int,
    payload: FeedbackStatusUpdate,
    _: dict[str, Any] = Depends(require_teacher),
    conn: sqlite3.Connection = Depends(get_db),
):
    if feedback_id <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Feedback ID must be a positive integer.",
        )
    updated = crud.update_feedback_status(conn, feedback_id, payload.status)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Feedback record with ID {feedback_id} was not found.",
        )
    return updated


@feedback_router.delete(
    "/{feedback_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a feedback record by ID (teacher only)",
)
def delete_feedback_endpoint(
    feedback_id: int,
    _: dict[str, Any] = Depends(require_teacher),
    conn: sqlite3.Connection = Depends(get_db),
):
    if feedback_id <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Feedback ID must be a positive integer.",
        )
    deleted = crud.delete_feedback(conn, feedback_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Feedback record with ID {feedback_id} was not found.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@dashboard_router.get(
    "/stats",
    response_model=DashboardStats,
    status_code=status.HTTP_200_OK,
    summary="Retrieve live dashboard statistics (teacher only)",
)
def dashboard_stats_endpoint(
    _: dict[str, Any] = Depends(require_teacher),
    conn: sqlite3.Connection = Depends(get_db),
):
    return crud.get_dashboard_stats(conn)
