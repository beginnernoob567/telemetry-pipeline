
import runpy
from pathlib import Path

import pytest

CONFIG_PATH = Path(__file__).resolve().parents[1] / "src" / "config.py"


def test_timing_defaults(monkeypatch):
    monkeypatch.delenv("BASE_TICK_MS", raising=False)
    monkeypatch.delenv("JITTER_MS", raising=False)

    config = runpy.run_path(str(CONFIG_PATH))

    assert config["BASE_TICK_MS"] == 200
    assert config["JITTER_MS"] == 30


@pytest.mark.parametrize(
    ("base", "jitter"),
    [
        (500, 30),
        (1000, 50),
        (500, 0),
        (500, 499),
    ],
)
def test_timing_environment_overrides(monkeypatch, base, jitter):
    monkeypatch.setenv("BASE_TICK_MS", str(base))
    monkeypatch.setenv("JITTER_MS", str(jitter))

    config = runpy.run_path(str(CONFIG_PATH))

    assert config["BASE_TICK_MS"] == base
    assert config["JITTER_MS"] == jitter


@pytest.mark.parametrize(
    ("base", "jitter", "error"),
    [
        ("0", "0", "BASE_TICK_MS must be positive"),
        ("-200", "30", "BASE_TICK_MS must be positive"),
        ("500", "-1", "JITTER_MS must be non-negative"),
        ("500", "500", "JITTER_MS must be smaller"),
        ("500", "501", "JITTER_MS must be smaller"),
        ("abc", "30", "invalid literal"),
        ("500", "abc", "invalid literal"),
        ("", "30", "invalid literal"),
        ("500", "", "invalid literal"),
    ],
)
def test_invalid_timing_configuration(monkeypatch, base, jitter, error):
    monkeypatch.setenv("BASE_TICK_MS", base)
    monkeypatch.setenv("JITTER_MS", jitter)

    with pytest.raises(ValueError, match=error):
        runpy.run_path(str(CONFIG_PATH))
