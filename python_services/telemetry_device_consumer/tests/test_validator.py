import json

import pytest
from validator import validate


def test_valid_reading(raw, timestamp):
    result = validate(raw)
    assert result.is_valid and result.failure is None
    r = result.reading
    assert (r.country, r.city, r.device_type, r.unit_id) == ("IN", "BLR", "CHIL", "01")
    assert r.timestamp == timestamp
    assert r.metrics["coolant_pressure_psi"] == 120
    assert not result.warnings and not result.suspect_zeros


@pytest.mark.parametrize("raw", [b"{", b"\xff", b"[]", b"{}"])
def test_invalid_encoding_or_schema(raw):
    result = validate(raw)
    assert not result.is_valid
    assert result.failure.raw_payload == raw.decode(errors="replace")


@pytest.mark.parametrize(
    "changes",
    [
        {"device_id": "invalid"},
        {"device_id": "IN_BLR_UNKNOWN_01"},
        {"metrics": {}},
        {"metrics": {"unknown": 1}},
        {"metrics": {"ambient_temp_c": "invalid"}},
        {"timestamp": "invalid"},
    ],
)
def test_invalid_payload(payload, changes):
    result = validate(json.dumps(payload | changes).encode())
    assert not result.is_valid and result.failure.error_reason


def test_partial_metrics_and_zero(payload):
    payload["metrics"] = {"ambient_temp_c": 0, "unknown": 1}
    result = validate(json.dumps(payload).encode())
    assert result.is_valid
    assert result.suspect_zeros == ["ambient_temp_c"]
    assert any("Missing" in w for w in result.warnings)
    assert any("Unexpected" in w for w in result.warnings)
