from unittest.mock import Mock

import analyser
import numpy as np
import pytest
from analyser import Analyser, DeviceState

DEVICE = "IN_BLR_CHIL_01"
METRIC = "coolant_pressure_psi"


@pytest.fixture
def engine(monkeypatch):
    monkeypatch.setattr(analyser, "IF_MIN_READINGS", 1000)
    return Analyser()


@pytest.mark.parametrize(
    "value,severity",
    [
        (90, None),
        (150, None),
        (120, None),
        (80, "WARNING"),
        (72, "WARNING"),
        (70, "CRITICAL"),
        (180, "WARNING"),
        (181, "CRITICAL"),
        (0, "INFO"),
    ],
)
def test_threshold(engine, timestamp, value, severity):
    results = engine.analyse(DEVICE, "CHIL", timestamp, {METRIC: value})
    if severity is None:
        assert results == []
    else:
        assert len(results) == 1
        r = results[0]
        assert (r.metric, r.value, r.severity, r.detection_layer) == (
            METRIC,
            value,
            severity,
            "threshold",
        )
        assert r.timestamp == timestamp


def test_rolling_window():
    state = DeviceState(DEVICE, "CHIL")
    for value in range(40):
        state.add_reading({METRIC: value})
    assert state.history[METRIC] == list(range(10, 40))
    assert state.if_total_readings == 40


def test_zscore_requires_consecutive_spikes(engine, timestamp):
    def feed(value, device=DEVICE):
        return engine.analyse(device, "CHIL", timestamp, {METRIC: value})

    for value in [119, 121] * 10:
        assert not feed(value)
    assert not feed(140)
    assert not feed(120)  # resets the spike streak
    assert not feed(140)
    assert not feed(140, "IN_BLR_CHIL_02")
    results = feed(149)
    assert len(results) == 1
    assert results[0].detection_layer == "rolling_zscore"


@pytest.mark.parametrize("prediction", [1, -1])
def test_isolation_forest_prediction(timestamp, prediction):
    state = DeviceState(DEVICE, "CHIL")
    state.add_reading({METRIC: 120})
    state.if_model = Mock()
    state.if_model.predict.return_value = np.array([prediction])
    state.if_model.score_samples.return_value = np.array([-0.6])
    result = Analyser()._check_isolation_forest(state, DEVICE, timestamp, {METRIC: 125})
    np.testing.assert_array_equal(state.if_model.predict.call_args.args[0], [[125]])
    if prediction == 1:
        assert result is None
    else:
        assert result.detection_layer == "isolation_forest"
        assert result.severity == "WARNING"
        assert result.value == -0.6


def test_isolation_forest_training(monkeypatch):
    monkeypatch.setattr(analyser, "IF_MIN_READINGS", 10)
    monkeypatch.setattr(analyser, "IF_RETRAIN_EVERY", 10)
    state = DeviceState(DEVICE, "CHIL")
    for value in range(10):
        state.add_reading({METRIC: 110 + value})
    assert state.should_retrain_if()
    Analyser()._train_isolation_forest(state)
    assert state.if_model is not None
    assert state.if_model.n_features_in_ == 1
    assert not state.should_retrain_if()
