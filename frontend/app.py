"""Streamlit frontend for the Course Feedback Collector.

Architecture rule:
This frontend communicates exclusively with the FastAPI backend via HTTP requests.
It never connects to the database or executes SQL directly.
"""

import os
from typing import Any

import pandas as pd
import requests
import streamlit as st

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
REQUEST_TIMEOUT = 10

NAV_PAGES = [
    "Dashboard",
    "Add feedback",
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
        "nav_page": "Dashboard",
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
) -> tuple[bool, Any, str | None]:
    """Send an HTTP request to the FastAPI backend and return (ok, data, error)."""
    url = f"{API_BASE_URL}{path}"
    try:
        response = requests.request(
            method=method,
            url=url,
            json=json_data,
            params=params,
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
        )
    except requests.exceptions.Timeout:
        return False, None, "The backend request timed out. Please try again."
    except requests.exceptions.RequestException as exc:
        return False, None, f"Network error while contacting API: {exc}"

    if 200 <= response.status_code < 300:
        if response.status_code == 204 or not response.text.strip():
            return True, None, None
        try:
            return True, response.json(), None
        except ValueError:
            return False, None, "Received an invalid JSON response from the backend."

    return False, None, _extract_error_message(response)


def fetch_health() -> bool:
    ok, data, _ = api_request("GET", "/health")
    return ok and isinstance(data, dict) and data.get("status") == "ok"


def fetch_all_feedback() -> tuple[bool, list[dict[str, Any]], str | None]:
    ok, data, err = api_request("GET", "/feedback")
    if ok and isinstance(data, list):
        return True, data, None
    return False, [], err or "Unable to load feedback records."


def fetch_dashboard_stats() -> tuple[bool, dict[str, Any] | None, str | None]:
    ok, data, err = api_request("GET", "/dashboard/stats")
    if ok and isinstance(data, dict):
        return True, data, None
    return False, None, err or "Unable to load dashboard statistics."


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
            "ID": st.column_config.NumberColumn("ID", format="%d", width="small"),
            "Student USN": st.column_config.TextColumn("Student USN", width="small"),
            "Course": st.column_config.TextColumn("Course", width="medium"),
            "Rating": st.column_config.NumberColumn("Rating", format="%d / 5", width="small"),
            "Comments": st.column_config.TextColumn("Comments", width="large"),
            "Status": st.column_config.TextColumn("Status", width="small"),
            "Created At": st.column_config.TextColumn("Created At", width="medium"),
            "Updated At": st.column_config.TextColumn("Updated At", width="medium"),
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
# Sidebar navigation and backend status
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### :material/rate_review: Course Feedback Collector")
    st.caption("Academic feedback management system")
    st.divider()

    selected_page = st.radio(
        "Navigation",
        options=NAV_PAGES,
        key="nav_page",
        label_visibility="collapsed",
    )

    st.divider()
    api_online = fetch_health()
    if api_online:
        st.markdown(":green-badge[:material/cloud_done: API connected]")
    else:
        st.markdown(":red-badge[:material/cloud_off: API offline]")
    st.caption(f"Backend: `{API_BASE_URL}`")
    if st.button("Refresh data", icon=":material/refresh:", width="stretch"):
        st.rerun()


show_flash_messages()


# ---------------------------------------------------------------------------
# Page 1: Dashboard
# ---------------------------------------------------------------------------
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
                            "Count": [int(rating_dist.get(str(score), 0)) for score in range(1, 6)],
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
                            "tooltip": {"trigger": "item", "formatter": "{b}: {c} ({d}%)"},
                            "legend": {"bottom": 0},
                            "dataset": {"source": status_df},
                            "series": [
                                {
                                    "type": "pie",
                                    "name": "Review status",
                                    "radius": ["42%", "70%"],
                                    "center": ["50%", "44%"],
                                    "encode": {"itemName": "Status", "value": "Count"},
                                    "label": {"show": True, "formatter": "{b}: {c}"},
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
                st.info(
                    "No feedback records exist yet. Open Add feedback from the sidebar to create one."
                )
            else:
                render_feedback_table(
                    records[:5],
                    alt="Five most recently added course feedback records",
                )


# ---------------------------------------------------------------------------
# Page 2: Add feedback
# ---------------------------------------------------------------------------
elif selected_page == "Add feedback":
    st.title("Add feedback", anchor=False)
    st.caption(
        "Submit student feedback for a course. Each student can submit one feedback entry per course, "
        "and new records default to status Submitted."
    )

    version = st.session_state.add_form_version

    with st.form(key=f"add_feedback_form_{version}", border=True):
        col1, col2 = st.columns(2)
        with col1:
            student_usn = st.text_input(
                "Student USN *",
                placeholder="e.g. 1MS22CS001",
                max_chars=50,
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
        errors: list[str] = []
        if not student_usn.strip():
            errors.append("Student USN is required and cannot be blank.")
        if not course.strip():
            errors.append("Course is required and cannot be blank.")
        if not comments.strip():
            errors.append("Comments are required and cannot be blank.")

        if errors:
            st.error(" ".join(errors), title="Validation error", icon=":material/warning:")
        else:
            payload = {
                "student_usn": student_usn.strip(),
                "course": course.strip(),
                "rating": int(rating),
                "comments": comments.strip(),
            }
            ok, created, err = api_request("POST", "/feedback", json_data=payload)
            if ok and isinstance(created, dict):
                st.session_state.add_form_version += 1
                st.session_state.flash_success = (
                    f"Feedback #{created['id']} added for {created['student_usn']} "
                    f"({created['course']}) with status {created['status']}."
                )
                st.rerun()
            else:
                st.error(
                    err or "Could not save feedback.",
                    title="Submission failed",
                    icon=":material/error:",
                )


# ---------------------------------------------------------------------------
# Page 3: View feedback
# ---------------------------------------------------------------------------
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
            "No feedback records found yet. Use Add feedback in the sidebar to submit the first entry.",
            title="Empty database",
            icon=":material/inbox:",
        )
    else:
        st.caption(f"Showing {len(records)} feedback record(s) retrieved from FastAPI.")
        render_feedback_table(records, alt="Complete table of all submitted course feedback records")


# ---------------------------------------------------------------------------
# Page 4: Manage feedback (Edit, Status, Delete)
# ---------------------------------------------------------------------------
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
                        upd_ok, upd_data, upd_err = api_request(
                            "PUT", f"/feedback/{current['id']}", json_data=quick_payload
                        )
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
                    upd_ok, upd_data, upd_err = api_request(
                        "PUT", f"/feedback/{current['id']}", json_data=update_payload
                    )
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
                    del_ok, _, del_err = api_request("DELETE", f"/feedback/{current['id']}")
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


# ---------------------------------------------------------------------------
# Page 5: Search & filter
# ---------------------------------------------------------------------------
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
            st.button("Clear filters", icon=":material/filter_alt_off:", on_click=clear_search_filters)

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

    search_ok, results, search_err = api_request("GET", "/feedback/search", params=params)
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
