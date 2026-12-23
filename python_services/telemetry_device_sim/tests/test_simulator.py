import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, Mock

import pytest
import simulator as s


@pytest.mark.parametrize(
    "device,expected", [("IN_BLR_CHIL_01", "CHIL"), ("IN_BLR_PUMO_01", "PUMO")]
)
def test_device_type(device, expected):
    assert s._device_type(device) == expected


def test_invalid_device_type():
    with pytest.raises(ValueError):
        s._device_type("invalid")


@pytest.mark.parametrize("offset,duplicate", [(0, False), (-8, True)])
def test_payload(monkeypatch, offset, duplicate):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    clock = Mock()
    clock.now.return_value = now
    monkeypatch.setattr(s, "datetime", clock)
    payload = s._build_payload(
        "IN_BLR_CHIL_01",
        {"pressure": 120, "_timestamp_offset_s": offset, "_duplicate": duplicate},
        "healthy",
    )
    assert payload == {
        "device_id": "IN_BLR_CHIL_01",
        "timestamp": (now + timedelta(seconds=offset)).isoformat(),
        "metrics": {"pressure": 120},
        "scenario": "healthy",
        "_duplicate": duplicate,
    }


@pytest.mark.parametrize(
    "metrics,count,topic",
    [
        ({"pressure": 120}, 1, "CHIL"),
        ({"pressure": 120, "_duplicate": True}, 2, "CHIL"),
        (None, 0, None),
        ({"_malformed": "__NOTJSON__"}, 1, "failures"),
    ],
)
def test_single_tick(monkeypatch, metrics, count, topic):
    state = Mock(tick=1)
    state.next.return_value = metrics
    monkeypatch.setattr(s, "ScenarioState", Mock(return_value=state))
    monkeypatch.setattr(s.random, "randint", lambda *args: 0)
    sleep = AsyncMock(
        side_effect=[None, asyncio.CancelledError()]
        if topic == "failures"
        else asyncio.CancelledError()
    )
    monkeypatch.setattr(s.asyncio, "sleep", sleep)
    producer = Mock(send=AsyncMock())
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(s.simulate_device("IN_BLR_CHIL_01", "healthy", producer))
    assert producer.send.await_count == count
    for call in producer.send.await_args_list:
        assert call.args[:2] == ("IN_BLR_CHIL_01", topic)
        if topic == "CHIL":
            assert call.args[2]["metrics"] == {"pressure": 120}
            assert "_duplicate" not in call.args[2]
        else:
            assert call.args[2] == "__NOTJSON__"
    if count == 2:
        assert producer.send.await_args_list[0] == producer.send.await_args_list[1]


def test_loop_error_routes_to_failures(monkeypatch):
    state = Mock()
    state.next.side_effect = RuntimeError("broken scenario")
    monkeypatch.setattr(s, "ScenarioState", Mock(return_value=state))
    monkeypatch.setattr(s.asyncio, "sleep", AsyncMock(side_effect=asyncio.CancelledError()))
    producer = Mock(send=AsyncMock())
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(s.simulate_device("IN_BLR_CHIL_01", "healthy", producer))
    producer.send.assert_awaited_once_with(
        "IN_BLR_CHIL_01",
        "failures",
        {"device_id": "IN_BLR_CHIL_01", "error": "broken scenario", "scenario": "healthy"},
    )
