"""Streamlit frontend for the Course Feedback Collector.

Minimal, role-separated interface communicating exclusively with FastAPI over HTTP.
Never connects to SQLite or executes SQL directly.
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
    "All feedback",
    "Manage",
    "Search",
]

st.set_page_config(
    page_title="Course Feedback",
    page_icon=":material/lens_blur:",
    layout="wide",
)


# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------
def _init_session_state() -> None:
    defaults: dict[str, Any] = {
        "auth_token": None,
        "auth_user": None,
        "student_nav_page": "Submit feedback",
        "teacher_nav_page": "Dashboard",
        "add_form_version": 0,
        "last_submitted_feedback": None,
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
# API client helpers
# ---------------------------------------------------------------------------
def _extract_error_message(response: requests.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return f"Request failed (HTTP {response.status_code})."

    detail = payload.get("detail")
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        messages = []
        for item in detail:
            if isinstance(item, dict):
                loc = [str(part) for part in item.get("loc", []) if part != "body"]
                msg = str(item.get("msg", "Invalid value"))
                messages.append(f"{'.'.join(loc)}: {msg}" if loc else msg)
            else:
                messages.append(str(item))
        if messages:
            return "; ".join(messages)
    return f"Request failed (HTTP {response.status_code})."


def api_request(
    method: str,
    path: str,
    *,
    json_data: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    use_auth: bool = True,
) -> tuple[bool, Any, str | None, int | None]:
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
            f"Backend unreachable at {API_BASE_URL}. Start it with uvicorn backend.main:app --reload",
            None,
        )
    except requests.exceptions.Timeout:
        return False, None, "Request timed out. Please try again.", None
    except requests.exceptions.RequestException as exc:
        return False, None, f"Network error: {exc}", None

    if 200 <= response.status_code < 300:
        if response.status_code == 204 or not response.text.strip():
            return True, None, None, response.status_code
        try:
            return True, response.json(), None, response.status_code
        except ValueError:
            return False, None, "Invalid JSON response from backend.", response.status_code

    return False, None, _extract_error_message(response), response.status_code


def _handle_unauthorized(status_code: int | None) -> None:
    if status_code == 401 and st.session_state.auth_token:
        st.session_state.auth_token = None
        st.session_state.auth_user = None
        st.session_state.flash_error = "Session expired. Please sign in again."
        st.rerun()


def fetch_health() -> bool:
    ok, data, _, _ = api_request("GET", "/health", use_auth=False)
    return ok and isinstance(data, dict) and data.get("status") == "ok"


def fetch_all_feedback() -> tuple[bool, list[dict[str, Any]], str | None]:
    ok, data, err, code = api_request("GET", "/feedback")
    _handle_unauthorized(code)
    if ok and isinstance(data, list):
        return True, data, None
    return False, [], err or "Unable to load feedback."


def fetch_my_feedback() -> tuple[bool, list[dict[str, Any]], str | None]:
    ok, data, err, code = api_request("GET", "/feedback/mine")
    _handle_unauthorized(code)
    if ok and isinstance(data, list):
        return True, data, None
    return False, [], err or "Unable to load your feedback."


def fetch_dashboard_stats() -> tuple[bool, dict[str, Any] | None, str | None]:
    ok, data, err, code = api_request("GET", "/dashboard/stats")
    _handle_unauthorized(code)
    if ok and isinstance(data, dict):
        return True, data, None
    return False, None, err or "Unable to load statistics."


def logout_current_user() -> None:
    if st.session_state.auth_token:
        api_request("POST", "/auth/logout")
    st.session_state.auth_token = None
    st.session_state.auth_user = None
    st.session_state.last_submitted_feedback = None
    st.session_state.student_nav_page = "Submit feedback"
    st.session_state.teacher_nav_page = "Dashboard"
    st.session_state.flash_success = "Signed out."


def complete_login(auth_data: dict[str, Any]) -> None:
    st.session_state.auth_token = auth_data["access_token"]
    st.session_state.auth_user = auth_data["user"]
    st.session_state.last_submitted_feedback = None
    user = auth_data["user"]
    if user["role"] == "student":
        st.session_state.student_nav_page = "Submit feedback"
    else:
        st.session_state.teacher_nav_page = "Dashboard"
    st.rerun()


def start_new_feedback() -> None:
    st.session_state.last_submitted_feedback = None
    st.session_state.add_form_version += 1


def records_to_dataframe(records: list[dict[str, Any]]) -> pd.DataFrame:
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
    df = records_to_dataframe(records)
    st.dataframe(
        df,
        hide_index=True,
        width="stretch",
        row_height=42,
        alt=alt,
        column_config={
            "ID": st.column_config.NumberColumn("ID", format="%d", width=64),
            "Student USN": st.column_config.TextColumn("Student USN", width=135),
            "Course": st.column_config.TextColumn("Course", width=205),
            "Rating": st.column_config.ProgressColumn(
                "Rating",
                format="%d / 5",
                min_value=0,
                max_value=5,
                width=120,
            ),
            "Comments": st.column_config.TextColumn("Comments", width=290),
            "Status": st.column_config.TextColumn("Status", width=115),
            "Created At": st.column_config.TextColumn("Created At", width=175),
            "Updated At": st.column_config.TextColumn("Updated At", width=175),
        },
    )


def show_flash_messages() -> None:
    if st.session_state.flash_success:
        st.success(st.session_state.flash_success, icon=":material/check_circle:")
        st.session_state.flash_success = None
    if st.session_state.flash_error:
        st.error(st.session_state.flash_error, icon=":material/error:")
        st.session_state.flash_error = None


def clear_search_filters() -> None:
    st.session_state.search_feedback_id = ""
    st.session_state.search_student_usn = ""
    st.session_state.search_course = ""
    st.session_state.search_comments = ""
    st.session_state.search_rating = "All"
    st.session_state.search_status = "All"


def render_status_badge(status_value: str) -> str:
    if status_value == "Reviewed":
        return ":green-badge[:material/verified: Reviewed]"
    if status_value == "Submitted":
        return ":blue-badge[:material/check: Submitted]"
    return ":gray-badge[:material/edit_note: Submitting]"


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
current_user: dict[str, Any] | None = st.session_state.auth_user
api_online = fetch_health()

with st.sidebar:
    st.markdown("### :material/lens_blur: Course Feedback")
    st.caption("Minimal feedback portal")
    st.space("small")

    if current_user is not None:
        if current_user["role"] == "student":
            st.markdown(":blue-badge[:material/school: Student]")
            st.caption(f"`{current_user['student_usn']}`")
            st.divider()
            st.radio(
                "Student navigation",
                options=STUDENT_PAGES,
                key="student_nav_page",
                label_visibility="collapsed",
            )
        else:
            st.markdown(":green-badge[:material/badge: Teacher]")
            st.caption(f"{current_user['name']}")
            st.caption(f"`{current_user['email']}`")
            st.divider()
            st.radio(
                "Teacher navigation",
                options=TEACHER_PAGES,
                key="teacher_nav_page",
                label_visibility="collapsed",
            )

        st.divider()
        if st.button("Refresh", icon=":material/refresh:", width="stretch"):
            st.rerun()
        st.button(
            "Sign out",
            icon=":material/logout:",
            width="stretch",
            on_click=logout_current_user,
        )
        st.space("small")

    if api_online:
        st.caption(":green[:material/circle:] API online")
    else:
        st.caption(":red[:material/circle:] API offline")


show_flash_messages()


# ---------------------------------------------------------------------------
# Login & Registration (unauthenticated)
# ---------------------------------------------------------------------------
if current_user is None:
    st.space("medium")
    _, center_col, _ = st.columns([0.9, 2.2, 0.9])
    with center_col:
        st.title("Course Feedback", anchor=False)
        st.caption("Sign in to your portal.")

        if not api_online:
            st.error(
                f"Backend unreachable at {API_BASE_URL}.",
                title="Offline",
            )

        student_tab, teacher_tab = st.tabs(["Student", "Teacher"])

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
                s_usn = st.text_input(
                    "USN",
                    placeholder="1MS22CS001",
                    max_chars=50,
                    key="student_login_usn",
                )
                s_dob = st.date_input(
                    "Birthdate",
                    value=date(2005, 1, 1),
                    min_value=date(1970, 1, 1),
                    max_value=date.today(),
                    format="YYYY-MM-DD",
                    key="student_login_dob",
                )
                s_id_card = st.text_input(
                    "ID card number",
                    type="password",
                    placeholder="College ID number",
                    max_chars=50,
                    key="student_login_id_card",
                )
                s_submit = st.form_submit_button(
                    "Continue as student" if student_mode == "Sign in" else "Create student account",
                    type="primary",
                    width="stretch",
                )

            if s_submit:
                errors = []
                if not s_usn.strip():
                    errors.append("USN is required.")
                if not s_id_card.strip():
                    errors.append("ID card number is required.")
                if errors:
                    st.error(" ".join(errors))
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
                        st.error(err or "Authentication failed.")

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
                t_name = st.text_input(
                    "Name",
                    placeholder="Dr. Ananya Rao",
                    max_chars=100,
                    key="teacher_login_name",
                )
                t_email = st.text_input(
                    "Email",
                    placeholder="ananya@college.edu",
                    max_chars=120,
                    key="teacher_login_email",
                )
                t_password = st.text_input(
                    "Password",
                    type="password",
                    placeholder="Password" if teacher_mode == "Sign in" else "Min. 6 characters",
                    max_chars=128,
                    key="teacher_login_password",
                )
                t_submit = st.form_submit_button(
                    "Continue as teacher" if teacher_mode == "Sign in" else "Create teacher account",
                    type="primary",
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
                    st.error(" ".join(errors))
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
                        st.error(err or "Authentication failed.")

        st.caption("Credentials are salted and hashed before storage.")


# ---------------------------------------------------------------------------
# Student Portal (Submit feedback & My feedback only)
# ---------------------------------------------------------------------------
elif current_user["role"] == "student":
    selected_page = st.session_state.student_nav_page
    student_usn_value = current_user["student_usn"]

    if selected_page == "Submit feedback":
        last_submitted = st.session_state.last_submitted_feedback

        if last_submitted is not None:
            with st.container(horizontal=True, vertical_alignment="center"):
                st.title("Submit feedback", anchor=False)
                st.markdown(render_status_badge("Submitted"))
            st.caption("Your feedback has been saved.")

            with st.container(border=True):
                st.success(
                    f"Feedback #{last_submitted['id']} submitted successfully.",
                    icon=":material/check_circle:",
                )
                st.table(
                    {
                        "Student USN": last_submitted["student_usn"],
                        "Course": last_submitted["course"],
                        "Rating": f"{last_submitted['rating']} / 5",
                        "Comments": last_submitted["comments"],
                        "Status": last_submitted["status"],
                        "Submitted At": last_submitted["created_at"],
                    },
                    border="horizontal",
                    alt="Summary of the feedback record just submitted by the student",
                )
                st.button(
                    "Submit another feedback",
                    type="primary",
                    icon=":material/add:",
                    on_click=start_new_feedback,
                )
        else:
            with st.container(horizontal=True, vertical_alignment="center"):
                st.title("Submit feedback", anchor=False)
                st.markdown(render_status_badge("Submitting"))
            st.caption("One entry per course. Status changes to Submitted after you submit.")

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
                        "Rating",
                        options=[1, 2, 3, 4, 5],
                        index=4,
                        format_func=lambda r: f"{r} / 5",
                        key=f"add_rating_{version}",
                    )
                with col2:
                    course = st.text_input(
                        "Course",
                        placeholder="Database Management Systems",
                        max_chars=120,
                        key=f"add_course_{version}",
                    )
                    st.text_input(
                        "Status",
                        value="Submitting",
                        disabled=True,
                        key=f"add_status_preview_{version}",
                    )

                comments = st.text_area(
                    "Comments",
                    placeholder="Share concise feedback about content, pace, or labs.",
                    height=170,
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
                    errors.append("Course is required.")
                if not comments.strip():
                    errors.append("Comments are required.")

                if errors:
                    st.error(" ".join(errors))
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
                        st.session_state.last_submitted_feedback = created
                        st.rerun()
                    else:
                        st.error(err or "Submission failed.")

    elif selected_page == "My feedback":
        with st.container(horizontal=True, vertical_alignment="center"):
            st.title("My feedback", anchor=False)
            if st.button("Refresh", icon=":material/refresh:", key="my_feedback_refresh"):
                st.rerun()

        ok, records, err = fetch_my_feedback()
        if not ok:
            st.error(err or "Unable to load your feedback.")
        elif not records:
            st.info("No submissions yet.", icon=":material/inbox:")
        else:
            st.caption(f"{len(records)} submission(s) for `{student_usn_value}`")
            render_feedback_table(
                records,
                alt="Course feedback records submitted by the logged-in student",
            )


# ---------------------------------------------------------------------------
# Teacher Portal (read-only feedback content; review status & delete only)
# ---------------------------------------------------------------------------
else:
    selected_page = st.session_state.teacher_nav_page

    # --- Dashboard (Bento analytics grid with gradients, sparklines & gauge) ---
    if selected_page == "Dashboard":
        with st.container(horizontal=True, vertical_alignment="center"):
            st.title("Dashboard", icon=":material/insights:", anchor=False)
            if st.button("Refresh", icon=":material/refresh:", key="dash_refresh"):
                st.rerun()
        st.caption("Live feedback intelligence powered by FastAPI & SQLite.")

        stats_ok, stats, stats_err = fetch_dashboard_stats()
        records_ok, records, records_err = fetch_all_feedback()

        if not stats_ok or stats is None:
            st.error(stats_err or "Failed to load statistics.")
        else:
            total = int(stats["total_feedback"])
            submitted = int(stats["submitted_count"])
            reviewed = int(stats["reviewed_count"])
            review_rate = float(stats.get("review_rate", 0.0))
            avg_rating = float(stats["average_rating"])
            rating_dist: dict[str, int] = stats["rating_distribution"]
            course_stats: list[dict[str, Any]] = stats.get("course_stats", [])
            trend_points: list[dict[str, Any]] = stats.get("trend_points", [])

            total_spark = stats.get("total_sparkline") or None
            submitted_spark = stats.get("submitted_sparkline") or None
            reviewed_spark = stats.get("reviewed_sparkline") or None
            avg_spark = stats.get("avg_rating_sparkline") or None

            # Row 1: KPI cards with live sparklines
            kpi_cols = st.columns(4)
            with kpi_cols[0]:
                st.metric(
                    "Total feedback",
                    total,
                    border=True,
                    chart_data=total_spark,
                    chart_type="area",
                )
            with kpi_cols[1]:
                st.metric(
                    "Submitted",
                    submitted,
                    border=True,
                    chart_data=submitted_spark,
                    chart_type="bar",
                )
            with kpi_cols[2]:
                st.metric(
                    "Reviewed",
                    reviewed,
                    border=True,
                    chart_data=reviewed_spark,
                    chart_type="area",
                )
            with kpi_cols[3]:
                avg_display = f"{avg_rating:.2f} / 5" if total > 0 else "—"
                st.metric(
                    "Average rating",
                    avg_display,
                    border=True,
                    chart_data=avg_spark,
                    chart_type="line",
                )

            st.space("small")

            # Row 2: Bento trio (Gradient Bars | Glowing Arc Gauge | Rounded Donut)
            bento_a, bento_b, bento_c = st.columns([1.35, 0.95, 1.05])

            with bento_a:
                with st.container(border=True):
                    st.subheader("Rating distribution", icon=":material/bar_chart:", anchor=False)
                    if total == 0:
                        st.info("No feedback yet.")
                    else:
                        dist_df = pd.DataFrame(
                            {
                                "Rating": [f"{score}★" for score in range(1, 6)],
                                "Count": [
                                    int(rating_dist.get(str(score), 0)) for score in range(1, 6)
                                ],
                            }
                        )
                        st.echarts_chart(
                            {
                                "tooltip": {
                                    "trigger": "axis",
                                    "axisPointer": {"type": "shadow"},
                                },
                                "dataset": {"source": dist_df},
                                "grid": {"left": 38, "right": 18, "top": 30, "bottom": 34},
                                "xAxis": {
                                    "type": "category",
                                    "axisLine": {"show": False},
                                    "axisTick": {"show": False},
                                },
                                "yAxis": {
                                    "type": "value",
                                    "minInterval": 1,
                                    "splitLine": {"lineStyle": {"type": "dashed", "opacity": 0.16}},
                                },
                                "series": [
                                    {
                                        "type": "bar",
                                        "name": "Feedback",
                                        "barWidth": "46%",
                                        "encode": {"x": "Rating", "y": "Count"},
                                        "itemStyle": {
                                            "borderRadius": [10, 10, 3, 3],
                                            "shadowBlur": 14,
                                            "shadowColor": "rgba(99, 102, 241, 0.35)",
                                            "color": {
                                                "type": "linear",
                                                "x": 0,
                                                "y": 0,
                                                "x2": 0,
                                                "y2": 1,
                                                "colorStops": [
                                                    {"offset": 0, "color": "#38BDF8"},
                                                    {"offset": 0.55, "color": "#818CF8"},
                                                    {"offset": 1, "color": "#4F46E5"},
                                                ],
                                            },
                                        },
                                        "label": {"show": True, "position": "top", "fontWeight": 600},
                                    }
                                ],
                            },
                            height=310,
                            alt="Gradient bar chart of feedback counts across ratings 1 through 5",
                        )

            with bento_b:
                with st.container(border=True):
                    st.subheader("Review progress", icon=":material/speed:", anchor=False)
                    st.echarts_chart(
                        {
                            "series": [
                                {
                                    "type": "gauge",
                                    "startAngle": 215,
                                    "endAngle": -35,
                                    "min": 0,
                                    "max": 100,
                                    "radius": "88%",
                                    "center": ["50%", "58%"],
                                    "progress": {
                                        "show": True,
                                        "width": 16,
                                        "roundCap": True,
                                        "itemStyle": {
                                            "shadowBlur": 16,
                                            "shadowColor": "rgba(45, 212, 191, 0.45)",
                                            "color": {
                                                "type": "linear",
                                                "x": 0,
                                                "y": 1,
                                                "x2": 1,
                                                "y2": 0,
                                                "colorStops": [
                                                    {"offset": 0, "color": "#38BDF8"},
                                                    {"offset": 1, "color": "#2DD4BF"},
                                                ],
                                            },
                                        },
                                    },
                                    "pointer": {"show": False},
                                    "axisLine": {
                                        "roundCap": True,
                                        "lineStyle": {
                                            "width": 16,
                                            "color": [[1, "rgba(148, 163, 184, 0.16)"]],
                                        },
                                    },
                                    "axisTick": {"show": False},
                                    "splitLine": {"show": False},
                                    "axisLabel": {"show": False},
                                    "title": {
                                        "show": True,
                                        "offsetCenter": [0, "34%"],
                                        "fontSize": 13,
                                        "color": "#94A3B8",
                                    },
                                    "detail": {
                                        "valueAnimation": True,
                                        "offsetCenter": [0, "-4%"],
                                        "fontSize": 34,
                                        "fontWeight": 700,
                                        "formatter": "{value}%",
                                    },
                                    "data": [{"value": review_rate, "name": "Reviewed rate"}],
                                }
                            ]
                        },
                        height=310,
                        alt=f"Review completion gauge showing {review_rate:.1f}% of feedback reviewed",
                    )

            with bento_c:
                with st.container(border=True):
                    st.subheader("Status split", icon=":material/donut_large:", anchor=False)
                    if total == 0:
                        st.info("No feedback yet.")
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
                                "legend": {"bottom": 4, "itemWidth": 12, "itemHeight": 12},
                                "dataset": {"source": status_df},
                                "color": ["#818CF8", "#2DD4BF"],
                                "series": [
                                    {
                                        "type": "pie",
                                        "name": "Status",
                                        "radius": ["44%", "66%"],
                                        "center": ["50%", "44%"],
                                        "padAngle": 4,
                                        "itemStyle": {
                                            "borderRadius": 8,
                                            "shadowBlur": 12,
                                            "shadowColor": "rgba(15, 23, 42, 0.35)",
                                        },
                                        "encode": {"itemName": "Status", "value": "Count"},
                                        "label": {
                                            "show": True,
                                            "position": "inside",
                                            "formatter": "{@Count}",
                                            "color": "#090B10",
                                            "fontWeight": 700,
                                            "fontSize": 14,
                                        },
                                        "labelLine": {"show": False},
                                    }
                                ],
                            },
                            height=310,
                            alt="Rounded donut chart showing Submitted and Reviewed feedback counts",
                        )

            st.space("small")

            # Row 3: Bento analytics pair (Course Breakdown | Satisfaction Trend)
            row3_a, row3_b = st.columns([1.25, 1])

            with row3_a:
                with st.container(border=True):
                    st.subheader("Average rating by course", icon=":material/school:", anchor=False)
                    if not course_stats:
                        st.info("No course ratings yet.")
                    else:
                        course_df = pd.DataFrame(course_stats).sort_values(
                            by=["average_rating", "count"], ascending=[True, True]
                        )
                        chart_h = max(280, min(420, 70 + 38 * len(course_df)))
                        st.echarts_chart(
                            {
                                "tooltip": {
                                    "trigger": "axis",
                                    "axisPointer": {"type": "shadow"},
                                },
                                "dataset": {"source": course_df},
                                "grid": {"left": 14, "right": 48, "top": 18, "bottom": 26, "containLabel": True},
                                "xAxis": {
                                    "type": "value",
                                    "min": 0,
                                    "max": 5,
                                    "splitLine": {"lineStyle": {"type": "dashed", "opacity": 0.14}},
                                },
                                "yAxis": {
                                    "type": "category",
                                    "axisLine": {"show": False},
                                    "axisTick": {"show": False},
                                },
                                "series": [
                                    {
                                        "type": "bar",
                                        "name": "Avg rating",
                                        "barWidth": "54%",
                                        "encode": {
                                            "x": "average_rating",
                                            "y": "course",
                                            "tooltip": ["average_rating", "count", "reviewed_count"],
                                        },
                                        "itemStyle": {
                                            "borderRadius": [0, 8, 8, 0],
                                            "color": {
                                                "type": "linear",
                                                "x": 0,
                                                "y": 0,
                                                "x2": 1,
                                                "y2": 0,
                                                "colorStops": [
                                                    {"offset": 0, "color": "#4F46E5"},
                                                    {"offset": 0.55, "color": "#818CF8"},
                                                    {"offset": 1, "color": "#2DD4BF"},
                                                ],
                                            },
                                        },
                                        "label": {
                                            "show": True,
                                            "position": "right",
                                            "formatter": "{@average_rating}",
                                            "fontWeight": 600,
                                        },
                                    }
                                ],
                            },
                            height=chart_h,
                            alt="Horizontal gradient bar chart showing average student rating per course",
                        )

            with row3_b:
                with st.container(border=True):
                    st.subheader("Satisfaction trend", icon=":material/show_chart:", anchor=False)
                    if not trend_points:
                        st.info("No trend data yet.")
                    else:
                        trend_df = pd.DataFrame(trend_points)
                        st.echarts_chart(
                            {
                                "tooltip": {"trigger": "axis"},
                                "dataset": {"source": trend_df},
                                "grid": {"left": 38, "right": 20, "top": 28, "bottom": 34},
                                "xAxis": {
                                    "type": "category",
                                    "boundaryGap": False,
                                    "axisLine": {"show": False},
                                    "axisTick": {"show": False},
                                },
                                "yAxis": {
                                    "type": "value",
                                    "min": 0,
                                    "max": 5,
                                    "splitLine": {"lineStyle": {"type": "dashed", "opacity": 0.14}},
                                },
                                "series": [
                                    {
                                        "type": "line",
                                        "name": "Running avg",
                                        "smooth": True,
                                        "symbol": "circle",
                                        "symbolSize": 8,
                                        "encode": {
                                            "x": "label",
                                            "y": "running_average",
                                            "tooltip": ["running_average", "rating"],
                                        },
                                        "lineStyle": {
                                            "width": 3,
                                            "color": "#818CF8",
                                            "shadowBlur": 12,
                                            "shadowColor": "rgba(129, 140, 248, 0.55)",
                                        },
                                        "itemStyle": {
                                            "color": "#38BDF8",
                                            "borderColor": "#111520",
                                            "borderWidth": 2,
                                        },
                                        "areaStyle": {
                                            "color": {
                                                "type": "linear",
                                                "x": 0,
                                                "y": 0,
                                                "x2": 0,
                                                "y2": 1,
                                                "colorStops": [
                                                    {"offset": 0, "color": "rgba(129, 140, 248, 0.42)"},
                                                    {"offset": 0.65, "color": "rgba(56, 189, 248, 0.14)"},
                                                    {"offset": 1, "color": "rgba(17, 21, 32, 0.0)"},
                                                ],
                                            }
                                        },
                                    }
                                ],
                            },
                            height=280,
                            alt="Smooth gradient area chart tracking running average rating across submissions",
                        )

            st.space("small")

            # Row 4: Recent feedback stream
            with st.container(border=True):
                st.subheader("Recent feedback", icon=":material/history:", anchor=False)
                if not records_ok:
                    st.error(records_err or "Failed to load recent feedback.")
                elif not records:
                    st.info("No feedback submitted yet.")
                else:
                    render_feedback_table(
                        records[:5],
                        alt="Five most recently added course feedback records",
                    )

    # --- All feedback ---
    elif selected_page == "All feedback":
        with st.container(horizontal=True, vertical_alignment="center"):
            st.title("All feedback", anchor=False)
            if st.button("Refresh", icon=":material/refresh:", key="view_refresh"):
                st.rerun()

        ok, records, err = fetch_all_feedback()
        if not ok:
            st.error(err or "Unable to retrieve feedback.")
        elif not records:
            st.info("No feedback records yet.", icon=":material/inbox:")
        else:
            st.caption(f"{len(records)} record(s)")
            render_feedback_table(records, alt="All submitted course feedback records")

    # --- Manage (read-only details, status toggle, confirmed delete) ---
    elif selected_page == "Manage":
        with st.container(horizontal=True, vertical_alignment="center"):
            st.title("Manage feedback", anchor=False)
            if st.button("Refresh", icon=":material/refresh:", key="manage_refresh"):
                st.rerun()
        st.caption("Submitted content is read-only. Update review status or remove a record.")

        ok, records, err = fetch_all_feedback()
        if not ok:
            st.error(err or "Unable to retrieve feedback.")
        elif not records:
            st.info("No feedback records to manage.", icon=":material/inbox:")
        else:
            record_map = {int(rec["id"]): rec for rec in records}
            record_ids = list(record_map.keys())

            selected_id = st.selectbox(
                "Record",
                options=record_ids,
                format_func=lambda rid: (
                    f"#{rid} · {record_map[rid]['student_usn']} · "
                    f"{record_map[rid]['course']} · {record_map[rid]['status']}"
                ),
                key="manage_selected_id",
            )
            current = record_map[int(selected_id)]

            tab_review, tab_delete = st.tabs(["Review status", "Delete"])

            with tab_review:
                with st.container(border=True):
                    head_left, head_right = st.columns([3, 1.3], vertical_alignment="center")
                    with head_left:
                        st.markdown(
                            f"**Feedback #{current['id']}** &nbsp; {render_status_badge(current['status'])}"
                        )
                        st.caption(
                            f"Created {current['created_at']} · Updated {current['updated_at']}"
                        )
                    with head_right:
                        next_status = "Reviewed" if current["status"] == "Submitted" else "Submitted"
                        toggle_label = (
                            "Mark Reviewed" if next_status == "Reviewed" else "Revert to Submitted"
                        )
                        if st.button(
                            toggle_label,
                            type="primary" if next_status == "Reviewed" else "secondary",
                            icon=":material/sync_alt:",
                            width="stretch",
                            key=f"quick_status_{current['id']}",
                        ):
                            upd_ok, upd_data, upd_err, code = api_request(
                                "PATCH",
                                f"/feedback/{current['id']}/status",
                                json_data={"status": next_status},
                            )
                            _handle_unauthorized(code)
                            if upd_ok and isinstance(upd_data, dict):
                                st.session_state.flash_success = (
                                    f"Feedback #{current['id']} marked as {upd_data['status']}."
                                )
                                st.rerun()
                            else:
                                st.error(upd_err or "Failed to update status.")

                    st.divider()
                    st.table(
                        {
                            "Student USN": current["student_usn"],
                            "Course": current["course"],
                            "Rating": f"{current['rating']} / 5",
                            "Comments": current["comments"],
                            "Status": current["status"],
                        },
                        border="horizontal",
                        alt="Read-only details of the selected student feedback record",
                    )

            with tab_delete:
                with st.container(border=True):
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

                    st.warning("Permanent action. This cannot be undone.")

                    confirm_delete = st.checkbox(
                        f"Confirm deletion of feedback #{current['id']}",
                        key=f"confirm_delete_{current['id']}",
                    )

                    if st.button(
                        "Delete record",
                        type="primary",
                        icon=":material/delete:",
                        disabled=not confirm_delete,
                        key=f"delete_btn_{current['id']}",
                    ):
                        del_ok, _, del_err, code = api_request(
                            "DELETE", f"/feedback/{current['id']}"
                        )
                        _handle_unauthorized(code)
                        if del_ok:
                            st.session_state.flash_success = (
                                f"Feedback #{current['id']} deleted."
                            )
                            st.rerun()
                        else:
                            st.error(del_err or "Deletion failed.")

    # --- Search ---
    elif selected_page == "Search":
        st.title("Search & filter", anchor=False)
        st.caption("Filter records across fields on the backend API.")

        with st.container(border=True):
            r1c1, r1c2, r1c3 = st.columns(3)
            with r1c1:
                q_id = st.text_input("Feedback ID", placeholder="e.g. 1", key="search_feedback_id")
            with r1c2:
                q_usn = st.text_input("Student USN", placeholder="e.g. CS00", key="search_student_usn")
            with r1c3:
                q_course = st.text_input("Course", placeholder="e.g. Database", key="search_course")

            r2c1, r2c2, r2c3 = st.columns([2, 1, 1])
            with r2c1:
                q_comments = st.text_input("Comments", placeholder="Keyword", key="search_comments")
            with r2c2:
                q_rating = st.selectbox(
                    "Rating",
                    options=["All", 1, 2, 3, 4, 5],
                    format_func=lambda val: "All ratings" if val == "All" else f"{val} / 5",
                    key="search_rating",
                )
            with r2c3:
                q_status = st.selectbox(
                    "Status",
                    options=["All", "Submitted", "Reviewed"],
                    format_func=lambda val: "All statuses" if val == "All" else val,
                    key="search_status",
                )

            st.button(
                "Clear filters",
                icon=":material/filter_alt_off:",
                on_click=clear_search_filters,
            )

        params: dict[str, Any] = {}
        active_labels: list[str] = []

        if q_id.strip():
            params["feedback_id"] = q_id.strip()
            active_labels.append(f"ID ~ '{q_id.strip()}'")
        if q_usn.strip():
            params["student_usn"] = q_usn.strip()
            active_labels.append(f"USN ~ '{q_usn.strip()}'")
        if q_course.strip():
            params["course"] = q_course.strip()
            active_labels.append(f"Course ~ '{q_course.strip()}'")
        if q_comments.strip():
            params["comments"] = q_comments.strip()
            active_labels.append(f"Comments ~ '{q_comments.strip()}'")
        if q_rating != "All":
            params["rating"] = int(q_rating)
            active_labels.append(f"Rating = {q_rating}")
        if q_status != "All":
            params["status"] = q_status
            active_labels.append(f"Status = {q_status}")

        if active_labels:
            st.caption("Filters: " + " · ".join(active_labels))

        search_ok, results, search_err, code = api_request("GET", "/feedback/search", params=params)
        _handle_unauthorized(code)
        if not search_ok:
            st.error(search_err or "Search failed.")
        elif not results:
            st.info("No matching records.", icon=":material/search_off:")
        else:
            st.caption(f"{len(results)} match(es)")
            render_feedback_table(
                results,
                alt="Filtered course feedback records matching the current search criteria",
            )
