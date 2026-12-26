"""FastAPI authentication routes for student and teacher login portals."""

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status

from backend import crud
from backend.auth import extract_bearer_token, get_current_user
from backend.database import get_db
from backend.schemas import (
    AuthResponse,
    StudentAuthRequest,
    TeacherLoginRequest,
    TeacherRegisterRequest,
    UserInfo,
)

auth_router = APIRouter(prefix="/auth", tags=["Authentication"])


@auth_router.post(
    "/student/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new student account",
)
def student_register_endpoint(
    payload: StudentAuthRequest,
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        return crud.register_student(conn, payload)
    except crud.DuplicateAccountError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@auth_router.post(
    "/student/login",
    response_model=AuthResponse,
    status_code=status.HTTP_200_OK,
    summary="Log in as a student (USN, birthdate, ID card number)",
)
def student_login_endpoint(
    payload: StudentAuthRequest,
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        return crud.login_student(conn, payload)
    except crud.InvalidCredentialsError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc


@auth_router.post(
    "/teacher/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new teacher account",
)
def teacher_register_endpoint(
    payload: TeacherRegisterRequest,
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        return crud.register_teacher(conn, payload)
    except crud.DuplicateAccountError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@auth_router.post(
    "/teacher/login",
    response_model=AuthResponse,
    status_code=status.HTTP_200_OK,
    summary="Log in as a teacher (name, email, password)",
)
def teacher_login_endpoint(
    payload: TeacherLoginRequest,
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        return crud.login_teacher(conn, payload)
    except crud.InvalidCredentialsError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc


@auth_router.get(
    "/me",
    response_model=UserInfo,
    status_code=status.HTTP_200_OK,
    summary="Get the currently authenticated user profile",
)
def auth_me_endpoint(current_user: dict[str, Any] = Depends(get_current_user)):
    return current_user


@auth_router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Invalidate the current session token",
)
def logout_endpoint(
    authorization: str | None = Header(default=None),
    conn: sqlite3.Connection = Depends(get_db),
):
    raw_token = extract_bearer_token(authorization)
    crud.delete_session(conn, raw_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
