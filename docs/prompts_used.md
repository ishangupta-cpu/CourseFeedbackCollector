# Prompts Used During Development

This document records the actual prompt and key phase instructions used to design, implement, test, debug, and finalize the Course Feedback Collector application.

---

## 1. Initial Master Prompt

> **Context:** End-to-end project specification covering objective, mandatory stack (Python 3, Streamlit, FastAPI, SQLite `feedback.db`, `venv`, Git), strict three-layer architecture, database constraints (`UNIQUE(student_usn, course)`, `rating BETWEEN 1 AND 5`, `status IN ('Submitted', 'Reviewed')`), CRUD/search/status/dashboard features, REST endpoints, folder structure, testing, documentation, screenshots, and final compliance audit.

Full instruction excerpt:

> "Act as an autonomous senior Python full-stack developer, software architect, database engineer, QA tester, and AI coding agent. Your objective is to design, develop, test, debug, document, and finalise a complete Course Feedback Collector application that satisfies every requirement of the academic assessment. ... Prioritise correctness, simplicity, maintainability, assessment compliance, and efficient development."

---

## 2. Phase-by-Phase Engineering Decisions & Prompts

Because the project was built autonomously from the single master specification above, the agent broke execution into structured internal task steps corresponding to each required engineering phase:

### Database Layer (`backend/database.py`)
- Create `feedback.db` automatically via `CREATE TABLE IF NOT EXISTS feedback (...)` without resetting existing data.
- Enforce `CHECK (rating BETWEEN 1 AND 5)`, `CHECK (status IN ('Submitted', 'Reviewed'))`, `CHECK (length(trim(...)) > 0)`, and case-insensitive `UNIQUE(student_usn, course)` using `COLLATE NOCASE`.
- Support overriding the database path via the `DATABASE_PATH` environment variable so automated tests run against isolated temporary files.

### Backend REST API (`backend/schemas.py`, `backend/crud.py`, `backend/routes/feedback.py`, `backend/main.py`)
- Implement Pydantic v2 schemas (`FeedbackCreate`, `FeedbackUpdate`, `FeedbackResponse`, `DashboardStats`) rejecting blank/whitespace strings, booleans, floats, and out-of-range ratings.
- Implement fully parameterized SQL queries with escaped `LIKE` wildcards (`%`, `_`, `\`).
- Register `GET /feedback/search` before `GET /feedback/{feedback_id}` to avoid FastAPI path-parameter shadowing.
- Return accurate HTTP status codes (`200`, `201`, `204`, `400`, `404`, `409`, `422`, `500`) and clear JSON error messages.
- Configure FastAPI `lifespan` startup initialization, CORS for local Streamlit, and clean `sqlite3.Error` / unexpected error handlers.

### Frontend (`frontend/app.py` & `.streamlit/config.toml`)
- Read the installed Streamlit 1.68 reference documentation (`dashboards.md`, `charts.md`, `accessibility.md`, `data-display.md`).
- Build five clear navigation pages: Dashboard, Add feedback, View feedback, Manage feedback, and Search & filter.
- Ensure zero direct database imports or SQL strings; communicate solely via `requests` against FastAPI.
- Use native `st.echarts_chart` (with dataframe `dataset.source` and descriptive `alt=` text), `st.metric(..., border=True)`, `st.dataframe` with `column_config`, `st.form` with version-key reset on success only, confirmation checkbox before deletion, and Material Symbols icons.
- Strip external Google Fonts from `.streamlit/config.toml` and disable telemetry so the app works completely offline.

### Automated & Integration Testing (`tests/test_api.py` & live verification)
- Write 23 `pytest` tests covering CRUD, persistence, SQLite table constraints, duplicates, whitespace rejection, invalid ratings, invalid statuses, search/combined filters, SQL injection/wildcard escaping, dashboard stats (empty & populated), and AST-based frontend architecture verification.
- Run live FastAPI + Streamlit servers and drive every page through Streamlit's Agent API (`/_stcore/agent/interact`), confirming `200`/`400`/`409` flows and zero runtime warnings.

### Debugging Notes
- When `test_frontend_does_not_access_sqlite_directly` failed due to matching UI label text (`"Select a feedback record"`), refactored it to AST import inspection plus targeted SQL regex patterns.
- When headless Streamlit prompted for email due to sandboxed access denial on user-profile `credentials.toml`, added `gatherUsageStats = false` and isolated `USERPROFILE` in the verification harness.
- When the Agent API rejected `"All"` for `search_status`, updated the test script to pass the formatted label `"All statuses"`.

### Screenshot Capture & Final Documentation
- Captured genuine headless browser screenshots of every core view and error state using Chrome DevTools Protocol against the live FastAPI + Streamlit servers.
- Documented installation, Windows commands, architecture, API contract, test results, real errors/fixes, and final audit checklist.
