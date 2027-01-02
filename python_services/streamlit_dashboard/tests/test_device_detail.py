from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import device_detail
import pytest


@pytest.fixture
def page(monkeypatch):
    st = MagicMock()
    st.button.return_value = False
    st.select_slider.return_value = 15
    monkeypatch.setattr(device_detail, "st", st)
    for name in ("get_device_status", "get_device_telemetry", "get_device_alert_history"):
        monkeypatch.setattr(device_detail, name, MagicMock(return_value=[]))
    return st


def test_back_navigation(page):
    page.button.return_value = True
    back = MagicMock()
    device_detail.render("device-1", back)
    back.assert_called_once_with()
    device_detail.get_device_status.assert_not_called()


def test_empty_device(page):
    device_detail.render("missing", MagicMock())
    page.warning.assert_called_once()
    page.info.assert_called_once()
    page.success.assert_called_once()
    page.plotly_chart.assert_not_called()
    device_detail.get_device_telemetry.assert_called_once_with("missing", minutes=15)


def test_chart_filters_alerts_by_metric_and_start_time(page):
    start = datetime(2026, 12, 24, tzinfo=UTC)
    end = start + timedelta(minutes=1)
    device_detail.get_device_telemetry.return_value = [
        {"timestamp": start, "temperature": 20},
        {"timestamp": end, "temperature": 30},
    ]

    def alert(metric, timestamp, value):
        return dict(
            metric=metric,
            timestamp=timestamp,
            value=value,
            severity="WARNING",
            message="alert",
            detection_layer="threshold",
        )

    device_detail.get_device_alert_history.return_value = [
        alert("temperature", end, 30),
        alert("temperature", start - timedelta(minutes=1), 99),
        alert("pressure", end, 88),
    ]
    page.columns.return_value = [MagicMock(), MagicMock()]
    device_detail.render("device-1", MagicMock())
    page.plotly_chart.assert_called_once()
    figure = page.plotly_chart.call_args.args[0]
    assert len(figure.data) == 2
    assert list(figure.data[0].y) == [20, 30]
    assert list(figure.data[1].y) == [30]


def test_alert_history_is_fetched_once(page):
    timestamp = datetime(2026, 12, 24, tzinfo=UTC)

    device_detail.get_device_telemetry.return_value = [
        {
            "timestamp": timestamp,
            "temperature": 25,
            "pressure": 40,
        }
    ]

    device_detail.render("device-1", MagicMock())

    device_detail.get_device_alert_history.assert_called_once_with("device-1", limit=200)
    assert page.plotly_chart.call_count == 2


def test_private_alert_message_is_not_rendered(page):
    secret = "SYNTHETIC_PRIVATE_DIAGNOSTIC"

    device_detail.get_device_alert_history.return_value = [
        {
            "metric": "temperature",
            "value": 80,
            "severity": "CRITICAL",
            "message": secret,
            "detection_layer": "threshold",
            "timestamp": datetime(2026, 12, 24, tzinfo=UTC),
        }
    ]

    page.columns.return_value = [MagicMock(), MagicMock()]

    device_detail.render("device-1", MagicMock())

    assert secret not in str(page.mock_calls)
    assert "unsafe_allow_html=True" not in str(page.mock_calls)
