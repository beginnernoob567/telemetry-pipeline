# streamlit_dashboard/queries.py
import json
import logging
from contextlib import closing

import psycopg2
import psycopg2.extras
import streamlit as st
from config import (
    POSTGRES_DB,
    POSTGRES_HOST,
    POSTGRES_PASSWORD,
    POSTGRES_PORT,
    POSTGRES_USER,
)

logger = logging.getLogger(__name__)

QUERY_CACHE_TTL_SECONDS = 10
QUERY_CACHE_MAX_ENTRIES = 128
MAX_TELEMETRY_ROWS = 10_000
MAX_FLEET_ROWS = 100
MAX_ACTIVE_ALERTS = 100
MAX_ALERT_HISTORY = 200
MAX_FAILURE_PAGE_SIZE = 20
MAX_FAILURE_OFFSET = 980


class DashboardDataError(RuntimeError):
    """Dashboard data could not be retrieved."""


def get_connection():
    if not POSTGRES_PASSWORD:
        raise RuntimeError("POSTGRES_PASSWORD must be configured")

    return psycopg2.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        dbname=POSTGRES_DB,
        user=POSTGRES_USER,
        password=POSTGRES_PASSWORD,
        connect_timeout=3,
        options="-c statement_timeout=5000 -c lock_timeout=2000",
    )


@st.cache_data(
    ttl=QUERY_CACHE_TTL_SECONDS,
    max_entries=QUERY_CACHE_MAX_ENTRIES,
    show_spinner=False,
)
def fetch(query: str, params: tuple = ()) -> list[dict]:
    """Execute a bounded read query and cache successful results."""
    try:
        with closing(get_connection()) as conn, conn:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(query, params)
                return [dict(r) for r in cur.fetchall()]
    except (psycopg2.Error, RuntimeError) as exc:
        logger.exception("Query failed")
        raise DashboardDataError("Telemetry data is temporarily unavailable.") from exc


# ── Fleet overview ────────────────────────────────────────────────────────────


def get_fleet_status() -> list[dict]:
    return fetch(
        """
        SELECT
            device_id,
            device_type,
            status,
            since,
            last_seen
        FROM device_status
        ORDER BY
            CASE status
                WHEN 'unhealthy'    THEN 1
                WHEN 'disconnected' THEN 2
                ELSE 3
            END,
            device_id
        LIMIT %s
        """,
        (MAX_FLEET_ROWS,),
    )


def get_fleet_summary() -> dict:
    """Counts per status for the summary metric cards."""
    rows = fetch(
        """
        SELECT status, COUNT(*) as count
        FROM device_status
        GROUP BY status
        """
    )
    summary = {"healthy": 0, "unhealthy": 0, "disconnected": 0}
    for row in rows:
        summary[row["status"]] = row["count"]
    return summary


# ── Active alerts ─────────────────────────────────────────────────────────────


def get_current_alerts() -> list[dict]:
    return fetch(
        """
        SELECT
            device_id,
            metric,
            value,
            severity,
            detection_layer,
            first_seen,
            last_updated
        FROM current_alerts
        ORDER BY
            CASE severity
                WHEN 'CRITICAL' THEN 1
                WHEN 'WARNING'  THEN 2
                ELSE 3
            END,
            last_updated DESC
        LIMIT %s
        """,
        (MAX_ACTIVE_ALERTS,),
    )


def get_alert_counts() -> dict:
    """Alert counts per severity for summary cards."""
    rows = fetch(
        """
        SELECT severity, COUNT(*) as count
        FROM current_alerts
        GROUP BY severity
        """
    )
    counts = {"CRITICAL": 0, "WARNING": 0, "INFO": 0}
    for row in rows:
        counts[row["severity"]] = row["count"]
    return counts


# ── Per-device ────────────────────────────────────────────────────────────────


def get_device_telemetry(
    device_id: str,
    minutes: int = 30,
) -> list[dict]:
    """
    Returns recent telemetry for one device.
    Expands the metrics JSONB into flat rows for charting.
    """
    minutes = max(5, min(int(minutes), 60))

    rows = fetch(
        """
        SELECT timestamp, metrics
        FROM telemetry
        WHERE
            device_id = %s
            AND timestamp > NOW() - (%s || ' minutes')::INTERVAL
        ORDER BY timestamp DESC
        LIMIT %s
        """,
        (device_id, str(minutes), MAX_TELEMETRY_ROWS),
    )
    # expand JSONB metrics into flat structure
    expanded = []
    for row in reversed(rows):
        metrics = row["metrics"]
        if isinstance(metrics, str):
            metrics = json.loads(metrics)
        expanded.append(
            {
                "timestamp": row["timestamp"],
                **metrics,
            }
        )
    return expanded


def get_device_alert_history(
    device_id: str,
    limit: int = 50,
) -> list[dict]:
    return fetch(
        """
        SELECT
            metric,
            value,
            severity,
            detection_layer,
            timestamp
        FROM alert_history
        WHERE device_id = %s
        ORDER BY timestamp DESC
        LIMIT %s
        """,
        (device_id, max(1, min(int(limit), MAX_ALERT_HISTORY))),
    )


def get_device_status(device_id: str) -> dict | None:
    rows = fetch(
        """
        SELECT device_id, device_type, status, since, last_seen
        FROM device_status
        WHERE device_id = %s
        """,
        (device_id,),
    )
    return rows[0] if rows else None


# ── Failures ──────────────────────────────────────────────────────────────────


def get_recent_failures(limit: int = 20, offset: int = 0) -> list[dict]:
    return fetch(
        """
        SELECT failure_id, received_at, resolved
        FROM failures
        ORDER BY received_at DESC
        LIMIT %s OFFSET %s
        """,
        (
            max(1, min(int(limit), MAX_FAILURE_PAGE_SIZE)),
            max(0, min(int(offset), MAX_FAILURE_OFFSET)),
        ),
    )


def get_failure_count() -> int:
    rows = fetch("SELECT COUNT(*) as count FROM failures WHERE resolved = FALSE")
    return rows[0]["count"] if rows else 0
