import runpy
from pathlib import Path
from unittest.mock import MagicMock

import dashboard
import device_detail
import pytest
import queries
import streamlit
import streamlit_autorefresh

MAIN = Path(__file__).resolve().parents[1] / "src" / "main.py"


@pytest.mark.parametrize("page", ["fleet", "device"])
def test_database_error_is_not_exposed(monkeypatch, page):
    secret = "SYNTHETIC_PRIVATE_DATABASE_ERROR"

    session = MagicMock()
    session.__contains__.return_value = True
    session.page = page
    session.device_id = "device-1"

    error = MagicMock()
    stop = MagicMock()

    monkeypatch.setattr(streamlit, "session_state", session)
    monkeypatch.setattr(streamlit, "set_page_config", MagicMock())
    monkeypatch.setattr(streamlit, "error", error)
    monkeypatch.setattr(streamlit, "stop", stop)
    monkeypatch.setattr(streamlit_autorefresh, "st_autorefresh", MagicMock())

    render = MagicMock(side_effect=queries.DashboardDataError(secret))

    monkeypatch.setattr(dashboard, "render", render)
    monkeypatch.setattr(device_detail, "render", render)

    runpy.run_path(str(MAIN), run_name="__main__")

    render.assert_called_once()
    error.assert_called_once_with(
        "Telemetry data is temporarily unavailable. Please try again shortly."
    )
    stop.assert_called_once()

    assert secret not in str(error.mock_calls)
