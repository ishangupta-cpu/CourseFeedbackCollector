"""FastAPI application entry point for the Course Feedback Collector."""

import logging
import sqlite3
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.database import init_db
from backend.routes.auth import auth_router
from backend.routes.feedback import dashboard_router, feedback_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize SQLite schema on startup without resetting existing records."""
    init_db()
    yield


app = FastAPI(
    title="Course Feedback Collector API",
    description=(
        "REST API backend with student and teacher authentication for managing "
        "student course feedback, review status, search/filtering, and dashboard analytics."
    ),
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8501",
        "http://127.0.0.1:8501",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(sqlite3.Error)
async def sqlite_exception_handler(_: Request, exc: sqlite3.Error) -> JSONResponse:
    logger.exception("SQLite error occurred: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "A database error occurred while processing the request."},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled server error: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "An unexpected server error occurred. Please try again later."},
    )


app.include_router(auth_router)
app.include_router(feedback_router)
app.include_router(dashboard_router)


@app.get("/", tags=["Health"], summary="API welcome endpoint")
def root():
    return {
        "message": "Course Feedback Collector API is running.",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health", tags=["Health"], summary="Health check endpoint")
def health_check():
    return {"status": "ok"}
