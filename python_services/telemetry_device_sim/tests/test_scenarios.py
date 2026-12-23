import pytest
import scenarios as s


@pytest.fixture(autouse=True)
def deterministic_random(monkeypatch):
    monkeypatch.setattr(s.random, "gauss", lambda mid, sigma: mid)
    monkeypatch.setattr(s.random, "randint", lambda low, high: low)


@pytest.mark.parametrize("kind", ["CHIL", "PUMO"])
def test_healthy(kind):
    state = s.ScenarioState(f"IN_BLR_{kind}_01", "healthy")
    assert state.next() == {k: (lo + hi) / 2 for k, (lo, hi) in s.METRIC_RANGES[kind].items()}
    assert state.tick == 1


@pytest.mark.parametrize("kind", ["CHIL", "PUMO"])
def test_baseline_clamps_noise(kind, monkeypatch):
    for sign in [-1, 1]:
        monkeypatch.setattr(s.random, "gauss", lambda *args, sign=sign: sign * 1e6)
        assert s._baseline(kind) == {
            k: round(lo * 0.95 if sign < 0 else hi * 1.05, 2)
            for k, (lo, hi) in s.METRIC_RANGES[kind].items()
        }


@pytest.mark.parametrize(
    "kind,metric,target", [("CHIL", "coolant_pressure_psi", 50), ("PUMO", "temperature_c", 82.5)]
)
def test_degradation(kind, metric, target):
    state = s.ScenarioState(f"IN_BLR_{kind}_02", "gradual_degradation")
    lo, hi = s.METRIC_RANGES[kind][metric]
    over = state.deg_cfg["over_ticks"]
    state.tick = over // 2 - 1
    assert state.next()[metric] == round(((lo + hi) / 2 + target) / 2, 2)
    state.tick = over - 1
    assert state.next()[metric] == target
    assert state.next()[metric] == target


@pytest.mark.parametrize("kind", ["CHIL", "PUMO"])
def test_spike_window(kind):
    state = s.ScenarioState(f"IN_BLR_{kind}_03", "sudden_spike")
    cfg = state.spk_cfg
    metric = cfg["metric"]
    state.tick = cfg["every_ticks"] - 2
    assert state.next()[metric] != cfg["spike_value"]
    for _ in range(cfg["duration_ticks"]):
        assert state.next()[metric] == cfg["spike_value"]
    assert state.next()[metric] != cfg["spike_value"]


def test_dropout_and_recovery():
    state = s.ScenarioState("IN_BLR_CHIL_05", "sensor_dropout")
    state.tick = state.next_dropout_at - 2
    assert state.next() is not None
    assert state.next() is None
    while state.dropout_remaining:
        assert state.next() is None
    assert state.next() is not None


def test_out_of_order():
    assert s.ScenarioState("IN_BLR_CHIL_06", "out_of_order").next()["_timestamp_offset_s"] == -2


def test_duplicate():
    assert s.ScenarioState("IN_BLR_PUMO_04", "duplicate").next()["_duplicate"] is True


@pytest.mark.parametrize("kind", [0, 1, 2])
def test_malformed(kind, monkeypatch):
    state = s.ScenarioState("IN_BLR_CHIL_07", "malformed")
    monkeypatch.setattr(s.random, "randint", lambda *args: kind)
    raw = state.next()["_malformed"]
    if kind == 0:
        assert "metrics" not in raw
    elif kind == 1:
        assert raw["device_id"] == "BADFORMAT"
    else:
        assert raw == "__NOTJSON__"


def test_state_is_independent():
    a = s.ScenarioState("IN_BLR_CHIL_01", "healthy")
    b = s.ScenarioState("IN_BLR_CHIL_04", "healthy")
    a.next()
    assert b.tick == 0
