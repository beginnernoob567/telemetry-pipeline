# streamlit_dashboard/dashboard.py
from datetime import UTC, datetime

import streamlit as st
from config import STATUS_ICONS
from queries import (
    MAX_ACTIVE_ALERTS,
    MAX_FAILURE_OFFSET,
    MAX_FAILURE_PAGE_SIZE,
    MAX_FLEET_ROWS,
    get_alert_counts,
    get_current_alerts,
    get_failure_count,
    get_fleet_status,
    get_fleet_summary,
    get_recent_failures,
)


def render(on_device_select):
    """
    Main fleet dashboard page.
    `on_device_select` is a callback that switches to the
    device detail page when a device row is clicked.
    """

    st.title("🏭 Telemetry Pipeline — Fleet Overview")
    st.caption(f"Last refreshed: {datetime.now(UTC).strftime('%H:%M:%S UTC')}")

    # ── Summary metric cards ──────────────────────────────────────────────────
    summary = get_fleet_summary()
    alert_counts = get_alert_counts()
    failure_count = get_failure_count()

    col1, col2, col3, col4, col5 = st.columns(5)

    with col1:
        st.metric("✅ Healthy", summary.get("healthy", 0))
    with col2:
        st.metric("🔴 Unhealthy", summary.get("unhealthy", 0))
    with col3:
        st.metric("⚫ Disconnected", summary.get("disconnected", 0))
    with col4:
        total_alerts = sum(alert_counts.values())
        st.metric("🚨 Active Alerts", total_alerts)
    with col5:
        st.metric("⚠️ Failures", failure_count)

    st.divider()

    # ── Fleet status table ────────────────────────────────────────────────────
    st.subheader("Fleet Status")

    fleet = get_fleet_status()

    if not fleet:
        st.info("No devices registered yet. Waiting for telemetry...")
        return

    if len(fleet) >= MAX_FLEET_ROWS:
        st.warning("Fleet display limit reached.")

    for device in fleet:
        status = device["status"]
        icon = STATUS_ICONS.get(status, "❓")
        since = device["since"]
        device["last_seen"]
        device_id = device["device_id"]

        # calculate how long in current status
        now = datetime.now(UTC)
        if since and hasattr(since, "replace"):
            delta = now - since.replace(tzinfo=UTC) if since.tzinfo is None else now - since
            since_str = _format_duration(delta.total_seconds())
        else:
            since_str = "—"

        col_icon, col_id, col_type, col_status, col_since, col_btn = st.columns(
            [0.5, 2, 1, 1.2, 1.5, 1]
        )

        with col_icon:
            st.text(icon)
        with col_id:
            st.text(device_id)
        with col_type:
            st.text(device["device_type"])
        with col_status:
            st.text(status.upper())
        with col_since:
            st.caption(f"{since_str}")
        with col_btn:
            if st.button("Details →", key=f"btn_{device_id}"):
                on_device_select(device_id)

    st.divider()

    # ── Active alerts panel ───────────────────────────────────────────────────
    st.subheader("🚨 Active Alerts")

    alerts = get_current_alerts()

    if not alerts:
        st.success("No active alerts recorded.")
    else:
        if len(alerts) >= MAX_ACTIVE_ALERTS:
            st.warning("Active alert display limit reached.")

        for alert in alerts:
            severity = alert["severity"]
            icon = {
                "CRITICAL": "🔴",
                "WARNING": "🟠",
                "INFO": "🔵",
            }.get(severity, "❓")

            with st.container(border=True):
                c1, c2, c3 = st.columns([2, 1, 1])

                with c1:
                    st.text(f"{icon} [{severity}] {alert['device_id']} — {alert['metric']}")

                with c2:
                    st.text(f"Layer: {alert['detection_layer']}")
                    st.caption(f"Value: `{alert['value']:.2f}`")

                with c3:
                    if alert["first_seen"]:
                        st.caption(f"Since: {_fmt_time(alert['first_seen'])}")
                    if alert["last_updated"]:
                        st.caption(f"Last: {_fmt_time(alert['last_updated'])}")

    st.divider()

    # ── Pipeline failures ─────────────────────────────────────────────────────
    st.subheader("⚠️ Pipeline Failures (DLQ)")

    if "dlq_page" not in st.session_state:
        st.session_state.dlq_page = 0

    max_page = MAX_FAILURE_OFFSET // MAX_FAILURE_PAGE_SIZE

    st.session_state.dlq_page = max(0, min(st.session_state.dlq_page, max_page))

    failures = get_recent_failures(
        limit=MAX_FAILURE_PAGE_SIZE,
        offset=st.session_state.dlq_page * MAX_FAILURE_PAGE_SIZE,
    )

    if not failures:
        if st.session_state.dlq_page == 0:
            st.success("No pipeline failures.")
        else:
            st.info("No more pipeline failures on this page.")
            if st.button("← Previous"):
                st.session_state.dlq_page -= 1
                st.rerun()
    else:
        for f in failures:
            with st.expander(
                f"Pipeline failure — {_fmt_time(f['received_at'])}",
                expanded=False,
            ):
                st.caption(f"Resolved: {'✅' if f['resolved'] else '❌'}")
                st.caption("Detailed diagnostics are restricted to operators.")

        c1, c2 = st.columns(2)
        with c1:
            if st.button("← Previous") and st.session_state.dlq_page > 0:
                st.session_state.dlq_page -= 1
                st.rerun()
        with c2:
            if st.button(
                "Next →",
                disabled=(
                    len(failures) < MAX_FAILURE_PAGE_SIZE or st.session_state.dlq_page >= max_page
                ),
            ):
                st.session_state.dlq_page += 1
                st.rerun()


def _format_duration(seconds: float) -> str:
    if seconds < 60:
        return f"{int(seconds)}s"
    elif seconds < 3600:
        return f"{int(seconds // 60)}m {int(seconds % 60)}s"
    else:
        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        return f"{h}h {m}m"


def _fmt_time(ts) -> str:
    if ts is None:
        return "—"
    if hasattr(ts, "strftime"):
        return ts.strftime("%H:%M:%S")
    return str(ts)
