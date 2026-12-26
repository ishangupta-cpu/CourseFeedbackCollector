"""Streamlit frontend for the Course Feedback Collector with role-based portals.

Architecture rule:
This frontend communicates exclusively with the FastAPI backend via HTTP requests.
It never connects to the database or executes SQL directly.
"""

import os
from datetime import date
from typing import Any

import pandas as pd
import requests
import streamlit as st

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
REQUEST_TIMEOUT = 10

STUDENT_PAGES = [
    "Submit feedback",
    "My feedback",
]

TEACHER_PAGES = [
    "Dashboard",
    "View feedback",
    "Manage feedback",
    "Search & filter",
]

st.set_page_config(
    page_title="Course Feedback Collector",
    page_icon=":material/rate_review:",
    layout="wide",
)


# ---------------------------------------------------------------------------
# Session state initialization
# ---------------------------------------------------------------------------
def _init_session_state() -> None:
    defaults: dict[str, Any] = {
        "auth_token": None,
        "auth_user": None,
        "student_nav_page": "Submit feedback",
        "teacher_nav_page": "Dashboard",
        "add_form_version": 0,
        "edit_form_version": 0,
        "flash_success": None,
        "flash_error": None,
        "search_feedback_id": "",
        "search_student_usn": "",
        "search_course": "",
        "search_comments": "",
        "search_rating": "All",
        "search_status": "All",
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


_init_session_state()


# ---------------------------------------------------------------------------
# HTTP API client helpers
# ---------------------------------------------------------------------------
def _extract_error_message(response: requests.Response) -> str:
    """Turn FastAPI JSON error responses into clear user-friendly messages."""
    try:
        payload = response.json()
    except ValueError:
        return f"Request failed with HTTP {response.status_code}."

    detail = payload.get("detail")
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        messages = []
        for item in detail:
            if isinstance(item, dict):
                loc = [str(part) for part in item.get("loc", []) if part != "body"]
                msg = str(item.get("msg", "Invalid value"))
                if loc:
                    messages.append(f"{'.'.join(loc)}: {msg}")
                else:
                    messages.append(msg)
            else:
                messages.append(str(item))
        if messages:
            return "; ".join(messages)
    return f"Request failed with HTTP {response.status_code}."


def api_request(
    method: str,
    path: str,
    *,
    json_data: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    use_auth: bool = True,
) -> tuple[bool, Any, str | None, int | None]:
    """Send an HTTP request to FastAPI and return (ok, data, error, status_code)."""
    url = f"{API_BASE_URL}{path}"
    headers: dict[str, str] = {}
    if use_auth and st.session_state.auth_token:
        headers["Authorization"] = f"Bearer {st.session_state.auth_token}"

    try:
        response = requests.request(
            method=method,
            url=url,
            json=json_data,
            params=params,
            headers=headers,
            timeout=REQUEST_TIMEOUT,
        )
    except requests.exceptions.ConnectionError:
        return (
            False,
            None,
            (
                f"Cannot reach the FastAPI backend at {API_BASE_URL}. "
                "Start it with: uvicorn backend.main:app --reload"
            ),
            None,
        )
    except requests.exceptions.Timeout:
        return False, None, "The backend request timed out. Please try again.", None
    except requests.exceptions.RequestException as exc:
        return False, None, f"Network error while contacting API: {exc}", None

    if 200 <= response.status_code < 300:
        if response.status_code == 204 or not response.text.strip():
            return True, None, None, response.status_code
        try:
            return True, response.json(), None, response.status_code
        except ValueError:
            return False, None, "Received an invalid JSON response from the backend.", response.status_code

    return False, None, _extract_error_message(response), response.status_code


def _handle_unauthorized(status_code: int | None) -> None:
    """Clear session and return to login screen if the backend rejects the session token."""
    if status_code == 401 and st.session_state.auth_token:
        st.session_state.auth_token = None
        st.session_state.auth_user = None
        st.session_state.flash_error = "Your session expired. Please sign in again."
        st.rerun()


def fetch_health() -> bool:
    ok, data, _, _ = api_request("GET", "/health", use_auth=False)
    return ok and isinstance(data, dict) and data.get("status") == "ok"


def fetch_all_feedback() -> tuple[bool, list[dict[str, Any]], str | None]:
    ok, data, err, code = api_request("GET", "/feedback")
    _handle_unauthorized(code)
    if ok and isinstance(data, list):
        return True, data, None
    return False, [], err or "Unable to load feedback records."


def fetch_my_feedback() -> tuple[bool, list[dict[str, Any]], str | None]:
    ok, data, err, code = api_request("GET", "/feedback/mine")
    _handle_unauthorized(code)
    if ok and isinstance(data, list):
        return True, data, None
    return False, [], err or "Unable to load your feedback records."


def fetch_dashboard_stats() -> tuple[bool, dict[str, Any] | None, str | None]:
    ok, data, err, code = api_request("GET", "/dashboard/stats")
    _handle_unauthorized(code)
    if ok and isinstance(data, dict):
        return True, data, None
    return False, None, err or "Unable to load dashboard statistics."


def logout_current_user() -> None:
    """Invalidate the active token via FastAPI and clear local session state."""
    if st.session_state.auth_token:
        api_request("POST", "/auth/logout")
    st.session_state.auth_token = None
    st.session_state.auth_user = None
    st.session_state.student_nav_page = "Submit feedback"
    st.session_state.teacher_nav_page = "Dashboard"
    st.session_state.flash_success = "You have been logged out."


def complete_login(auth_data: dict[str, Any]) -> None:
    """Store authenticated token and user info in session state and enter the role portal."""
    st.session_state.auth_token = auth_data["access_token"]
    st.session_state.auth_user = auth_data["user"]
    user = auth_data["user"]
    if user["role"] == "student":
        st.session_state.student_nav_page = "Submit feedback"
        st.session_state.flash_success = f"Welcome, student {user['student_usn']}."
    else:
        st.session_state.teacher_nav_page = "Dashboard"
        st.session_state.flash_success = f"Welcome, {user['name']}."
    st.rerun()


def records_to_dataframe(records: list[dict[str, Any]]) -> pd.DataFrame:
    """Convert feedback JSON records into a display-ready dataframe with required columns."""
    columns = [
        "id",
        "student_usn",
        "course",
        "rating",
        "comments",
        "status",
        "created_at",
        "updated_at",
    ]
    df = pd.DataFrame(records, columns=columns)
    return df.rename(
        columns={
            "id": "ID",
            "student_usn": "Student USN",
            "course": "Course",
            "rating": "Rating",
            "comments": "Comments",
            "status": "Status",
            "created_at": "Created At",
            "updated_at": "Updated At",
        }
    )


def render_feedback_table(records: list[dict[str, Any]], *, alt: str) -> None:
    """Display feedback records in a consistently formatted read-only dataframe."""
    df = records_to_dataframe(records)
    st.dataframe(
        df,
        hide_index=True,
        width="stretch",
        alt=alt,
        column_config={
            "ID": st.column_config.NumberColumn("ID", format="%d", width=48),
            "Student USN": st.column_config.TextColumn("Student USN", width=110),
            "Course": st.column_config.TextColumn("Course", width=170),
            "Rating": st.column_config.NumberColumn("Rating", format="%d / 5", width=72),
            "Comments": st.column_config.TextColumn("Comments", width=260),
            "Status": st.column_config.TextColumn("Status", width=86),
            "Created At": st.column_config.TextColumn("Created At", width=142),
            "Updated At": st.column_config.TextColumn("Updated At", width=142),
        },
    )


def show_flash_messages() -> None:
    """Display and clear one-time success or error banners after a rerun."""
    if st.session_state.flash_success:
        st.success(st.session_state.flash_success, title="Success", icon=":material/check_circle:")
        st.session_state.flash_success = None
    if st.session_state.flash_error:
        st.error(st.session_state.flash_error, title="Error", icon=":material/error:")
        st.session_state.flash_error = None


def clear_search_filters() -> None:
    """Reset all search and filter inputs back to their defaults."""
    st.session_state.search_feedback_id = ""
    st.session_state.search_student_usn = ""
    st.session_state.search_course = ""
    st.session_state.search_comments = ""
    st.session_state.search_rating = "All"
    st.session_state.search_status = "All"


def render_status_badge(status_value: str) -> str:
    """Return a Streamlit markdown badge string pairing color and text."""
    if status_value == "Reviewed":
        return ":green-badge[:material/verified: Reviewed]"
    return ":orange-badge[:material/pending: Submitted]"


# ---------------------------------------------------------------------------
# Sidebar status and role-aware navigation
# ---------------------------------------------------------------------------
current_user: dict[str, Any] | None = st.session_state.auth_user
api_online = fetch_health()

with st.sidebar:
    st.markdown("### :material/rate_review: Course Feedback Collector")
    st.caption("Academic feedback management system")
    st.divider()

    if current_user is None:
        st.info("Sign in as a student or teacher to access your portal.", icon=":material/lock:")
    elif current_user["role"] == "student":
        st.markdown(":blue-badge[:material/school: Student]")
        st.caption(f"USN: `{current_user['student_usn']}`")
        st.divider()
        st.radio(
            "Student navigation",
            options=STUDENT_PAGES,
            key="student_nav_page",
            label_visibility="collapsed",
        )
    else:
        st.markdown(":green-badge[:material/badge: Teacher]")
        st.caption(f"{current_user['name']} ({current_user['email']})")
        st.divider()
        st.radio(
            "Teacher navigation",
            options=TEACHER_PAGES,
            key="teacher_nav_page",
            label_visibility="collapsed",
        )

    st.divider()
    if api_online:
        st.markdown(":green-badge[:material/cloud_done: API connected]")
    else:
        st.markdown(":red-badge[:material/cloud_off: API offline]")
    st.caption(f"Backend: `{API_BASE_URL}`")

    if current_user is not None:
        if st.button("Refresh data", icon=":material/refresh:", width="stretch"):
            st.rerun()
        st.button(
            "Log out",
            icon=":material/logout:",
            width="stretch",
            on_click=logout_current_user,
        )


show_flash_messages()


# ---------------------------------------------------------------------------
# Login & Registration Portal (unauthenticated users)
# ---------------------------------------------------------------------------
if current_user is None:
    _, center_col, _ = st.columns([1, 2.2, 1])
    with center_col:
        st.title("Sign in", anchor=False)
        st.caption(
            "Choose the Student portal to submit and view your own feedback, "
            "or the Teacher portal to access the dashboard, management, and search tools."
        )

        if not api_online:
            st.error(
                f"Cannot reach the FastAPI backend at {API_BASE_URL}. "
                "Start it with: uvicorn backend.main:app --reload",
                title="Backend unavailable",
            )

        student_tab, teacher_tab = st.tabs(
            [":material/school: Student login", ":material/badge: Teacher login"]
        )

        with student_tab:
            student_mode = st.segmented_control(
                "Student action",
                options=["Sign in", "Create account"],
                default="Sign in",
                required=True,
                key="student_auth_mode",
                label_visibility="collapsed",
            )

            with st.form(key="student_auth_form", border=True):
                st.subheader(
                    "Student sign in" if student_mode == "Sign in" else "Create student account",
                    anchor=False,
                )
                s_usn = st.text_input(
                    "Student USN *",
                    placeholder="e.g. 1MS22CS001",
                    max_chars=50,
                    key="student_login_usn",
                )
                s_dob = st.date_input(
                    "Birthdate *",
                    value=date(2005, 1, 1),
                    min_value=date(1970, 1, 1),
                    max_value=date.today(),
                    format="YYYY-MM-DD",
                    key="student_login_dob",
                )
                s_id_card = st.text_input(
                    "ID card number *",
                    type="password",
                    placeholder="Enter your college ID card number",
                    max_chars=50,
                    key="student_login_id_card",
                )
                s_submit = st.form_submit_button(
                    "Sign in as student" if student_mode == "Sign in" else "Register student account",
                    type="primary",
                    icon=":material/login:" if student_mode == "Sign in" else ":material/person_add:",
                    width="stretch",
                )

            if s_submit:
                errors = []
                if not s_usn.strip():
                    errors.append("Student USN is required.")
                if not s_id_card.strip():
                    errors.append("ID card number is required.")
                if errors:
                    st.error(" ".join(errors), title="Validation error", icon=":material/warning:")
                else:
                    endpoint = (
                        "/auth/student/login"
                        if student_mode == "Sign in"
                        else "/auth/student/register"
                    )
                    payload = {
                        "student_usn": s_usn.strip(),
                        "birthdate": s_dob.isoformat(),
                        "id_card_number": s_id_card.strip(),
                    }
                    ok, data, err, _ = api_request(
                        "POST", endpoint, json_data=payload, use_auth=False
                    )
                    if ok and isinstance(data, dict):
                        complete_login(data)
                    else:
                        st.error(
                            err or "Student authentication failed.",
                            title="Authentication failed",
                            icon=":material/error:",
                        )

        with teacher_tab:
            teacher_mode = st.segmented_control(
                "Teacher action",
                options=["Sign in", "Create account"],
                default="Sign in",
                required=True,
                key="teacher_auth_mode",
                label_visibility="collapsed",
            )

            with st.form(key="teacher_auth_form", border=True):
                st.subheader(
                    "Teacher sign in" if teacher_mode == "Sign in" else "Create teacher account",
                    anchor=False,
                )
                t_name = st.text_input(
                    "Name *",
                    placeholder="e.g. Dr. Ananya Rao",
                    max_chars=100,
                    key="teacher_login_name",
                )
                t_email = st.text_input(
                    "Email *",
                    placeholder="e.g. ananya@college.edu",
                    max_chars=120,
                    key="teacher_login_email",
                )
                t_password = st.text_input(
                    "Password *",
                    type="password",
                    placeholder=(
                        "Enter your password"
                        if teacher_mode == "Sign in"
                        else "At least 6 characters"
                    ),
                    max_chars=128,
                    key="teacher_login_password",
                )
                t_submit = st.form_submit_button(
                    "Sign in as teacher" if teacher_mode == "Sign in" else "Register teacher account",
                    type="primary",
                    icon=":material/login:" if teacher_mode == "Sign in" else ":material/person_add:",
                    width="stretch",
                )

            if t_submit:
                errors = []
                if not t_name.strip():
                    errors.append("Name is required.")
                if not t_email.strip():
                    errors.append("Email is required.")
                if not t_password.strip():
                    errors.append("Password is required.")
                if errors:
                    st.error(" ".join(errors), title="Validation error", icon=":material/warning:")
                else:
                    endpoint = (
                        "/auth/teacher/login"
                        if teacher_mode == "Sign in"
                        else "/auth/teacher/register"
                    )
                    payload = {
                        "name": t_name.strip(),
                        "email": t_email.strip(),
                        "password": t_password.strip(),
                    }
                    ok, data, err, _ = api_request(
                        "POST", endpoint, json_data=payload, use_auth=False
                    )
                    if ok and isinstance(data, dict):
                        complete_login(data)
                    else:
                        st.error(
                            err or "Teacher authentication failed.",
                            title="Authentication failed",
                            icon=":material/error:",
                        )

        st.caption(
            "Student ID card numbers and teacher passwords are salted and hashed by the FastAPI "
            "backend before being stored in SQLite."
        )


# ---------------------------------------------------------------------------
# Student Portal (essential features only: Submit feedback & My feedback)
# ---------------------------------------------------------------------------
elif current_user["role"] == "student":
    selected_page = st.session_state.student_nav_page
    student_usn_value = current_user["student_usn"]

    if selected_page == "Submit feedback":
        st.title("Submit course feedback", anchor=False)
        st.caption(
            "Submit feedback for your courses. One feedback entry is allowed per course, "
            "and new submissions start with status Submitted."
        )

        version = st.session_state.add_form_version

        with st.form(key=f"add_feedback_form_{version}", border=True):
            col1, col2 = st.columns(2)
            with col1:
                st.text_input(
                    "Student USN",
                    value=student_usn_value,
                    disabled=True,
                    key=f"add_usn_{version}",
                )
                rating = st.selectbox(
                    "Rating (1–5) *",
                    options=[1, 2, 3, 4, 5],
                    index=4,
                    format_func=lambda r: f"{r} / 5",
                    key=f"add_rating_{version}",
                )
            with col2:
                course = st.text_input(
                    "Course *",
                    placeholder="e.g. Database Management Systems",
                    max_chars=120,
                    key=f"add_course_{version}",
                )
                st.text_input(
                    "Initial status",
                    value="Submitted",
                    disabled=True,
                    key=f"add_status_preview_{version}",
                )

            comments = st.text_area(
                "Comments *",
                placeholder="Share constructive comments about course content, pace, labs, or clarity.",
                height=130,
                max_chars=2000,
                key=f"add_comments_{version}",
            )

            submitted_btn = st.form_submit_button(
                "Submit feedback",
                type="primary",
                icon=":material/send:",
            )

        if submitted_btn:
            errors = []
            if not course.strip():
                errors.append("Course is required and cannot be blank.")
            if not comments.strip():
                errors.append("Comments are required and cannot be blank.")

            if errors:
                st.error(" ".join(errors), title="Validation error", icon=":material/warning:")
            else:
                payload = {
                    "student_usn": student_usn_value,
                    "course": course.strip(),
                    "rating": int(rating),
                    "comments": comments.strip(),
                }
                ok, created, err, code = api_request("POST", "/feedback", json_data=payload)
                _handle_unauthorized(code)
                if ok and isinstance(created, dict):
                    st.session_state.add_form_version += 1
                    st.session_state.flash_success = (
                        f"Feedback #{created['id']} submitted for {created['course']} "
                        f"with status {created['status']}."
                    )
                    st.rerun()
                else:
                    st.error(
                        err or "Could not save feedback.",
                        title="Submission failed",
                        icon=":material/error:",
                    )

    elif selected_page == "My feedback":
        with st.container(horizontal=True, vertical_alignment="center"):
            st.title("My submitted feedback", anchor=False)
            if st.button("Refresh", icon=":material/refresh:", key="my_feedback_refresh"):
                st.rerun()

        ok, records, err = fetch_my_feedback()
        if not ok:
            st.error(err or "Could not load your feedback.", title="Backend unavailable")
        elif not records:
            st.info(
                "You have not submitted any course feedback yet. Open Submit feedback from the sidebar.",
                title="No submissions yet",
                icon=":material/inbox:",
            )
        else:
            st.caption(f"Showing {len(records)} feedback record(s) for USN `{student_usn_value}`.")
            render_feedback_table(
                records,
                alt="Table of course feedback records submitted by the logged-in student",
            )


# ---------------------------------------------------------------------------
# Teacher Portal (Dashboard, View all, Manage, Search & filter)
# ---------------------------------------------------------------------------
else:
    selected_page = st.session_state.teacher_nav_page

    # --- Page 1: Dashboard ---
    if selected_page == "Dashboard":
        with st.container(horizontal=True, vertical_alignment="center"):
            st.title("Course feedback dashboard", anchor=False)
            if st.button("Refresh", icon=":material/refresh:", key="dash_refresh"):
                st.rerun()

        st.caption("Live metrics computed from stored course feedback via the FastAPI backend.")

        stats_ok, stats, stats_err = fetch_dashboard_stats()
        records_ok, records, records_err = fetch_all_feedback()

        if not stats_ok or stats is None:
            st.error(stats_err or "Failed to load statistics.", title="Backend unavailable")
        else:
            total = int(stats["total_feedback"])
            submitted = int(stats["submitted_count"])
            reviewed = int(stats["reviewed_count"])
            avg_rating = float(stats["average_rating"])
            rating_dist: dict[str, int] = stats["rating_distribution"]

            kpi_cols = st.columns(4)
            with kpi_cols[0]:
                st.metric("Total feedback", total, border=True)
            with kpi_cols[1]:
                st.metric("Submitted", submitted, border=True)
            with kpi_cols[2]:
                st.metric("Reviewed", reviewed, border=True)
            with kpi_cols[3]:
                avg_display = f"{avg_rating:.2f} / 5" if total > 0 else "No ratings"
                st.metric("Average rating", avg_display, border=True)

            st.space("small")

            chart_col1, chart_col2 = st.columns(2)

            with chart_col1:
                with st.container(border=True):
                    st.subheader("Feedback distribution by rating", anchor=False)
                    if total == 0:
                        st.info("No feedback submitted yet. Rating counts will appear here.")
                    else:
                        dist_df = pd.DataFrame(
                            {
                                "Rating": [f"{score} / 5" for score in range(1, 6)],
                                "Count": [
                                    int(rating_dist.get(str(score), 0)) for score in range(1, 6)
                                ],
                            }
                        )
                        st.echarts_chart(
                            {
                                "tooltip": {"trigger": "axis"},
                                "dataset": {"source": dist_df},
                                "grid": {"left": 40, "right": 20, "top": 24, "bottom": 36},
                                "xAxis": {"type": "category", "name": "Rating"},
                                "yAxis": {"type": "value", "minInterval": 1, "name": "Count"},
                                "series": [
                                    {
                                        "type": "bar",
                                        "name": "Feedback count",
                                        "encode": {"x": "Rating", "y": "Count"},
                                        "label": {"show": True, "position": "top"},
                                    }
                                ],
                            },
                            height=300,
                            alt="Distribution of feedback counts across ratings 1 through 5",
                        )

            with chart_col2:
                with st.container(border=True):
                    st.subheader("Review status breakdown", anchor=False)
                    if total == 0:
                        st.info("No feedback submitted yet. Status counts will appear here.")
                    else:
                        status_df = pd.DataFrame(
                            {
                                "Status": ["Submitted", "Reviewed"],
                                "Count": [submitted, reviewed],
                            }
                        )
                        st.echarts_chart(
                            {
                                "tooltip": {"trigger": "item", "formatter": "{b}: {@Count} ({d}%)"},
                                "legend": {"bottom": 0},
                                "dataset": {"source": status_df},
                                "series": [
                                    {
                                        "type": "pie",
                                        "name": "Review status",
                                        "radius": ["42%", "70%"],
                                        "center": ["50%", "44%"],
                                        "encode": {"itemName": "Status", "value": "Count"},
                                        "label": {"show": True, "formatter": "{b}: {@Count}"},
                                    }
                                ],
                            },
                            height=300,
                            alt="Breakdown of feedback records by Submitted and Reviewed status",
                        )

            st.space("small")

            with st.container(border=True):
                st.subheader("Recent feedback", anchor=False)
                if not records_ok:
                    st.error(records_err or "Failed to load recent feedback.")
                elif not records:
                    st.info("No feedback records have been submitted by students yet.")
                else:
                    render_feedback_table(
                        records[:5],
                        alt="Five most recently added course feedback records",
                    )

    # --- Page 2: View feedback ---
    elif selected_page == "View feedback":
        with st.container(horizontal=True, vertical_alignment="center"):
            st.title("View all feedback", anchor=False)
            if st.button("Refresh", icon=":material/refresh:", key="view_refresh"):
                st.rerun()

        ok, records, err = fetch_all_feedback()
        if not ok:
            st.error(err or "Could not retrieve feedback records.", title="Backend unavailable")
        elif not records:
            st.info(
                "No feedback records found yet. Students can submit entries from the Student portal.",
                title="Empty database",
                icon=":material/inbox:",
            )
        else:
            st.caption(f"Showing {len(records)} feedback record(s) retrieved from FastAPI.")
            render_feedback_table(
                records, alt="Complete table of all submitted course feedback records"
            )

    # --- Page 3: Manage feedback (Edit, Status, Delete) ---
    elif selected_page == "Manage feedback":
        with st.container(horizontal=True, vertical_alignment="center"):
            st.title("Manage feedback", anchor=False)
            if st.button("Refresh", icon=":material/refresh:", key="manage_refresh"):
                st.rerun()

        ok, records, err = fetch_all_feedback()
        if not ok:
            st.error(err or "Could not retrieve feedback records.", title="Backend unavailable")
        elif not records:
            st.info(
                "No feedback records are available to edit or delete yet.",
                title="Empty database",
                icon=":material/inbox:",
            )
        else:
            record_map = {int(rec["id"]): rec for rec in records}
            record_ids = list(record_map.keys())

            selected_id = st.selectbox(
                "Select a feedback record",
                options=record_ids,
                format_func=lambda rid: (
                    f"#{rid} | {record_map[rid]['student_usn']} | "
                    f"{record_map[rid]['course']} | {record_map[rid]['status']}"
                ),
                key="manage_selected_id",
            )
            current = record_map[int(selected_id)]

            tab_edit, tab_delete = st.tabs(
                [":material/edit: Edit & status", ":material/delete: Delete record"]
            )

            with tab_edit:
                with st.container(border=True):
                    header_left, header_right = st.columns([3, 1], vertical_alignment="center")
                    with header_left:
                        st.markdown(
                            f"**Feedback #{current['id']}** &nbsp; {render_status_badge(current['status'])}"
                        )
                        st.caption(
                            f"Created: {current['created_at']} | Last updated: {current['updated_at']}"
                        )
                    with header_right:
                        next_status = "Reviewed" if current["status"] == "Submitted" else "Submitted"
                        toggle_label = (
                            "Mark as Reviewed" if next_status == "Reviewed" else "Revert to Submitted"
                        )
                        if st.button(
                            toggle_label,
                            icon=":material/sync_alt:",
                            width="stretch",
                            key=f"quick_status_{current['id']}",
                        ):
                            quick_payload = {
                                "student_usn": current["student_usn"],
                                "course": current["course"],
                                "rating": int(current["rating"]),
                                "comments": current["comments"],
                                "status": next_status,
                            }
                            upd_ok, upd_data, upd_err, code = api_request(
                                "PUT", f"/feedback/{current['id']}", json_data=quick_payload
                            )
                            _handle_unauthorized(code)
                            if upd_ok and isinstance(upd_data, dict):
                                st.session_state.edit_form_version += 1
                                st.session_state.flash_success = (
                                    f"Feedback #{current['id']} status updated to {upd_data['status']}."
                                )
                                st.rerun()
                            else:
                                st.error(upd_err or "Failed to update status.", title="Update failed")

                edit_ver = st.session_state.edit_form_version
                key_suffix = f"{current['id']}_{edit_ver}"

                with st.form(key=f"edit_form_{key_suffix}", border=True):
                    col1, col2 = st.columns(2)
                    with col1:
                        new_usn = st.text_input(
                            "Student USN *",
                            value=current["student_usn"],
                            max_chars=50,
                            key=f"edit_usn_{key_suffix}",
                        )
                        new_rating = st.selectbox(
                            "Rating (1–5) *",
                            options=[1, 2, 3, 4, 5],
                            index=int(current["rating"]) - 1,
                            format_func=lambda r: f"{r} / 5",
                            key=f"edit_rating_{key_suffix}",
                        )
                    with col2:
                        new_course = st.text_input(
                            "Course *",
                            value=current["course"],
                            max_chars=120,
                            key=f"edit_course_{key_suffix}",
                        )
                        status_options = ["Submitted", "Reviewed"]
                        current_status_idx = (
                            status_options.index(current["status"])
                            if current["status"] in status_options
                            else 0
                        )
                        new_status = st.selectbox(
                            "Status *",
                            options=status_options,
                            index=current_status_idx,
                            key=f"edit_status_{key_suffix}",
                        )

                    new_comments = st.text_area(
                        "Comments *",
                        value=current["comments"],
                        height=130,
                        max_chars=2000,
                        key=f"edit_comments_{key_suffix}",
                    )

                    save_btn = st.form_submit_button(
                        "Save changes",
                        type="primary",
                        icon=":material/save:",
                    )

                if save_btn:
                    errors = []
                    if not new_usn.strip():
                        errors.append("Student USN is required and cannot be blank.")
                    if not new_course.strip():
                        errors.append("Course is required and cannot be blank.")
                    if not new_comments.strip():
                        errors.append("Comments are required and cannot be blank.")

                    if errors:
                        st.error(" ".join(errors), title="Validation error", icon=":material/warning:")
                    else:
                        update_payload = {
                            "student_usn": new_usn.strip(),
                            "course": new_course.strip(),
                            "rating": int(new_rating),
                            "comments": new_comments.strip(),
                            "status": new_status,
                        }
                        upd_ok, upd_data, upd_err, code = api_request(
                            "PUT", f"/feedback/{current['id']}", json_data=update_payload
                        )
                        _handle_unauthorized(code)
                        if upd_ok and isinstance(upd_data, dict):
                            st.session_state.edit_form_version += 1
                            st.session_state.flash_success = (
                                f"Feedback #{upd_data['id']} updated successfully "
                                f"(Status: {upd_data['status']}, Updated At: {upd_data['updated_at']})."
                            )
                            st.rerun()
                        else:
                            st.error(
                                upd_err or "Could not update feedback record.",
                                title="Update failed",
                                icon=":material/error:",
                            )

            with tab_delete:
                with st.container(border=True):
                    st.subheader("Review record before deletion", anchor=False)
                    st.table(
                        {
                            "ID": str(current["id"]),
                            "Student USN": current["student_usn"],
                            "Course": current["course"],
                            "Rating": f"{current['rating']} / 5",
                            "Comments": current["comments"],
                            "Status": current["status"],
                            "Created At": current["created_at"],
                            "Updated At": current["updated_at"],
                        },
                        border="horizontal",
                        alt="Details of the feedback record selected for deletion",
                    )

                    st.warning(
                        "Deleting this feedback record is permanent and cannot be undone.",
                        title="Confirm deletion",
                        icon=":material/warning:",
                    )

                    confirm_delete = st.checkbox(
                        f"I confirm that I want to delete feedback record #{current['id']}.",
                        key=f"confirm_delete_{current['id']}",
                    )

                    if st.button(
                        "Delete feedback record",
                        type="primary",
                        icon=":material/delete:",
                        disabled=not confirm_delete,
                        key=f"delete_btn_{current['id']}",
                    ):
                        del_ok, _, del_err, code = api_request("DELETE", f"/feedback/{current['id']}")
                        _handle_unauthorized(code)
                        if del_ok:
                            st.session_state.flash_success = (
                                f"Feedback #{current['id']} was permanently deleted."
                            )
                            st.rerun()
                        else:
                            st.error(
                                del_err or "Could not delete feedback record.",
                                title="Deletion failed",
                                icon=":material/error:",
                            )

    # --- Page 4: Search & filter ---
    elif selected_page == "Search & filter":
        st.title("Search & filter feedback", anchor=False)
        st.caption(
            "Combine partial text search with rating and status filters. "
            "All filtering is executed by the FastAPI backend."
        )

        with st.container(border=True):
            row1_c1, row1_c2, row1_c3 = st.columns(3)
            with row1_c1:
                q_id = st.text_input(
                    "Feedback ID",
                    placeholder="e.g. 1",
                    key="search_feedback_id",
                )
            with row1_c2:
                q_usn = st.text_input(
                    "Student USN",
                    placeholder="Partial USN, e.g. CS00",
                    key="search_student_usn",
                )
            with row1_c3:
                q_course = st.text_input(
                    "Course",
                    placeholder="Partial course, e.g. Database",
                    key="search_course",
                )

            row2_c1, row2_c2, row2_c3 = st.columns([2, 1, 1])
            with row2_c1:
                q_comments = st.text_input(
                    "Comments",
                    placeholder="Keyword in comments, e.g. lab",
                    key="search_comments",
                )
            with row2_c2:
                q_rating = st.selectbox(
                    "Rating",
                    options=["All", 1, 2, 3, 4, 5],
                    format_func=lambda val: "All ratings" if val == "All" else f"{val} / 5",
                    key="search_rating",
                )
            with row2_c3:
                q_status = st.selectbox(
                    "Status",
                    options=["All", "Submitted", "Reviewed"],
                    format_func=lambda val: "All statuses" if val == "All" else val,
                    key="search_status",
                )

            with st.container(horizontal=True):
                st.button(
                    "Clear filters",
                    icon=":material/filter_alt_off:",
                    on_click=clear_search_filters,
                )

        params: dict[str, Any] = {}
        active_labels: list[str] = []

        if q_id.strip():
            params["feedback_id"] = q_id.strip()
            active_labels.append(f"ID contains '{q_id.strip()}'")
        if q_usn.strip():
            params["student_usn"] = q_usn.strip()
            active_labels.append(f"USN contains '{q_usn.strip()}'")
        if q_course.strip():
            params["course"] = q_course.strip()
            active_labels.append(f"Course contains '{q_course.strip()}'")
        if q_comments.strip():
            params["comments"] = q_comments.strip()
            active_labels.append(f"Comments contain '{q_comments.strip()}'")
        if q_rating != "All":
            params["rating"] = int(q_rating)
            active_labels.append(f"Rating = {q_rating}")
        if q_status != "All":
            params["status"] = q_status
            active_labels.append(f"Status = {q_status}")

        if active_labels:
            st.caption("Active filters: " + " | ".join(active_labels))
        else:
            st.caption("Active filters: None (showing all records).")

        search_ok, results, search_err, code = api_request("GET", "/feedback/search", params=params)
        _handle_unauthorized(code)
        if not search_ok:
            st.error(search_err or "Search request failed.", title="Search error")
        elif not results:
            st.info(
                "No feedback records match the current search criteria.",
                title="No matching records",
                icon=":material/search_off:",
            )
        else:
            st.caption(f"Found {len(results)} matching record(s).")
            render_feedback_table(
                results,
                alt="Filtered course feedback records matching the current search criteria",
            )
