import asyncio
import json
from unittest.mock import AsyncMock, Mock, call

import producer as p
import pytest


@pytest.fixture
def connected():
    producer = p.TelemetryProducer()
    producer._producer = Mock(send_and_wait=AsyncMock(), stop=AsyncMock())
    return producer


def test_start_and_stop(monkeypatch):
    client = Mock(start=AsyncMock(), stop=AsyncMock())
    factory = Mock(return_value=client)
    monkeypatch.setattr(p, "AIOKafkaProducer", factory)
    producer = p.TelemetryProducer()

    async def lifecycle():
        await producer.start()
        await producer.stop()

    asyncio.run(lifecycle())
    client.start.assert_awaited_once()
    client.stop.assert_awaited_once()
    kwargs = factory.call_args.kwargs
    assert kwargs["bootstrap_servers"] == p.REDPANDA_BROKERS
    assert kwargs["acks"] == "all"
    assert json.loads(kwargs["value_serializer"]({"x": 1})) == {"x": 1}
    assert kwargs["key_serializer"]("device") == b"device"
    assert kwargs["key_serializer"](None) is None


def test_stop_before_start():
    asyncio.run(p.TelemetryProducer().stop())


@pytest.mark.parametrize("kind", ["CHIL", "PUMO", "failures"])
def test_topic_routing(connected, kind):
    asyncio.run(connected.send("device", kind, {"x": 1}))
    connected._producer.send_and_wait.assert_awaited_once_with(
        p.TOPICS[kind], key="device", value={"x": 1}
    )


def test_unknown_topic(connected):
    asyncio.run(connected.send("device", "unknown", {}))
    connected._producer.send_and_wait.assert_not_awaited()


def test_publish_failure(connected):
    send = connected._producer.send_and_wait
    send.side_effect = [RuntimeError("broker error"), None]
    asyncio.run(connected.send("device", "CHIL", {"x": 1}))
    assert send.await_args_list == [
        call(p.TOPICS["CHIL"], key="device", value={"x": 1}),
        call(
            p.TOPICS["failures"],
            key="device",
            value={"raw": {"x": 1}, "reason": "broker error", "source": "simulator"},
        ),
    ]
