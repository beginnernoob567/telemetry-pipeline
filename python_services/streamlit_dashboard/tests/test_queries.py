from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest
import queries


@pytest.fixture(autouse=True)
def clear_query_cache():
    queries.fetch.clear()
    yield
    queries.fetch.clear()


@pytest.fixture
def fetch(monkeypatch):
    mock = MagicMock(return_value=[])
    monkeypatch.setattr(queries, "fetch", mock)
    return mock


def test_fetch_returns_dicts(monkeypatch):
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = [{"count": 2}]
    monkeypatch.setattr(queries, "get_connection", lambda: connection)
    assert queries.fetch("SELECT %s", (2,)) == [{"count": 2}]
    cursor.execute.assert_called_once_with("SELECT %s", (2,))
    connection.close.assert_called_once_with()


@pytest.mark.parametrize("stage", ["connect", "execute"])
def test_fetch_handles_database_error(monkeypatch, caplog, stage):
    connect = MagicMock()
    if stage == "connect":
        connect.side_effect = queries.psycopg2.OperationalError("offline")
    else:
        cursor = connect.return_value.cursor.return_value.__enter__.return_value
        cursor.execute.side_effect = queries.psycopg2.DatabaseError("failed")
    monkeypatch.setattr(queries, "get_connection", connect)
    with pytest.raises(
        queries.DashboardDataError,
        match="temporarily unavailable",
    ):
        queries.fetch("SELECT 1")

    assert "Query failed" in caplog.text

    if stage == "execute":
        connect.return_value.close.assert_called_once_with()


@pytest.mark.parametrize(
    "rows, expected",
    [
        ([], {"healthy": 0, "unhealthy": 0, "disconnected": 0}),
        ([{"status": "unhealthy", "count": 3}], {"healthy": 0, "unhealthy": 3, "disconnected": 0}),
    ],
)
def test_fleet_summary(fetch, rows, expected):
    fetch.return_value = rows
    assert queries.get_fleet_summary() == expected


@pytest.mark.parametrize(
    "rows, expected",
    [
        ([], {"CRITICAL": 0, "WARNING": 0, "INFO": 0}),
        ([{"severity": "WARNING", "count": 4}], {"CRITICAL": 0, "WARNING": 4, "INFO": 0}),
    ],
)
def test_alert_counts(fetch, rows, expected):
    fetch.return_value = rows
    assert queries.get_alert_counts() == expected


@pytest.mark.parametrize("metrics", [{"temperature": 25}, '{"temperature": 25}'])
def test_telemetry_expansion(fetch, metrics):
    timestamp = datetime(2026, 12, 24, tzinfo=UTC)
    fetch.return_value = [{"timestamp": timestamp, "metrics": metrics}]
    assert queries.get_device_telemetry("device-1", 15) == [
        {"timestamp": timestamp, "temperature": 25}
    ]
    assert fetch.call_args.args[1] == ("device-1", "15", queries.MAX_TELEMETRY_ROWS)


def test_empty_telemetry(fetch):
    assert queries.get_device_telemetry("missing") == []


@pytest.mark.parametrize(
    "rows, expected", [([], None), ([{"status": "healthy"}], {"status": "healthy"})]
)
def test_device_status(fetch, rows, expected):
    fetch.return_value = rows
    assert queries.get_device_status("device-1") == expected
    assert fetch.call_args.args[1] == ("device-1",)


@pytest.mark.parametrize("rows, expected", [([], 0), ([{"count": 7}], 7)])
def test_failure_count(fetch, rows, expected):
    fetch.return_value = rows
    assert queries.get_failure_count() == expected


@pytest.mark.parametrize(
    "function, args, params",
    [
        ("get_recent_failures", (20, 40), (20, 40)),
        ("get_device_alert_history", ("device-1", 200), ("device-1", 200)),
        ("get_fleet_status", (), (queries.MAX_FLEET_ROWS,)),
        ("get_current_alerts", (), (queries.MAX_ACTIVE_ALERTS,)),
    ],
)
def test_query_forwarding(fetch, function, args, params):
    fetch.return_value = [{"example": 1}]
    assert getattr(queries, function)(*args) == fetch.return_value
    assert (fetch.call_args.args[1] if len(fetch.call_args.args) > 1 else ()) == params


def test_recent_failures_excludes_sensitive_columns(fetch):
    fetch.return_value = []

    queries.get_recent_failures()

    sql = fetch.call_args.args[0].lower()

    assert "raw_payload" not in sql
    assert "error_reason" not in sql
    assert "failure_id" in sql
    assert "received_at" in sql
    assert "resolved" in sql


def test_connection_requires_password(monkeypatch):
    monkeypatch.setattr(queries, "POSTGRES_PASSWORD", None)

    connect = MagicMock()
    monkeypatch.setattr(queries.psycopg2, "connect", connect)

    with pytest.raises(RuntimeError, match="POSTGRES_PASSWORD"):
        queries.get_connection()

    connect.assert_not_called()


def test_connection_timeouts(monkeypatch):
    monkeypatch.setattr(queries, "POSTGRES_PASSWORD", "test-password")
    connect = MagicMock()
    monkeypatch.setattr(queries.psycopg2, "connect", connect)

    queries.get_connection()

    kwargs = connect.call_args.kwargs
    assert kwargs["connect_timeout"] == 3
    assert "statement_timeout=5000" in kwargs["options"]
    assert "lock_timeout=2000" in kwargs["options"]


def test_successful_queries_are_cached(monkeypatch):
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = [{"count": 2}]
    connect = MagicMock(return_value=connection)
    monkeypatch.setattr(queries, "get_connection", connect)

    assert queries.fetch("SELECT 2") == [{"count": 2}]
    assert queries.fetch("SELECT 2") == [{"count": 2}]

    connect.assert_called_once_with()
    connection.close.assert_called_once_with()


def test_failed_queries_are_not_cached(monkeypatch):
    connect = MagicMock(side_effect=queries.psycopg2.OperationalError("offline"))
    monkeypatch.setattr(queries, "get_connection", connect)

    for _ in range(2):
        with pytest.raises(queries.DashboardDataError):
            queries.fetch("SELECT 1")

    assert connect.call_count == 2


@pytest.mark.parametrize(
    "minutes, expected",
    [(0, "5"), (15, "15"), (1000, "60")],
)
def test_telemetry_window_is_bounded(fetch, minutes, expected):
    queries.get_device_telemetry("device-1", minutes)
    assert fetch.call_args.args[1] == ("device-1", expected, queries.MAX_TELEMETRY_ROWS)


def test_telemetry_is_returned_in_chronological_order(fetch):
    older = datetime(2026, 12, 24, 10, tzinfo=UTC)
    newer = datetime(2026, 12, 24, 11, tzinfo=UTC)

    fetch.return_value = [
        {"timestamp": newer, "metrics": {"temperature": 30}},
        {"timestamp": older, "metrics": {"temperature": 20}},
    ]

    rows = queries.get_device_telemetry("device-1")
    assert [row["timestamp"] for row in rows] == [older, newer]


def test_alert_history_limit_is_bounded(fetch):
    queries.get_device_alert_history("device-1", limit=10000)
    assert fetch.call_args.args[1] == ("device-1", queries.MAX_ALERT_HISTORY)


def test_failure_pagination_is_bounded(fetch):
    queries.get_recent_failures(limit=10000, offset=100000)
    assert fetch.call_args.args[1] == (
        queries.MAX_FAILURE_PAGE_SIZE,
        queries.MAX_FAILURE_OFFSET,
    )


@pytest.mark.parametrize(
    "function, args",
    [
        ("get_current_alerts", ()),
        ("get_device_alert_history", ("device-1",)),
    ],
)
def test_public_alert_queries_exclude_private_messages(fetch, function, args):
    getattr(queries, function)(*args)

    sql = fetch.call_args.args[0].lower()

    assert "message" not in sql
    assert "raw_payload" not in sql
    assert "error_reason" not in sql
