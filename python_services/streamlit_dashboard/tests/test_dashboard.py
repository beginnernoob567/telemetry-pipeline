from datetime import UTC, datetime
from unittest.mock import MagicMock, call

import dashboard
import pytest


@pytest.mark.parametrize(
    "seconds, expected",
    [(0, "0s"), (59.9, "59s"), (60, "1m 0s"), (3599, "59m 59s"), (3600, "1h 0m"), (7260, "2h 1m")],
)
def test_format_duration(seconds, expected):
    assert dashboard._format_duration(seconds) == expected


@pytest.mark.parametrize(
    "value, expected",
    [
        (None, "—"),
        (datetime(2026, 12, 24, 12, 30, 45, tzinfo=UTC), "12:30:45"),
        ("unknown", "unknown"),
    ],
)
def test_format_time(value, expected):
    assert dashboard._fmt_time(value) == expected


def test_empty_fleet_summary(monkeypatch):
    st = MagicMock()
    st.columns.return_value = [MagicMock() for _ in range(5)]
    monkeypatch.setattr(dashboard, "st", st)
    monkeypatch.setattr(dashboard, "get_fleet_summary", lambda: {"healthy": 2})
    monkeypatch.setattr(dashboard, "get_alert_counts", lambda: {"WARNING": 2, "CRITICAL": 1})
    monkeypatch.setattr(dashboard, "get_failure_count", lambda: 4)
    monkeypatch.setattr(dashboard, "get_fleet_status", lambda: [])
    callback = MagicMock()
    dashboard.render(callback)
    assert st.metric.call_args_list == [
        call("✅ Healthy", 2),
        call("🔴 Unhealthy", 0),
        call("⚫ Disconnected", 0),
        call("🚨 Active Alerts", 3),
        call("⚠️ Failures", 4),
    ]
    st.info.assert_called_once()
    callback.assert_not_called()
