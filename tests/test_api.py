"""Automated pytest suite for auth, RBAC, CRUD, search, analytics, and architecture rules."""

import ast
import re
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


def _register_student(
    client: TestClient,
    student_usn: str = "1MS22CS001",
    birthdate: str = "2004-05-14",
    id_card_number: str = "ID-2024-001",
) -> tuple[dict, dict[str, str]]:
    res = client.post(
        "/auth/student/register",
        json={
            "student_usn": student_usn,
            "birthdate": birthdate,
            "id_card_number": id_card_number,
        },
    )
    assert res.status_code == 201, res.text
    data = res.json()
    return data, {"Authorization": f"Bearer {data['access_token']}"}


def _register_teacher(
    client: TestClient,
    name: str = "Dr. Ananya Rao",
    email: str = "ananya@college.edu",
    password: str = "StrongPass123",
) -> tuple[dict, dict[str, str]]:
    res = client.post(
        "/auth/teacher/register",
        json={"name": name, "email": email, "password": password},
    )
    assert res.status_code == 201, res.text
    data = res.json()
    return data, {"Authorization": f"Bearer {data['access_token']}"}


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


def _submit_as_student(
    client: TestClient,
    student_usn: str,
    course: str,
    rating: int,
    comments: str,
) -> dict:
    """Register (or log in) a student and submit a feedback record."""
    id_card = f"CARD-{student_usn.upper()}"
    dob = "2004-03-10"
    reg = client.post(
        "/auth/student/register",
        json={"student_usn": student_usn, "birthdate": dob, "id_card_number": id_card},
    )
    if reg.status_code == 409:
        reg = client.post(
            "/auth/student/login",
            json={"student_usn": student_usn, "birthdate": dob, "id_card_number": id_card},
        )
    assert reg.status_code in (200, 201), reg.text
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    res = client.post(
        "/feedback",
        json=_sample_payload(student_usn, course, rating, comments),
        headers=headers,
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_health_and_root(client: TestClient):
    root_res = client.get("/")
    assert root_res.status_code == 200
    assert "docs" in root_res.json()

    health_res = client.get("/health")
    assert health_res.status_code == 200
    assert health_res.json() == {"status": "ok"}


def test_student_register_login_and_hashing(client: TestClient, test_db_path: Path):
    data, headers = _register_student(client, "1MS22CS001", "2004-05-14", "SECRET-ID-99")
    assert data["user"]["role"] == "student"
    assert data["user"]["student_usn"] == "1MS22CS001"

    # Secrets and tokens must never be stored in plaintext.
    conn = sqlite3.connect(str(test_db_path))
    stored_hash = conn.execute(
        "SELECT id_card_hash FROM students WHERE student_usn = '1MS22CS001'"
    ).fetchone()[0]
    stored_token = conn.execute("SELECT token_hash FROM sessions").fetchone()[0]
    conn.close()
    assert stored_hash != "SECRET-ID-99"
    assert stored_token != data["access_token"]

    # Duplicate registration rejected.
    dup = client.post(
        "/auth/student/register",
        json={"student_usn": "1ms22cs001", "birthdate": "2004-05-14", "id_card_number": "OTHER"},
    )
    assert dup.status_code == 409

    # Wrong birthdate or ID card rejected.
    bad_dob = client.post(
        "/auth/student/login",
        json={"student_usn": "1MS22CS001", "birthdate": "2004-05-15", "id_card_number": "SECRET-ID-99"},
    )
    assert bad_dob.status_code == 401
    bad_id = client.post(
        "/auth/student/login",
        json={"student_usn": "1MS22CS001", "birthdate": "2004-05-14", "id_card_number": "WRONG"},
    )
    assert bad_id.status_code == 401

    # Valid login + /auth/me + logout invalidation.
    login = client.post(
        "/auth/student/login",
        json={"student_usn": "1ms22cs001", "birthdate": "2004-05-14", "id_card_number": "SECRET-ID-99"},
    )
    assert login.status_code == 200
    me = client.get("/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["student_usn"] == "1MS22CS001"

    logout = client.post("/auth/logout", headers=headers)
    assert logout.status_code == 204
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_teacher_register_login_and_hashing(client: TestClient, test_db_path: Path):
    data, headers = _register_teacher(client, "Dr. Ananya Rao", "ananya@college.edu", "MySecret#1")
    assert data["user"]["role"] == "teacher"
    assert data["user"]["email"] == "ananya@college.edu"

    conn = sqlite3.connect(str(test_db_path))
    pw_hash = conn.execute(
        "SELECT password_hash FROM teachers WHERE email = 'ananya@college.edu'"
    ).fetchone()[0]
    conn.close()
    assert pw_hash != "MySecret#1"

    # Duplicate email rejected.
    dup = client.post(
        "/auth/teacher/register",
        json={"name": "Someone Else", "email": "ANANYA@college.edu", "password": "Password123"},
    )
    assert dup.status_code == 409

    # Wrong name / password rejected.
    bad_name = client.post(
        "/auth/teacher/login",
        json={"name": "Wrong Name", "email": "ananya@college.edu", "password": "MySecret#1"},
    )
    assert bad_name.status_code == 401
    bad_pw = client.post(
        "/auth/teacher/login",
        json={"name": "Dr. Ananya Rao", "email": "ananya@college.edu", "password": "WrongPassword"},
    )
    assert bad_pw.status_code == 401

    # Valid login works case-insensitively on name and email.
    ok = client.post(
        "/auth/teacher/login",
        json={"name": "dr. ananya rao", "email": "ANANYA@college.edu", "password": "MySecret#1"},
    )
    assert ok.status_code == 200
    assert client.get("/auth/me", headers=headers).status_code == 200


def test_role_based_access_control(client: TestClient):
    # Unauthenticated calls fail with 401.
    assert client.post("/feedback", json=_sample_payload()).status_code == 401
    assert client.get("/feedback/mine").status_code == 401
    assert client.get("/feedback").status_code == 401
    assert client.get("/feedback/search").status_code == 401
    assert client.get("/dashboard/stats").status_code == 401

    _, s1_headers = _register_student(client, "1MS22CS001", "2004-01-01", "ID1")
    _, s2_headers = _register_student(client, "1MS22CS002", "2004-02-02", "ID2")
    _, t_headers = _register_teacher(client)

    # Student cannot spoof another USN.
    spoof = client.post(
        "/feedback",
        json=_sample_payload("1MS22CS002", "OS", 5, "Spoof attempt"),
        headers=s1_headers,
    )
    assert spoof.status_code == 403

    # Each student submits own feedback and sees only their own rows.
    rec1 = client.post(
        "/feedback",
        json=_sample_payload("1MS22CS001", "DBMS", 5, "Great DBMS"),
        headers=s1_headers,
    ).json()
    client.post(
        "/feedback",
        json=_sample_payload("1MS22CS002", "OS", 4, "Good OS"),
        headers=s2_headers,
    )
    mine_s1 = client.get("/feedback/mine", headers=s1_headers).json()
    assert len(mine_s1) == 1
    assert mine_s1[0]["student_usn"] == "1MS22CS001"

    # Students are blocked from teacher-only routes.
    assert client.get("/feedback", headers=s1_headers).status_code == 403
    assert client.get("/feedback/search", headers=s1_headers).status_code == 403
    assert client.get(f"/feedback/{rec1['id']}", headers=s1_headers).status_code == 403
    assert client.get("/dashboard/stats", headers=s1_headers).status_code == 403
    assert (
        client.put(
            f"/feedback/{rec1['id']}",
            json={**_sample_payload("1MS22CS001", "DBMS", 3, "Edit attempt"), "status": "Reviewed"},
            headers=s1_headers,
        ).status_code
        == 403
    )
    assert client.delete(f"/feedback/{rec1['id']}", headers=s1_headers).status_code == 403

    # Teachers are blocked from student-only submission routes and allowed full read/manage access.
    assert (
        client.post("/feedback", json=_sample_payload("1MS22CS001", "CN", 5, "Nope"), headers=t_headers).status_code
        == 403
    )
    assert client.get("/feedback/mine", headers=t_headers).status_code == 403
    assert len(client.get("/feedback", headers=t_headers).json()) == 2


def test_create_and_read_feedback(client: TestClient):
    _, s_headers = _register_student(client)
    _, t_headers = _register_teacher(client)

    create_res = client.post("/feedback", json=_sample_payload(), headers=s_headers)
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["id"] == 1
    assert created["student_usn"] == "1MS22CS001"
    assert created["course"] == "Database Management Systems"
    assert created["rating"] == 5
    assert created["status"] == "Submitted"
    assert created["created_at"]
    assert created["updated_at"]

    list_res = client.get("/feedback", headers=t_headers)
    assert list_res.status_code == 200
    assert len(list_res.json()) == 1

    get_res = client.get(f"/feedback/{created['id']}", headers=t_headers)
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

    init_db()

    conn = sqlite3.connect(str(test_db_path))
    count = conn.execute("SELECT COUNT(*) FROM feedback").fetchone()[0]
    tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    conn.close()
    assert count == 1
    assert {"feedback", "students", "teachers", "sessions"}.issubset(tables)


def test_database_constraints_enforced(test_db_path: Path):
    conn = sqlite3.connect(str(test_db_path))
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO feedback (student_usn, course, rating, comments) VALUES ('1MS22CS010', 'DBMS', 6, 'Bad')"
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO feedback (student_usn, course, rating, comments, status) VALUES ('1MS22CS011', 'DBMS', 4, 'Bad', 'Approved')"
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO feedback (student_usn, course, rating, comments) VALUES ('   ', 'DBMS', 4, 'Blank')"
            )
        conn.execute(
            "INSERT INTO feedback (student_usn, course, rating, comments) VALUES ('1MS22CS012', 'Software Engineering', 5, 'First')"
        )
        conn.commit()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO feedback (student_usn, course, rating, comments) VALUES ('1ms22cs012', 'software engineering', 3, 'Dup')"
            )
    finally:
        conn.close()


def test_duplicate_feedback_rejected_on_create(client: TestClient):
    _, s_headers = _register_student(client)
    res1 = client.post("/feedback", json=_sample_payload(), headers=s_headers)
    assert res1.status_code == 201

    res2 = client.post("/feedback", json=_sample_payload(), headers=s_headers)
    assert res2.status_code == 409
    assert "already exists" in res2.json()["detail"].lower()

    res3 = client.post(
        "/feedback",
        json=_sample_payload(
            student_usn="  1ms22cs001  ",
            course="  database management systems ",
            rating=3,
            comments="Trying duplicate submission",
        ),
        headers=s_headers,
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
    _, s_headers = _register_student(client)
    payload = _sample_payload()
    payload[field] = bad_value
    res = client.post("/feedback", json=payload, headers=s_headers)
    assert res.status_code == 422


@pytest.mark.parametrize("bad_rating", [0, 6, -2, 3.5, "invalid", True])
def test_invalid_rating_rejected(client: TestClient, bad_rating):
    _, s_headers = _register_student(client)
    res = client.post("/feedback", json=_sample_payload(rating=bad_rating), headers=s_headers)
    assert res.status_code == 422


def test_update_status_only_and_content_edit_forbidden(client: TestClient):
    _, t_headers = _register_teacher(client)
    created = _submit_as_student(
        client, "1MS22CS001", "Database Management Systems", 5, "Initial comment."
    )
    record_id = created["id"]

    # Teachers CANNOT edit submitted feedback content via PUT.
    edit_attempt = client.put(
        f"/feedback/{record_id}",
        json={
            "student_usn": "1MS22CS001",
            "course": "Database Management Systems",
            "rating": 1,
            "comments": "Tampered comment",
            "status": "Reviewed",
        },
        headers=t_headers,
    )
    assert edit_attempt.status_code == 403
    assert "cannot be edited" in edit_attempt.json()["detail"].lower()

    # Original feedback content stays untouched.
    fetched = client.get(f"/feedback/{record_id}", headers=t_headers).json()
    assert fetched["rating"] == 5
    assert fetched["comments"] == "Initial comment."

    # Teachers CAN update review status via PATCH /feedback/{id}/status.
    time.sleep(1.1)
    res_reviewed = client.patch(
        f"/feedback/{record_id}/status",
        json={"status": "Reviewed"},
        headers=t_headers,
    )
    assert res_reviewed.status_code == 200
    reviewed = res_reviewed.json()
    assert reviewed["status"] == "Reviewed"
    assert reviewed["rating"] == 5
    assert reviewed["comments"] == "Initial comment."
    assert reviewed["updated_at"] != created["created_at"]

    res_submitted = client.patch(
        f"/feedback/{record_id}/status",
        json={"status": "Submitted"},
        headers=t_headers,
    )
    assert res_submitted.status_code == 200
    assert res_submitted.json()["status"] == "Submitted"


def test_status_endpoint_validation_and_rbac(client: TestClient):
    _, s_headers = _register_student(client, "1MS22CS001", "2004-01-01", "ID1")
    _, t_headers = _register_teacher(client)
    rec = client.post(
        "/feedback",
        json=_sample_payload("1MS22CS001", "DBMS", 5, "Great"),
        headers=s_headers,
    ).json()

    # Students cannot update status.
    assert (
        client.patch(
            f"/feedback/{rec['id']}/status",
            json={"status": "Reviewed"},
            headers=s_headers,
        ).status_code
        == 403
    )

    # Invalid status value rejected.
    assert (
        client.patch(
            f"/feedback/{rec['id']}/status",
            json={"status": "Approved"},
            headers=t_headers,
        ).status_code
        == 422
    )

    # Missing ID returns 404.
    assert (
        client.patch(
            "/feedback/9999/status",
            json={"status": "Reviewed"},
            headers=t_headers,
        ).status_code
        == 404
    )


def test_delete_feedback_and_not_found(client: TestClient):
    _, t_headers = _register_teacher(client)
    created = _submit_as_student(client, "1MS22CS001", "DBMS", 5, "To delete")
    record_id = created["id"]

    del_res = client.delete(f"/feedback/{record_id}", headers=t_headers)
    assert del_res.status_code == 204
    assert del_res.text == ""

    assert client.get(f"/feedback/{record_id}", headers=t_headers).status_code == 404
    assert client.delete(f"/feedback/{record_id}", headers=t_headers).status_code == 404
    assert (
        client.patch(
            f"/feedback/{record_id}/status",
            json={"status": "Reviewed"},
            headers=t_headers,
        ).status_code
        == 404
    )
    assert client.get("/feedback/0", headers=t_headers).status_code == 400
    assert client.get("/feedback/notanumber", headers=t_headers).status_code == 422


def test_search_and_combined_filters(client: TestClient):
    _, t_headers = _register_teacher(client)
    rows = [
        ("1MS22CS001", "Software Engineering", 5, "Excellent lab sessions"),
        ("1MS22CS002", "Software Testing", 4, "Good practical coverage"),
        ("1MS22IS010", "Database Systems", 3, "Needs more SQL examples"),
        ("1MS22EC020", "Digital Circuits", 2, "Pacing felt too fast"),
    ]
    created_ids = [_submit_as_student(client, *item)["id"] for item in rows]

    client.patch(
        f"/feedback/{created_ids[1]}/status",
        json={"status": "Reviewed"},
        headers=t_headers,
    )

    assert len(client.get("/feedback/search", params={"feedback_id": str(created_ids[2])}, headers=t_headers).json()) == 1
    assert len(client.get("/feedback/search", params={"student_usn": "cs00"}, headers=t_headers).json()) == 2
    assert len(client.get("/feedback/search", params={"course": "software"}, headers=t_headers).json()) == 2
    assert len(client.get("/feedback/search", params={"comments": "sql"}, headers=t_headers).json()) == 1

    combined = client.get(
        "/feedback/search",
        params={"course": "Software", "rating": 4, "status": "Reviewed"},
        headers=t_headers,
    )
    assert combined.status_code == 200
    assert len(combined.json()) == 1
    assert combined.json()[0]["student_usn"] == "1MS22CS002"

    assert client.get("/feedback/search", params={"course": "Quantum"}, headers=t_headers).json() == []
    assert client.get("/feedback/search", params={"feedback_id": "abc"}, headers=t_headers).status_code == 400
    assert client.get("/feedback/search", params={"status": "Pending"}, headers=t_headers).status_code == 400
    assert client.get("/feedback/search", params={"rating": 9}, headers=t_headers).status_code == 422
    assert client.get("/feedback/search", params={"course": "' OR '1'='1"}, headers=t_headers).json() == []
    assert client.get("/feedback/search", params={"comments": "%"}, headers=t_headers).json() == []


def test_dashboard_stats_empty_and_populated(client: TestClient):
    _, t_headers = _register_teacher(client)
    assert client.get("/dashboard/stats", headers=t_headers).json() == {
        "total_feedback": 0,
        "submitted_count": 0,
        "reviewed_count": 0,
        "review_rate": 0.0,
        "average_rating": 0.0,
        "rating_distribution": {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0},
        "course_stats": [],
        "trend_points": [],
        "total_sparkline": [],
        "submitted_sparkline": [],
        "reviewed_sparkline": [],
        "avg_rating_sparkline": [],
    }

    r1 = _submit_as_student(client, "1MS22CS001", "Course A", 5, "Great")
    _submit_as_student(client, "1MS22CS002", "Course B", 4, "Good")
    r3 = _submit_as_student(client, "1MS22CS003", "Course C", 2, "Fair")

    client.patch(
        f"/feedback/{r1['id']}/status",
        json={"status": "Reviewed"},
        headers=t_headers,
    )

    stats = client.get("/dashboard/stats", headers=t_headers).json()
    assert stats["total_feedback"] == 3
    assert stats["submitted_count"] == 2
    assert stats["reviewed_count"] == 1
    assert stats["review_rate"] == 33.3
    assert stats["average_rating"] == 3.67
    assert stats["rating_distribution"] == {"1": 0, "2": 1, "3": 0, "4": 1, "5": 1}
    assert len(stats["course_stats"]) == 3
    assert stats["course_stats"][0]["course"] == "Course A"
    assert len(stats["trend_points"]) == 3
    assert stats["total_sparkline"] == [1, 2, 3]

    client.delete(f"/feedback/{r3['id']}", headers=t_headers)
    stats_after = client.get("/dashboard/stats", headers=t_headers).json()
    assert stats_after["total_feedback"] == 2
    assert stats_after["review_rate"] == 50.0
    assert stats_after["average_rating"] == 4.5
    assert stats_after["rating_distribution"]["2"] == 0


def test_frontend_does_not_access_sqlite_directly():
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
