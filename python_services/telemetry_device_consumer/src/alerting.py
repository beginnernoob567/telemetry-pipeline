import logging

import asyncpg
from analyser import AnomalyResult
from config import ALERT_COOLDOWN_S
from models import AlertRecord
from storage import (
    get_recent_alert,
    insert_alert_history,
    update_device_health,
    upsert_current_alert,
)

logger = logging.getLogger(__name__)


async def handle_anomalies(
    pool: asyncpg.Pool,
    device_id: str,
    device_type: str,
    anomalies: list[AnomalyResult],
) -> int:
    """Maintain current alert state independently of history cooldown."""
    if not anomalies:
        return 0

    written = 0

    for anomaly in anomalies:
        already_alerted = await get_recent_alert(
            pool=pool,
            device_id=device_id,
            metric=anomaly.metric,
            within_s=ALERT_COOLDOWN_S,
        )

        alert = AlertRecord(
            device_id=device_id,
            device_type=device_type,
            metric=anomaly.metric,
            value=anomaly.value,
            timestamp=anomaly.timestamp,
            severity=anomaly.severity,
            detection_layer=anomaly.detection_layer,
            message=anomaly.message,
        )

        # Current operational state must remain accurate during cooldown.
        await upsert_current_alert(pool, alert)

        if already_alerted:
            logger.debug(
                "[%s] Cooldown active for metric=%s",
                device_id,
                anomaly.metric,
            )
            continue

        await insert_alert_history(pool, alert)

        logger.warning(
            "[%s] ALERT | severity=%s | layer=%s | metric=%s | %s",
            device_id,
            anomaly.severity,
            anomaly.detection_layer,
            anomaly.metric,
            anomaly.message,
        )

        written += 1

    await update_device_health(
        pool=pool,
        device_id=device_id,
        status="unhealthy",
    )

    return written


async def resolve_alert(
    pool: asyncpg.Pool,
    device_id: str,
    metric: str,
) -> None:
    """Resolve an alert without manufacturing a telemetry heartbeat."""
    async with pool.acquire() as conn:
        await conn.execute(
            """
            DELETE FROM current_alerts
            WHERE device_id = $1 AND metric = $2
            """,
            device_id,
            metric,
        )

        remaining = await conn.fetchval(
            """
            SELECT COUNT(*) FROM current_alerts
            WHERE device_id = $1
            """,
            device_id,
        )

    if remaining == 0:
        await update_device_health(
            pool=pool,
            device_id=device_id,
            status="healthy",
        )
        logger.info("[%s] All active alerts resolved", device_id)
