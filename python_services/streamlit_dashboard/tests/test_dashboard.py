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


def test_public_fleet_rendering(monkeypatch):
    st = MagicMock()
    st.session_state = MagicMock()
    st.session_state.__contains__.return_value = True
    st.session_state.dlq_page = 0
    st.columns.side_effect = lambda spec: [
        MagicMock() for _ in range(spec if isinstance(spec, int) else len(spec))
    ]
    st.button.return_value = False

    monkeypatch.setattr(dashboard, "st", st)
    monkeypatch.setattr(dashboard, "get_fleet_summary", lambda: {"healthy": 1})
    monkeypatch.setattr(dashboard, "get_alert_counts", lambda: {})
    monkeypatch.setattr(dashboard, "get_failure_count", lambda: 1)

    monkeypatch.setattr(
        dashboard,
        "get_fleet_status",
        lambda: [
            {
                "device_id": "<b>synthetic-device</b>",
                "device_type": "pump",
                "status": "healthy",
                "since": None,
                "last_seen": None,
            }
        ],
    )

    monkeypatch.setattr(
        dashboard,
        "get_current_alerts",
        lambda: [
            {
                "severity": "WARNING",
                "device_id": "device-1",
                "metric": "temperature",
                "value": 80,
                "detection_layer": "threshold",
                "message": "SYNTHETIC_PRIVATE_ALERT",
                "first_seen": None,
                "last_updated": None,
            }
        ],
    )

    monkeypatch.setattr(
        dashboard,
        "get_recent_failures",
        lambda **kwargs: [
            {
                "failure_id": 1,
                "received_at": datetime(2026, 12, 24, tzinfo=UTC),
                "resolved": False,
                "raw_payload": "SYNTHETIC_PRIVATE_PAYLOAD",
                "error_reason": "SYNTHETIC_PRIVATE_ERROR",
            }
        ],
    )

    dashboard.render(MagicMock())

    st.text.assert_any_call("<b>synthetic-device</b>")

    rendered = str(st.mock_calls)

    assert "SYNTHETIC_PRIVATE_ALERT" not in rendered
    assert "SYNTHETIC_PRIVATE_PAYLOAD" not in rendered
    assert "SYNTHETIC_PRIVATE_ERROR" not in rendered
    assert "unsafe_allow_html=True" not in rendered
