import asyncio
import json
from unittest.mock import AsyncMock

import pytest
import storage
from validator import validate


@pytest.mark.parametrize("status,inserted", [("INSERT 0 1", True), ("INSERT 0 0", False)])
def test_insert_telemetry(db, raw, status, inserted):
    pool, conn = db
    conn.execute.return_value = status
    reading = validate(raw).reading
    assert asyncio.run(storage.insert_telemetry(pool, reading)) is inserted
    args = conn.execute.call_args.args
    assert args[1:7] == (
        reading.timestamp,
        reading.device_id,
        reading.country,
        reading.city,
        reading.device_type,
        reading.unit_id,
    )
    assert json.loads(args[7]) == reading.metrics
    assert args[8] == reading.scenario


@pytest.mark.parametrize("row,expected", [(None, False), ({"exists": 1}, True)])
def test_recent_alert(db, row, expected):
    pool, conn = db
    conn.fetchrow.return_value = row
    assert (
        asyncio.run(storage.get_recent_alert(pool, "IN_BLR_CHIL_01", "ambient_temp_c", 300))
        is expected
    )
    assert conn.fetchrow.call_args.args[1:] == ("IN_BLR_CHIL_01", "ambient_temp_c", "300")


def test_disconnected_devices(db):
    pool, conn = db
    conn.fetch.return_value = [{"device_id": "IN_BLR_CHIL_01"}]
    assert asyncio.run(storage.mark_devices_disconnected(pool, 30)) == ["IN_BLR_CHIL_01"]
    assert conn.fetch.call_args.args[1:] == ("30",)


def test_create_pool_requires_password(monkeypatch):
    monkeypatch.setattr(storage, "POSTGRES_PASSWORD", None)

    with pytest.raises(RuntimeError, match="POSTGRES_PASSWORD"):
        asyncio.run(storage.create_pool())


def test_create_pool_uses_configured_credentials(monkeypatch, db):
    pool, _ = db

    monkeypatch.setattr(storage, "POSTGRES_HOST", "timescaledb")
    monkeypatch.setattr(storage, "POSTGRES_PORT", 5432)
    monkeypatch.setattr(storage, "POSTGRES_DB", "telemetry")
    monkeypatch.setattr(storage, "POSTGRES_USER", "pipeline_consumer")
    monkeypatch.setattr(storage, "POSTGRES_PASSWORD", "test-password")

    mock_create_pool = AsyncMock(return_value=pool)
    monkeypatch.setattr(storage.asyncpg, "create_pool", mock_create_pool)

    result = asyncio.run(storage.create_pool())

    assert result is pool

    mock_create_pool.assert_awaited_once_with(
        host="timescaledb",
        port=5432,
        database="telemetry",
        user="pipeline_consumer",
        password="test-password",
        min_size=2,
        max_size=10,
    )


@pytest.mark.parametrize(
    "row,expected",
    [
        ({"fresh": True}, True),
        ({"fresh": False}, False),
        (None, False),
    ],
)
def test_update_last_seen(db, timestamp, row, expected):
    pool, conn = db
    conn.fetchrow.return_value = row

    result = asyncio.run(storage.update_last_seen(pool, "IN_BLR_CHIL_01", "CHIL", timestamp))

    assert result is expected
    assert conn.fetchrow.call_args.args[1:] == (
        "IN_BLR_CHIL_01",
        "CHIL",
        timestamp,
        storage.DISCONNECTION_THRESHOLD_S,
    )


@pytest.mark.parametrize("status", ["healthy", "unhealthy"])
def test_update_device_health(db, status):
    pool, conn = db

    asyncio.run(storage.update_device_health(pool, "IN_BLR_CHIL_01", status))

    conn.execute.assert_awaited_once()

    assert conn.execute.call_args.args[1:] == (
        "IN_BLR_CHIL_01",
        status,
        storage.DISCONNECTION_THRESHOLD_S,
    )


def test_invalid_health_status(db):
    pool, conn = db

    with pytest.raises(ValueError, match="Invalid device health"):
        asyncio.run(storage.update_device_health(pool, "IN_BLR_CHIL_01", "disconnected"))

    conn.execute.assert_not_awaited()
