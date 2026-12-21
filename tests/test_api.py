"""Automated pytest suite for the Course Feedback Collector API and architecture rules."""

import sqlite3
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.database import init_db
from backend.main import app


@pytest.fixture()
def test_db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Provide an isolated temporary SQLite database for each test."""
    db_file = tmp_path / "test_feedback.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    init_db()
    return db_file


@pytest.fixture()
def client(test_db_path: Path):
    """Return a FastAPI TestClient wired to the isolated temporary database."""
    with TestClient(app) as test_client:
        yield test_client


def _sample_payload(
    student_usn: str = "1MS22CS001",
    course: str = "Database Management Systems",
    rating: int = 5,
    comments: str = "Clear explanations and helpful lab exercises.",
) -> dict:
    return {
        "student_usn": student_usn,
        "course": course,
        "rating": rating,
        "comments": comments,
    }


def test_health_and_root(client: TestClient):
    root_res = client.get("/")
    assert root_res.status_code == 200
    assert "docs" in root_res.json()

    health_res = client.get("/health")
    assert health_res.status_code == 200
    assert health_res.json() == {"status": "ok"}


def test_create_and_read_feedback(client: TestClient):
    create_res = client.post("/feedback", json=_sample_payload())
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["id"] == 1
    assert created["student_usn"] == "1MS22CS001"
    assert created["course"] == "Database Management Systems"
    assert created["rating"] == 5
    assert created["comments"] == "Clear explanations and helpful lab exercises."
    assert created["status"] == "Submitted"
    assert created["created_at"]
    assert created["updated_at"]

    list_res = client.get("/feedback")
    assert list_res.status_code == 200
    assert len(list_res.json()) == 1

    get_res = client.get(f"/feedback/{created['id']}")
    assert get_res.status_code == 200
    assert get_res.json()["id"] == created["id"]


def test_init_db_preserves_existing_records(test_db_path: Path):
    conn = sqlite3.connect(str(test_db_path))
    conn.execute(
        """
        INSERT INTO feedback (student_usn, course, rating, comments, status)
        VALUES ('1MS22CS099', 'Operating Systems', 4, 'Well structured.', 'Submitted')
        """
    )
    conn.commit()
    conn.close()

    # Running init_db again must not wipe existing rows.
    init_db()

    conn = sqlite3.connect(str(test_db_path))
    count = conn.execute("SELECT COUNT(*) FROM feedback").fetchone()[0]
    conn.close()
    assert count == 1


def test_database_constraints_enforced(test_db_path: Path):
    conn = sqlite3.connect(str(test_db_path))
    try:
        # Invalid rating
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO feedback (student_usn, course, rating, comments)
                VALUES ('1MS22CS010', 'DBMS', 6, 'Invalid rating test')
                """
            )

        # Invalid status
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO feedback (student_usn, course, rating, comments, status)
                VALUES ('1MS22CS011', 'DBMS', 4, 'Invalid status test', 'Approved')
                """
            )

        # Whitespace-only mandatory field
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO feedback (student_usn, course, rating, comments)
                VALUES ('   ', 'DBMS', 4, 'Blank USN')
                """
            )

        # Unique(student_usn, course) case-insensitive
        conn.execute(
            """
            INSERT INTO feedback (student_usn, course, rating, comments)
            VALUES ('1MS22CS012', 'Software Engineering', 5, 'First entry')
            """
        )
        conn.commit()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO feedback (student_usn, course, rating, comments)
                VALUES ('1ms22cs012', 'software engineering', 3, 'Duplicate entry')
                """
            )
    finally:
        conn.close()


def test_duplicate_feedback_rejected_on_create(client: TestClient):
    res1 = client.post("/feedback", json=_sample_payload())
    assert res1.status_code == 201

    # Exact duplicate
    res2 = client.post("/feedback", json=_sample_payload())
    assert res2.status_code == 409
    assert "already exists" in res2.json()["detail"].lower()

    # Case-insensitive duplicate with extra whitespace
    res3 = client.post(
        "/feedback",
        json=_sample_payload(
            student_usn="  1ms22cs001  ",
            course="  database management systems ",
            rating=3,
            comments="Trying duplicate submission",
        ),
    )
    assert res3.status_code == 409


@pytest.mark.parametrize(
    "field,bad_value",
    [
        ("student_usn", ""),
        ("student_usn", "   \t\n  "),
        ("course", ""),
        ("course", "   "),
        ("comments", ""),
        ("comments", "   "),
    ],
)
def test_empty_and_whitespace_fields_rejected(client: TestClient, field: str, bad_value: str):
    payload = _sample_payload()
    payload[field] = bad_value
    res = client.post("/feedback", json=payload)
    assert res.status_code == 422


@pytest.mark.parametrize("bad_rating", [0, 6, -2, 3.5, "invalid", True])
def test_invalid_rating_rejected(client: TestClient, bad_rating):
    payload = _sample_payload(rating=bad_rating)
    res = client.post("/feedback", json=payload)
    assert res.status_code == 422


def test_update_feedback_and_status_toggle(client: TestClient):
    created = client.post("/feedback", json=_sample_payload()).json()
    record_id = created["id"]
    time.sleep(1.1)  # Ensure SQLite second-resolution CURRENT_TIMESTAMP advances

    update_payload = {
        "student_usn": "1MS22CS001",
        "course": "Database Management Systems",
        "rating": 4,
        "comments": "Updated review comment.",
        "status": "Reviewed",
    }
    res_reviewed = client.put(f"/feedback/{record_id}", json=update_payload)
    assert res_reviewed.status_code == 200
    reviewed = res_reviewed.json()
    assert reviewed["rating"] == 4
    assert reviewed["comments"] == "Updated review comment."
    assert reviewed["status"] == "Reviewed"
    assert reviewed["updated_at"] != created["created_at"]

    # Toggle Reviewed back to Submitted
    update_payload["status"] = "Submitted"
    res_submitted = client.put(f"/feedback/{record_id}", json=update_payload)
    assert res_submitted.status_code == 200
    assert res_submitted.json()["status"] == "Submitted"


def test_update_rejects_invalid_status_and_duplicate(client: TestClient):
    rec1 = client.post(
        "/feedback", json=_sample_payload("1MS22CS001", "DBMS", 5, "Great")
    ).json()
    rec2 = client.post(
        "/feedback", json=_sample_payload("1MS22CS002", "Operating Systems", 4, "Good")
    ).json()

    bad_status_res = client.put(
        f"/feedback/{rec1['id']}",
        json={
            "student_usn": rec1["student_usn"],
            "course": rec1["course"],
            "rating": 5,
            "comments": "Great",
            "status": "Approved",
        },
    )
    assert bad_status_res.status_code == 422

    conflict_res = client.put(
        f"/feedback/{rec2['id']}",
        json={
            "student_usn": "1MS22CS001",
            "course": "DBMS",
            "rating": 4,
            "comments": "Trying to collide",
            "status": "Reviewed",
        },
    )
    assert conflict_res.status_code == 409


def test_delete_feedback_and_not_found(client: TestClient):
    created = client.post("/feedback", json=_sample_payload()).json()
    record_id = created["id"]

    del_res = client.delete(f"/feedback/{record_id}")
    assert del_res.status_code == 204
    assert del_res.text == ""

    assert client.get(f"/feedback/{record_id}").status_code == 404
    assert client.delete(f"/feedback/{record_id}").status_code == 404
    assert (
        client.put(
            f"/feedback/{record_id}",
            json={
                "student_usn": "1MS22CS001",
                "course": "DBMS",
                "rating": 3,
                "comments": "Missing record update",
                "status": "Submitted",
            },
        ).status_code
        == 404
    )
    assert client.get("/feedback/0").status_code == 400
    assert client.get("/feedback/notanumber").status_code == 422


def test_search_and_combined_filters(client: TestClient):
    records = [
        _sample_payload("1MS22CS001", "Software Engineering", 5, "Excellent lab sessions"),
        _sample_payload("1MS22CS002", "Software Testing", 4, "Good practical coverage"),
        _sample_payload("1MS22IS010", "Database Systems", 3, "Needs more SQL examples"),
        _sample_payload("1MS22EC020", "Digital Circuits", 2, "Pacing felt too fast"),
    ]
    created_ids = [client.post("/feedback", json=item).json()["id"] for item in records]

    # Mark second record Reviewed
    client.put(
        f"/feedback/{created_ids[1]}",
        json={**records[1], "status": "Reviewed"},
    )

    # Partial feedback_id
    res_id = client.get("/feedback/search", params={"feedback_id": str(created_ids[2])})
    assert res_id.status_code == 200
    assert len(res_id.json()) == 1
    assert res_id.json()[0]["student_usn"] == "1MS22IS010"

    # Partial student_usn (case-insensitive)
    res_usn = client.get("/feedback/search", params={"student_usn": "cs00"})
    assert res_usn.status_code == 200
    assert len(res_usn.json()) == 2

    # Partial course
    res_course = client.get("/feedback/search", params={"course": "software"})
    assert res_course.status_code == 200
    assert len(res_course.json()) == 2

    # Partial comments
    res_comments = client.get("/feedback/search", params={"comments": "sql"})
    assert res_comments.status_code == 200
    assert len(res_comments.json()) == 1

    # Filter by rating and status combined with course search
    res_combined = client.get(
        "/feedback/search",
        params={"course": "Software", "rating": 4, "status": "Reviewed"},
    )
    assert res_combined.status_code == 200
    assert len(res_combined.json()) == 1
    assert res_combined.json()[0]["student_usn"] == "1MS22CS002"

    # No matching records
    res_empty = client.get("/feedback/search", params={"course": "Quantum Computing"})
    assert res_empty.status_code == 200
    assert res_empty.json() == []

    # Invalid query params
    assert client.get("/feedback/search", params={"feedback_id": "abc"}).status_code == 400
    assert client.get("/feedback/search", params={"status": "Pending"}).status_code == 400
    assert client.get("/feedback/search", params={"rating": 9}).status_code == 422

    # SQL injection payload and LIKE wildcards are matched literally
    res_sqli = client.get("/feedback/search", params={"course": "' OR '1'='1"})
    assert res_sqli.status_code == 200
    assert res_sqli.json() == []

    res_wildcard = client.get("/feedback/search", params={"comments": "%"})
    assert res_wildcard.status_code == 200
    assert res_wildcard.json() == []


def test_dashboard_stats_empty_and_populated(client: TestClient):
    empty_stats = client.get("/dashboard/stats").json()
    assert empty_stats == {
        "total_feedback": 0,
        "submitted_count": 0,
        "reviewed_count": 0,
        "average_rating": 0.0,
        "rating_distribution": {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0},
    }

    r1 = client.post("/feedback", json=_sample_payload("1MS22CS001", "Course A", 5, "Great")).json()
    client.post("/feedback", json=_sample_payload("1MS22CS002", "Course B", 4, "Good"))
    r3 = client.post("/feedback", json=_sample_payload("1MS22CS003", "Course C", 2, "Fair")).json()

    client.put(
        f"/feedback/{r1['id']}",
        json={
            "student_usn": "1MS22CS001",
            "course": "Course A",
            "rating": 5,
            "comments": "Great",
            "status": "Reviewed",
        },
    )

    stats = client.get("/dashboard/stats").json()
    assert stats["total_feedback"] == 3
    assert stats["submitted_count"] == 2
    assert stats["reviewed_count"] == 1
    assert stats["average_rating"] == 3.67
    assert stats["rating_distribution"] == {"1": 0, "2": 1, "3": 0, "4": 1, "5": 1}

    client.delete(f"/feedback/{r3['id']}")
    stats_after_delete = client.get("/dashboard/stats").json()
    assert stats_after_delete["total_feedback"] == 2
    assert stats_after_delete["average_rating"] == 4.5
    assert stats_after_delete["rating_distribution"]["2"] == 0


def test_frontend_does_not_access_sqlite_directly():
    import ast
    import re

    app_path = Path(__file__).resolve().parent.parent / "frontend" / "app.py"
    assert app_path.exists(), "frontend/app.py must exist."
    source = app_path.read_text(encoding="utf-8")

    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "sqlite" not in alias.name.lower()
                assert "sqlalchemy" not in alias.name.lower()
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert "sqlite" not in node.module.lower()
            assert "sqlalchemy" not in node.module.lower()

    lowered = source.lower()
    assert "feedback.db" not in lowered
    assert re.search(r"\bselect\b.+\bfrom\b", lowered) is None
    assert "insert into" not in lowered
    assert "delete from" not in lowered
    assert re.search(r"\bupdate\s+feedback\s+set\b", lowered) is None
