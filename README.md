# Course Feedback Collector

A full-stack digital course feedback management application built with **Streamlit**, **FastAPI**, and **SQLite** using a strict three-layer REST architecture.

---

## 1. Project Overview & Business Problem

When student feedback is collected and tracked manually using paper forms or spreadsheets, institutions face:

- Data entry errors and missing mandatory fields.
- Duplicate feedback submissions from the same student for the same course.
- Delays in reviewing feedback and tracking whether action has been taken.
- Lost or hard-to-search historical records.
- No live summary statistics for academic decision-making.

**Course Feedback Collector** replaces manual tracking with a reliable local web application backed by a REST API and persistent SQLite database.

---

## 2. Objectives

- Collect structured student course feedback digitally with strict validation.
- Enforce one feedback entry per student per course.
- Provide full Create, Read, Update, and Delete (CRUD) workflows.
- Enable combined partial text search and exact filtering by rating and status.
- Track review status (`Submitted` and `Reviewed`).
- Present live, database-backed dashboard statistics and visualizations.
- Maintain a clean, understandable architecture suitable for academic demonstration and viva.

---

## 3. Features

### Authentication & Role-Based Portals
- **Student Portal** (`Student USN`, `Birthdate`, `ID card number` — Sign In & Create Account):
  - **Submit Feedback:** Submit course feedback locked to the logged-in student's USN, integer rating (`1`–`5`), blank/whitespace rejection, duplicate rejection (`409`), `Submitting` status while composing that updates to `Submitted` upon submission, and automatic form reset after success.
  - **My Feedback:** View only the logged-in student's own submitted feedback and its current review status.
- **Teacher Portal** (`Name`, `Email`, `Password` — Sign In & Create Account):
  - **Dashboard:** Bento analytics grid featuring KPI cards with live sparklines, a glowing gradient rating distribution bar chart, a rounded-cap review completion arc gauge, a rounded-pad status donut chart, a horizontal gradient course-rating bar chart, a smooth gradient satisfaction trend area spline, and a recent feedback table with inline rating progress bars.
  - **All Feedback:** Clean tabular view displaying `ID`, `Student USN`, `Course`, `Rating`, `Comments`, `Status`, `Created At`, and `Updated At`, with empty-state handling and refresh button.
  - **Manage Feedback (Read-Only Review & Delete):** Submitted student feedback content is strictly read-only for teachers (`PUT /feedback/{id}` returns `403`). Teachers can toggle review status (`Submitted` ↔ `Reviewed`) via `PATCH /feedback/{id}/status` and delete records only after explicit confirmation.
  - **Search & Filter:** Server-side partial text matching (`Feedback ID`, `Student USN`, `Course`, `Comments`) combined with exact `Rating` and `Status` filters, active filter summary, clear-filters button, and empty-match state.
- **Security:** Passwords, student ID card numbers, and session tokens are salted/hashed with Python stdlib `hashlib` (`PBKDF2-HMAC-SHA256` & `SHA-256`) on the FastAPI backend. No credentials are hardcoded in source code.
- **API Documentation:** Interactive FastAPI Swagger UI available at `/docs`.

---

## 4. Technology Stack

| Layer | Technology |
| --- | --- |
| Language | Python 3 |
| Frontend | Streamlit |
| Backend / REST API | FastAPI + Uvicorn |
| Validation | Pydantic |
| HTTP Client (Frontend → Backend) | `requests` |
| Database | SQLite (`feedback.db` via stdlib `sqlite3`) |
| Automated Testing | `pytest` + `httpx` (FastAPI `TestClient`) |
| Version Control | Git |

No external AI APIs, cloud services, paid APIs, or internet connection are required during normal execution.

---

## 5. Three-Layer Architecture

```text
+-----------------------------------+
|        Streamlit Frontend         |
|         (frontend/app.py)         |
+-----------------------------------+
                 |
                 | HTTP Requests (requests)
                 v
+-----------------------------------+
|        FastAPI REST Backend       |
|   (backend/main.py & routes/)     |
|  Pydantic Validation + Business   |
|  Logic + Parameterized Queries    |
+-----------------------------------+
                 |
                 | SQLite Operations (sqlite3)
                 v
+-----------------------------------+
|    SQLite Database (feedback.db)  |
+-----------------------------------+
```

**Strict architectural guarantees:**

1. All database operations happen exclusively through FastAPI.
2. Streamlit never imports `sqlite3`, opens `feedback.db`, or executes SQL.
3. Streamlit communicates with FastAPI exclusively over HTTP (`http://127.0.0.1:8000` by default, overridable via `API_BASE_URL`).
4. Automated tests isolate the database using the `DATABASE_PATH` environment variable so `feedback.db` is never overwritten or wiped.

---

## 6. Database Schema (`feedback.db`)

Table: `feedback`

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` |
| `student_usn` | `TEXT` | `NOT NULL COLLATE NOCASE CHECK (length(trim(student_usn)) > 0)` |
| `course` | `TEXT` | `NOT NULL COLLATE NOCASE CHECK (length(trim(course)) > 0)` |
| `rating` | `INTEGER` | `NOT NULL CHECK (rating BETWEEN 1 AND 5)` |
| `comments` | `TEXT` | `NOT NULL CHECK (length(trim(comments)) > 0)` |
| `status` | `TEXT` | `NOT NULL DEFAULT 'Submitted' CHECK (status IN ('Submitted', 'Reviewed'))` |
| `created_at` | `TIMESTAMP` | `DEFAULT CURRENT_TIMESTAMP` |
| `updated_at` | `TIMESTAMP` | `DEFAULT CURRENT_TIMESTAMP` |

Table constraint: `UNIQUE(student_usn, course)` (case-insensitive via `COLLATE NOCASE`).

Authentication tables (created automatically on startup without touching existing `feedback` rows):

- `students`: `id`, `student_usn` (`UNIQUE COLLATE NOCASE`), `birthdate`, `id_card_hash`, `id_card_salt`, `created_at`
- `teachers`: `id`, `name`, `email` (`UNIQUE COLLATE NOCASE`), `password_hash`, `password_salt`, `created_at`
- `sessions`: `token_hash` (`PRIMARY KEY`), `role` (`'student'` / `'teacher'`), `user_id`, `created_at`

All tables are created automatically on FastAPI startup using `CREATE TABLE IF NOT EXISTS`, preserving all existing records.

---

## 7. REST API Endpoints

| Method | Endpoint | Access | Purpose | Success Code | Error Codes |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/` | Public | API welcome message | `200` | — |
| `GET` | `/health` | Public | Backend health check | `200` | — |
| `POST` | `/auth/student/register` | Public | Register student account (USN, birthdate, ID card number) | `201` | `409`, `422`, `500` |
| `POST` | `/auth/student/login` | Public | Sign in as student | `200` | `401`, `422`, `500` |
| `POST` | `/auth/teacher/register` | Public | Register teacher account (name, email, password) | `201` | `409`, `422`, `500` |
| `POST` | `/auth/teacher/login` | Public | Sign in as teacher | `200` | `401`, `422`, `500` |
| `GET` | `/auth/me` | Authenticated | Return current user profile | `200` | `401` |
| `POST` | `/auth/logout` | Authenticated | Invalidate active session token | `204` | `401` |
| `POST` | `/feedback` | Student only | Submit feedback (own USN only, default `Submitted`) | `201` | `400`, `401`, `403`, `409`, `422`, `500` |
| `GET` | `/feedback/mine` | Student only | View logged-in student's own feedback | `200` | `401`, `403`, `500` |
| `GET` | `/feedback` | Teacher only | Retrieve all feedback records | `200` | `401`, `403`, `500` |
| `GET` | `/feedback/search` | Teacher only | Search and filter records | `200` | `400`, `401`, `403`, `422`, `500` |
| `GET` | `/feedback/{feedback_id}` | Teacher only | Retrieve a single record by ID | `200` | `400`, `401`, `403`, `404`, `422`, `500` |
| `PUT` | `/feedback/{feedback_id}` | Teacher only | Disabled — returns `403` (submitted content cannot be edited) | — | `401`, `403` |
| `PATCH` | `/feedback/{feedback_id}/status` | Teacher only | Update only review status (`Submitted` / `Reviewed`) | `200` | `400`, `401`, `403`, `404`, `422`, `500` |
| `DELETE` | `/feedback/{feedback_id}` | Teacher only | Delete a record by ID | `204` | `400`, `401`, `403`, `404`, `422`, `500` |
| `GET` | `/dashboard/stats` | Teacher only | Retrieve live dashboard statistics | `200` | `401`, `403`, `500` |

### Supported Query Parameters on `GET /feedback/search`

- `feedback_id`: Partial or exact numeric ID (digits only; non-digit values return `400`).
- `student_usn`: Partial case-insensitive match.
- `course`: Partial case-insensitive match.
- `comments`: Partial case-insensitive match.
- `rating`: Exact integer filter (`1`–`5`).
- `status`: Exact filter (`Submitted` or `Reviewed`).

---

## 8. Folder Structure

```text
CourseFeedbackCollector/
├── .streamlit/
│   └── config.toml            # Offline-safe Streamlit theme and settings
├── backend/
│   ├── __init__.py
│   ├── auth.py                # Salted hashing, session token checks, RBAC dependencies
│   ├── main.py                # FastAPI entry point, lifespan, CORS, error handlers
│   ├── database.py            # SQLite connection, schema init, FastAPI DB dependency
│   ├── schemas.py             # Pydantic request/response models & validators
│   ├── crud.py                # Parameterized CRUD, auth, search, and dashboard queries
│   └── routes/
│       ├── __init__.py
│       ├── auth.py            # Student & teacher login/register/logout endpoints
│       └── feedback.py        # Role-protected feedback and dashboard API routers
├── frontend/
│   └── app.py                 # Streamlit UI (HTTP client only)
├── tests/
│   └── test_api.py            # Automated pytest suite (isolated temp DB)
├── docs/
│   ├── prompts_used.md        # Real prompts used during development
│   ├── ai_errors_and_fixes.md # Actual issues encountered and resolved
│   └── screenshots/           # Genuine screenshots of the running app
├── .gitignore
├── requirements.txt
├── run.py                     # Optional single-command launcher
├── feedback.db                # Persistent SQLite database (auto-created on startup)
└── README.md
```

---

## 9. Installation Instructions (Windows PowerShell)

```powershell
# 1. Clone or open the project folder
cd CourseFeedbackCollector

# 2. Create a virtual environment
python -m venv venv

# 3. Activate the virtual environment
.\venv\Scripts\Activate.ps1

# 4. Install dependencies
pip install -r requirements.txt
```

> **Tip:** If PowerShell points `python` to the Windows Store stub instead of an installed Python executable, invoke your Python binary directly (for example `C:\Users\<you>\AppData\Local\Python\bin\python.exe -m venv venv`).

---

## 10. Running the Application

### Option A: Two terminals (recommended for viva demonstration)

**Terminal 1 — FastAPI Backend:**

```powershell
.\venv\Scripts\Activate.ps1
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

- API root: `http://127.0.0.1:8000`
- Swagger docs: `http://127.0.0.1:8000/docs`

**Terminal 2 — Streamlit Frontend:**

```powershell
.\venv\Scripts\Activate.ps1
streamlit run frontend/app.py --server.port 8501
```

- Web interface: `http://localhost:8501`

### Option B: Single convenience script

```powershell
.\venv\Scripts\python.exe run.py
```

Press `Ctrl+C` in the terminal to stop both processes cleanly.

---

## 11. Running Automated Tests

```powershell
.\venv\Scripts\python.exe -m pytest tests/test_api.py -v
```

Automated tests create a fresh temporary SQLite file for each test function via `DATABASE_PATH` so the live `feedback.db` file is never modified or erased.

---

## 12. Screenshots

Genuine screenshots captured from the live running Streamlit application:

| View | Screenshot |
| --- | --- |
| Student Login Portal | ![Student Login](docs/screenshots/00_login_student.png) |
| Teacher Login Portal | ![Teacher Login](docs/screenshots/00_login_teacher.png) |
| Student Portal (Submitting State) | ![Student Portal](docs/screenshots/02_student_portal.png) |
| Student Portal (Submitted Confirmation) | ![Student Submitted](docs/screenshots/02b_student_submitted.png) |
| Teacher Dashboard — Bento KPIs, Gradient Bars, Arc Gauge & Donut | ![Dashboard](docs/screenshots/01_dashboard.png) |
| Teacher Dashboard — Course Ratings, Satisfaction Trend & Progress Table | ![Dashboard Lower](docs/screenshots/01b_dashboard_lower.png) |
| Add Feedback Form | ![Add Feedback](docs/screenshots/02_add_feedback.png) |
| View All Feedback Table | ![View Feedback](docs/screenshots/03_view_feedback.png) |
| Manage Feedback (Read-Only Review & Status Toggle) | ![Manage Review and Status](docs/screenshots/04_manage_edit_status.png) |
| Manage Feedback (Delete Confirmation) | ![Delete Confirmation](docs/screenshots/05_manage_delete_confirm.png) |
| Search & Combined Filter | ![Search and Filter](docs/screenshots/06_search_and_filter.png) |
| Validation Error Handling | ![Validation Error](docs/screenshots/07_validation_error.png) |
| Duplicate Submission Rejection (HTTP 409) | ![Duplicate Error](docs/screenshots/08_duplicate_error.png) |

> **Note:** FastAPI's built-in Swagger UI (`/docs`) loads its frontend assets from a CDN when viewed in a browser, while the OpenAPI specification (`/openapi.json`) and all API endpoints + Streamlit frontend work completely offline.

---

## 13. Known Limitations

- **No password/ID reset flow:** Self-service reset via email/OTP is intentionally omitted for offline academic deployment.
- **SQLite concurrency:** SQLite is ideal for local academic workloads and single-server demos; high-concurrency production deployments would migrate to PostgreSQL or MySQL.
- **Timestamp precision:** SQLite `CURRENT_TIMESTAMP` stores UTC timestamps at 1-second precision (`YYYY-MM-DD HH:MM:SS`).
- **Manual GitHub sync:** `sync_github.ps1` is a one-command helper (`.\sync_github.ps1 "message"`), not an always-on background file watcher.
