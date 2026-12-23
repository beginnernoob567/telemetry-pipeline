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
        "upsert_device_status",
    ):
        monkeypatch.setattr(alerting, name, AsyncMock())
    alerting.get_recent_alert.return_value = cooldown
    anomaly = AnomalyResult(
        "IN_BLR_CHIL_01", "ambient_temp_c", 30, "CRITICAL", "threshold", "high", timestamp
    )
    count = asyncio.run(alerting.handle_anomalies(pool, anomaly.device_id, "CHIL", [anomaly]))
    assert count == int(not cooldown)
    alerting.get_recent_alert.assert_awaited_once_with(
        pool=pool,
        device_id=anomaly.device_id,
        metric=anomaly.metric,
        within_s=alerting.ALERT_COOLDOWN_S,
    )
    if cooldown:
        alerting.upsert_current_alert.assert_not_awaited()
        alerting.insert_alert_history.assert_not_awaited()
        alerting.upsert_device_status.assert_not_awaited()
    else:
        alerting.upsert_current_alert.assert_awaited_once()
        record = alerting.upsert_current_alert.call_args.args[1]
        assert record.model_dump() == dict(vars(anomaly), device_type="CHIL")
        alerting.insert_alert_history.assert_awaited_once_with(pool, record)
        alerting.upsert_device_status.assert_awaited_once_with(
            pool=pool,
            device_id=anomaly.device_id,
            device_type="CHIL",
            status="unhealthy",
            now=timestamp,
        )


@pytest.mark.parametrize("remaining", [0, 1])
def test_resolve_alert(monkeypatch, db, remaining):
    pool, conn = db
    conn.fetchval.return_value = remaining
    status = AsyncMock()
    monkeypatch.setattr(alerting, "upsert_device_status", status)
    asyncio.run(alerting.resolve_alert(pool, "IN_BLR_CHIL_01", "ambient_temp_c"))
    conn.execute.assert_awaited_once()
    assert conn.execute.call_args.args[1:] == ("IN_BLR_CHIL_01", "ambient_temp_c")
    if remaining:
        status.assert_not_awaited()
    else:
        status.assert_awaited_once_with(
            pool=pool, device_id="IN_BLR_CHIL_01", device_type="CHIL", status="healthy"
        )
