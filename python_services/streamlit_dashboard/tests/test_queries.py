from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest
import queries


@pytest.fixture
def fetch(monkeypatch):
    mock = MagicMock(return_value=[])
    monkeypatch.setattr(queries, "fetch", mock)
    return mock


def test_fetch_returns_dicts(monkeypatch):
    connection = MagicMock()
    cursor = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = [{"count": 2}]
    monkeypatch.setattr(queries, "get_connection", lambda: connection)
    assert queries.fetch("SELECT %s", (2,)) == [{"count": 2}]
    cursor.execute.assert_called_once_with("SELECT %s", (2,))


@pytest.mark.parametrize("stage", ["connect", "execute"])
def test_fetch_handles_database_error(monkeypatch, caplog, stage):
    connect = MagicMock()
    if stage == "connect":
        connect.side_effect = queries.psycopg2.OperationalError("offline")
    else:
        cursor = (
            connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        )
        cursor.execute.side_effect = queries.psycopg2.DatabaseError("failed")
    monkeypatch.setattr(queries, "get_connection", connect)
    assert queries.fetch("SELECT 1") == []
    assert "Query failed" in caplog.text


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
    assert fetch.call_args.args[1] == ("device-1", "15")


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
        ("get_fleet_status", (), ()),
        ("get_current_alerts", (), ()),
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
