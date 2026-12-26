# Errors Encountered and Fixes

This log records only **actual errors** encountered while building and verifying the Course Feedback Collector application.

---

## Issue 1: `python` and `py` Blocked by Windows Store Execution Alias

- **Error Description:** Running `python --version` and `py -0p` during Phase 1 workspace inspection failed.
- **Error Message:**
  ```text
  Program 'python.exe' failed to run: The file cannot be accessed by the system
  ```
- **Root Cause:** `PATH` resolved `python` and `py` first to the Windows App Execution Alias stubs under `C:\Users\ishan\AppData\Local\Microsoft\WindowsApps\` instead of the actual Python installation.
- **Investigation Step:** Located available executables via `where.exe python; where.exe python3; where.exe py` and discovered `C:\Users\ishan\AppData\Local\Python\bin\python.exe`.
- **Fix Implemented:** Verified `C:\Users\ishan\AppData\Local\Python\bin\python.exe --version` (`Python 3.14.8`) and created the project virtual environment (`venv`) directly using that interpreter.
- **Verification Result:** `.\venv\Scripts\python.exe --version` succeeded and reported `Python 3.14.8`.

---

## Issue 2: False Positive in Architecture Compliance Test

- **Error Description:** `test_frontend_does_not_access_sqlite_directly` failed even though `frontend/app.py` contained no database imports or SQL queries.
- **Error Message:**
  ```text
  FAILED tests/test_api.py::test_frontend_does_not_access_sqlite_directly
  AssertionError: assert 'select ' not in '"""streamlit frontend...'
  ```
- **Root Cause:** The initial test used a naive substring check (`"select " not in source`), which matched the English UI label `"Select a feedback record"` in the Manage Feedback page.
- **Investigation Step:** Reviewed the assertion traceback and identified the unintended substring match against widget label text.
- **Fix Implemented:** Updated `test_frontend_does_not_access_sqlite_directly` in `tests/test_api.py` to parse the Python AST and verify that no `sqlite` or `sqlalchemy` modules are imported, and replaced the bare `"select "` check with targeted SQL regex patterns (`\bselect\b.+\bfrom\b`, `insert into`, `delete from`, `\bupdate\s+feedback\s+set\b`).
- **Verification Result:** Re-ran `.\venv\Scripts\python.exe -m pytest tests/test_api.py -v` — all **23 passed** (`23 passed, 1 warning in 5.25s`).

---

## Issue 3: Streamlit Startup Blocked on Restricted `credentials.toml`

- **Error Description:** During live automated integration testing, Streamlit timed out waiting for `/_stcore/health` inside the sandboxed environment.
- **Error Message:**
  ```text
  PermissionError: [WinError 5] Access is denied: 'C:\Users\ishan\.streamlit\credentials.toml'
  ...
  Welcome to Streamlit!
  Email:
  ```
- **Root Cause:** Streamlit attempted to read the user-profile `.streamlit\credentials.toml` file (blocked in the restricted execution sandbox) and fell back to an interactive email prompt on stdin, preventing the web server from starting.
- **Investigation Step:** Inspected `tests/_tmp_st.log` after the health-check timeout.
- **Fix Implemented:** Added `[browser]\ngatherUsageStats = false` to `.streamlit/config.toml` (also improves offline startup) and pointed the integration/screenshot test scripts to an isolated temporary `USERPROFILE`/`HOME` containing a blank `credentials.toml`, with `stdin=subprocess.DEVNULL`.
- **Verification Result:** Re-running the integration script started Streamlit cleanly on `http://127.0.0.1:8765` with zero warnings or tracebacks.

---

## Issue 4: Streamlit Agent API Rejected Raw Option Value for Formatted Selectbox

- **Error Description:** The live integration script received HTTP `400 Bad Request` when sending `"search_status": "All"` to `/_stcore/agent/interact`.
- **Error Message:**
  ```text
  Agent API HTTP 400: {"error":{"code":"invalid_value","message":"'All' is not one of the options for 'search_status': 'All statuses', 'Submitted', 'Reviewed'."}}
  ```
- **Root Cause:** The `search_status` selectbox uses `format_func=lambda val: "All statuses" if val == "All" else val`, so Streamlit's Agent API expects the rendered display label (`"All statuses"`) rather than the internal option value (`"All"`).
- **Investigation Step:** Updated `verify_integration.py` to log HTTP error response bodies from the Agent API.
- **Fix Implemented:** Updated the integration test payload to pass `"search_status": "All statuses"`.
- **Verification Result:** Re-running `verify_integration.py` exited with code `0` and passed all 12 live integration checks, confirming FastAPI returned `400 Bad Request` for non-numeric `feedback_id=abc`, `409 Conflict` for duplicate feedback, and `200 OK` for combined search filters and Swagger docs.

---

## Issue 5: Donut Chart Labels Showed Row Text & Table Clipped `Updated At` Column

- **Error Description:** Visual inspection of the initial captured screenshots revealed two UI polish issues:
  1. On `01_dashboard.png`, the Review Status donut chart labels rendered as `Reviewed: Review...` and `Submitted: Submit...` instead of counts.
  2. On `03_view_feedback.png`, the `Updated At` column required horizontal scrolling at 1440px width.
- **Root Cause:**
  1. In Apache ECharts with a dataframe `dataset.source`, the `{c}` template expands the entire row tuple rather than the numeric `Count` dimension.
  2. Explicit `width="large"` / `width="medium"` column config hints pushed total column width past the table viewport width.
- **Investigation Step:** Visually reviewed all captured screenshots under `docs/screenshots/`.
- **Fix Implemented:**
  1. Changed the ECharts pie chart tooltip and label formatters in `frontend/app.py` to `"{b}: {@Count} ({d}%)"` and `"{b}: {@Count}"`.
  2. Set compact pixel column widths in `render_feedback_table()` so all 8 required columns fit cleanly side-by-side.
- **Verification Result:** Re-captured `01_dashboard.png`, `03_view_feedback.png`, and `06_search_and_filter.png` and confirmed crisp numeric labels (`Submitted: 4`, `Reviewed: 2`) and all 8 columns visible without horizontal scrolling.

---

## Issue 6: FastAPI `/docs` Screenshot Blank in Offline Sandbox

- **Error Description:** Capturing a headless Chrome screenshot of `http://127.0.0.1:8000/docs` timed out with an empty page body.
- **Error Message:**
  ```text
  TimeoutError: Text 'Course Feedback Collector API' not found. Body preview:
  ```
- **Root Cause:** FastAPI's default Swagger UI HTML loads JavaScript and CSS assets from `cdn.jsdelivr.net`, which cannot be reached without internet access inside the offline sandbox.
- **Investigation Step:** Confirmed `GET /docs` returned HTTP `200` and `GET /openapi.json` returned the full schema locally, proving the backend itself was healthy.
- **Fix Implemented:** Documented this offline behavior in `README.md` and omitted the blank `09_swagger_docs.png` screenshot rather than fabricating an image.
- **Verification Result:** All 8 Streamlit UI screenshots are genuine, populated, and visually verified; `/openapi.json` works fully offline.

---

## Issue 7: `StreamlitWidgetAlreadyInstantiatedError` on Log Out

- **Error Description:** Clicking the **Log out** button in the Student portal raised a Streamlit session-state exception instead of returning to the login page.
- **Error Message:**
  ```text
  streamlit.errors.StreamlitWidgetAlreadyInstantiatedError: st.session_state['student_nav_page'] cannot be modified after the widget with that key is instantiated.
  ```
- **Root Cause:** `logout_current_user()` assigned `st.session_state.student_nav_page = "Submit feedback"` inside an `if st.button("Log out"):` branch after `st.radio(..., key="student_nav_page")` had already been rendered on that run.
- **Investigation Step:** Caught automatically by headless Chrome verification (`verify_auth_portals.py`).
- **Fix Implemented:** Bound the **Log out** button to `on_click=logout_current_user` (removing the manual `st.rerun()` call inside the callback) so session state resets safely before widgets instantiate on the next rerun.
- **Verification Result:** Re-running `verify_auth_portals.py` completed Student login → Log out → Teacher login → Dashboard cleanly with zero errors.
