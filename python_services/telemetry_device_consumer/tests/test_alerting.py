import asyncio
from unittest.mock import AsyncMock

import alerting
import pytest
from analyser import AnomalyResult


@pytest.mark.parametrize("cooldown", [True, False])
def test_alert_cooldown(monkeypatch, db, timestamp, cooldown):
    pool, _ = db

    for name in (
        "get_recent_alert",
        "upsert_current_alert",
        "insert_alert_history",
        "update_device_health",
    ):
        monkeypatch.setattr(alerting, name, AsyncMock())

    alerting.get_recent_alert.return_value = cooldown

    anomaly = AnomalyResult(
        "IN_BLR_CHIL_01",
        "ambient_temp_c",
        30,
        "CRITICAL",
        "threshold",
        "high",
        timestamp,
    )

    count = asyncio.run(alerting.handle_anomalies(pool, anomaly.device_id, "CHIL", [anomaly]))

    assert count == int(not cooldown)

    alerting.get_recent_alert.assert_awaited_once_with(
        pool=pool,
        device_id=anomaly.device_id,
        metric=anomaly.metric,
        within_s=alerting.ALERT_COOLDOWN_S,
    )

    alerting.upsert_current_alert.assert_awaited_once()

    record = alerting.upsert_current_alert.call_args.args[1]
    assert record.model_dump() == dict(vars(anomaly), device_type="CHIL")

    alerting.update_device_health.assert_awaited_once_with(
        pool=pool,
        device_id=anomaly.device_id,
        status="unhealthy",
    )

    if cooldown:
        alerting.insert_alert_history.assert_not_awaited()
    else:
        alerting.insert_alert_history.assert_awaited_once_with(pool, record)


@pytest.mark.parametrize("remaining", [0, 1])
def test_resolve_alert(monkeypatch, db, remaining):
    pool, conn = db
    conn.fetchval.return_value = remaining

    health = AsyncMock()
    monkeypatch.setattr(alerting, "update_device_health", health)

    asyncio.run(alerting.resolve_alert(pool, "IN_BLR_CHIL_01", "ambient_temp_c"))

    conn.execute.assert_awaited_once()
    assert conn.execute.call_args.args[1:] == ("IN_BLR_CHIL_01", "ambient_temp_c")

    if remaining:
        health.assert_not_awaited()
    else:
        health.assert_awaited_once_with(
            pool=pool,
            device_id="IN_BLR_CHIL_01",
            status="healthy",
        )


def test_empty_anomalies_do_not_change_health(monkeypatch, db):
    pool, _ = db

    health = AsyncMock()
    monkeypatch.setattr(alerting, "update_device_health", health)

    assert asyncio.run(alerting.handle_anomalies(pool, "IN_BLR_CHIL_01", "CHIL", [])) == 0

    health.assert_not_awaited()
