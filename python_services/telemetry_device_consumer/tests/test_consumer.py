import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import consumer
import pytest


@pytest.fixture
def service(monkeypatch, db):
    pool, _ = db
    instance = consumer.TelemetryConsumer(pool)
    instance._consumer = AsyncMock()
    for name in (
        "insert_failure",
        "insert_telemetry",
        "update_last_seen",
        "handle_anomalies",
        "resolve_alert",
    ):
        monkeypatch.setattr(consumer, name, AsyncMock())
    consumer.insert_telemetry.return_value = True
    consumer.update_last_seen.return_value = True
    return instance


def test_invalid_message(service):
    asyncio.run(service._process(SimpleNamespace(value=b"{")))
    consumer.insert_failure.assert_awaited_once()
    consumer.insert_telemetry.assert_not_awaited()
    service._consumer.commit.assert_awaited_once()


@pytest.mark.parametrize("inserted", [True, False])
def test_valid_or_duplicate(service, raw, inserted):
    consumer.insert_telemetry.return_value = inserted
    service.analyser.analyse = Mock(return_value=[])
    asyncio.run(service._process(SimpleNamespace(value=raw)))
    consumer.update_last_seen.assert_awaited_once()
    assert service.analyser.analyse.call_count == int(inserted)
    service._consumer.commit.assert_awaited_once()


def test_write_failure_does_not_commit(service, raw):
    consumer.insert_telemetry.side_effect = RuntimeError("database unavailable")
    asyncio.run(service._process(SimpleNamespace(value=raw)))
    service._consumer.commit.assert_not_awaited()
    consumer.update_last_seen.assert_not_awaited()


def test_anomaly_is_handled_before_commit(service, payload):
    import json

    payload["metrics"]["coolant_pressure_psi"] = 200

    async def handle(**kwargs):
        service._consumer.commit.assert_not_awaited()
        assert kwargs["anomalies"][0].severity == "CRITICAL"

    consumer.handle_anomalies.side_effect = handle
    asyncio.run(service._process(SimpleNamespace(value=json.dumps(payload).encode())))
    consumer.handle_anomalies.assert_awaited_once()
    service._consumer.commit.assert_awaited_once()


def test_resolution_after_three_clean_readings(service, raw, db):
    _, conn = db
    conn.fetch.return_value = [{"metric": "ambient_temp_c"}, {"metric": "unknown"}]

    async def process():
        for _ in range(2):
            await service._process(SimpleNamespace(value=raw))
        consumer.resolve_alert.assert_not_awaited()
        await service._process(SimpleNamespace(value=raw))

    asyncio.run(process())
    consumer.resolve_alert.assert_awaited_once_with(
        pool=service.pool, device_id="IN_BLR_CHIL_01", metric="ambient_temp_c"
    )


def test_anomaly_resets_clean_streak(service, raw, db):
    _, conn = db
    conn.fetch.return_value = [{"metric": "ambient_temp_c"}]

    anomaly = SimpleNamespace(metric="ambient_temp_c")

    service.analyser.analyse = Mock(side_effect=[[], [], [anomaly], [], [], []])

    async def process():
        for _ in range(5):
            await service._process(SimpleNamespace(value=raw))

        consumer.resolve_alert.assert_not_awaited()

        await service._process(SimpleNamespace(value=raw))

    asyncio.run(process())

    consumer.handle_anomalies.assert_awaited_once()

    consumer.resolve_alert.assert_awaited_once_with(
        pool=service.pool,
        device_id="IN_BLR_CHIL_01",
        metric="ambient_temp_c",
    )


def test_stale_reading_is_stored_but_not_analysed(service, raw):
    consumer.update_last_seen.return_value = False
    service.analyser.analyse = Mock()

    asyncio.run(service._process(SimpleNamespace(value=raw)))

    consumer.insert_telemetry.assert_awaited_once()
    consumer.update_last_seen.assert_awaited_once()
    service.analyser.analyse.assert_not_called()
    consumer.handle_anomalies.assert_not_awaited()
    consumer.resolve_alert.assert_not_awaited()
    service._consumer.commit.assert_awaited_once()
