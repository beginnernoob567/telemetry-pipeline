# telemetry_device_consumer/storage.py
import logging
from datetime import datetime

import asyncpg
from config import (
    DISCONNECTION_THRESHOLD_S,
    POSTGRES_DB,
    POSTGRES_HOST,
    POSTGRES_PASSWORD,
    POSTGRES_PORT,
    POSTGRES_USER,
)
from models import AlertRecord, EnrichedReading, FailureRecord

logger = logging.getLogger(__name__)


async def create_pool() -> asyncpg.Pool:
    """Create and return an asyncpg connection pool."""
    if not POSTGRES_PASSWORD:
        raise RuntimeError("POSTGRES_PASSWORD must be configured")

    pool = await asyncpg.create_pool(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        database=POSTGRES_DB,
        user=POSTGRES_USER,
        password=POSTGRES_PASSWORD,
        min_size=2,
        max_size=10,
    )
    logger.info(
        "Connected to TimescaleDB at %s:%s/%s",
        POSTGRES_HOST,
        POSTGRES_PORT,
        POSTGRES_DB,
    )
    return pool


# ── Telemetry ─────────────────────────────────────────────────────────────────


async def insert_telemetry(
    pool: asyncpg.Pool,
    reading: EnrichedReading,
) -> bool:
    """Insert a single enriched reading into the telemetry hypertable."""
    import json

    result = None
    async with pool.acquire() as conn:
        result = await conn.execute(
            """
            INSERT INTO telemetry
                (timestamp, device_id, country, city,
                 device_type, unit_id, metrics, scenario)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            ON CONFLICT (device_id, timestamp, metrics) DO NOTHING
            """,
            reading.timestamp,
            reading.device_id,
            reading.country,
            reading.city,
            reading.device_type,
            reading.unit_id,
            json.dumps(reading.metrics),
            reading.scenario,
        )
    return result == "INSERT 0 1"


# ── Device status ─────────────────────────────────────────────────────────────


async def update_last_seen(
    pool: asyncpg.Pool,
    device_id: str,
    device_type: str,
    now: datetime,
) -> bool:
    """Record telemetry and recover connectivity from fresh readings.

    Returns True when the reading advances the device's live state.
    Older readings must not overwrite newer operational state.
    """
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO device_status
                (device_id, device_type, status, since, last_seen)
            VALUES (
                $1::varchar, $2::varchar,
                CASE
                    WHEN $3::timestamptz < NOW() - ($4::integer * INTERVAL '1 second')
                        THEN 'disconnected'
                    WHEN EXISTS (
                        SELECT 1 FROM current_alerts
                        WHERE device_id = $1::varchar
                    ) THEN 'unhealthy'
                    ELSE 'healthy'
                END,
                NOW(), $3::timestamptz
            )
            ON CONFLICT (device_id) DO UPDATE SET
                last_seen = EXCLUDED.last_seen,
                device_type = EXCLUDED.device_type,
                status = CASE
                    WHEN device_status.status = 'disconnected'
                        THEN EXCLUDED.status
                    ELSE device_status.status
                END,
                since = CASE
                    WHEN device_status.status = 'disconnected'
                         AND EXCLUDED.status != 'disconnected'
                        THEN NOW()
                    ELSE device_status.since
                END
            WHERE EXCLUDED.last_seen > device_status.last_seen
            RETURNING
                last_seen >= NOW() - ($4::integer * INTERVAL '1 second')
                AS fresh
            """,
            device_id,
            device_type,
            now,
            DISCONNECTION_THRESHOLD_S,
        )
    return row is not None and row["fresh"]


async def update_device_health(
    pool: asyncpg.Pool,
    device_id: str,
    status: str,
) -> None:
    """Update health without modifying connectivity timestamps."""
    if status not in {"healthy", "unhealthy"}:
        raise ValueError("Invalid device health status")

    async with pool.acquire() as conn:
        await conn.execute(
            """
            UPDATE device_status
            SET status = $2,
                since = NOW()
            WHERE device_id = $1
              AND status != 'disconnected'
              AND status != $2
              AND last_seen >= NOW() - ($3::integer * INTERVAL '1 second')
            """,
            device_id,
            status,
            DISCONNECTION_THRESHOLD_S,
        )


async def mark_devices_disconnected(
    pool: asyncpg.Pool,
    disconnection_threshold_s: int,
) -> list[str]:
    """
    Mark any device whose last_seen is older than the threshold
    as disconnected. Returns list of newly disconnected device_ids.
    """
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            UPDATE device_status
            SET
                status = 'disconnected',
                since  = NOW()
            WHERE
                last_seen < NOW() - ($1 || ' seconds')::INTERVAL
                AND status != 'disconnected'
            RETURNING device_id
            """,
            str(disconnection_threshold_s),
        )
    disconnected = [r["device_id"] for r in rows]
    if disconnected:
        logger.warning("Devices marked disconnected: %s", disconnected)
    return disconnected


# ── Alerts ────────────────────────────────────────────────────────────────────


async def upsert_current_alert(
    pool: asyncpg.Pool,
    alert: AlertRecord,
) -> None:
    """
    Upsert into current_alerts — one row per (device_id, metric) pair.
    Updates last_updated on conflict, preserves first_seen.
    """
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO current_alerts
                (device_id, metric, value, severity,
                 detection_layer, message, first_seen, last_updated)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $7)
            ON CONFLICT (device_id, metric) DO UPDATE SET
                value           = EXCLUDED.value,
                severity        = EXCLUDED.severity,
                detection_layer = EXCLUDED.detection_layer,
                message         = EXCLUDED.message,
                last_updated    = EXCLUDED.last_updated
            """,
            alert.device_id,
            alert.metric,
            alert.value,
            alert.severity,
            alert.detection_layer,
            alert.message,
            alert.timestamp,
        )


async def insert_alert_history(
    pool: asyncpg.Pool,
    alert: AlertRecord,
) -> None:
    """Append to the alert_history audit log — never updated."""
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO alert_history
                (device_id, device_type, metric, value, timestamp,
                 severity, detection_layer, message)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            """,
            alert.device_id,
            alert.device_type,
            alert.metric,
            alert.value,
            alert.timestamp,
            alert.severity,
            alert.detection_layer,
            alert.message,
        )


async def get_recent_alert(
    pool: asyncpg.Pool,
    device_id: str,
    metric: str,
    within_s: int,
) -> bool:
    """
    Returns True if an alert for this device+metric pair
    was inserted within the last `within_s` seconds.
    Used for cooldown enforcement.
    """
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT 1 FROM alert_history
            WHERE
                device_id = $1
                AND metric = $2
                AND timestamp > NOW() - ($3 || ' seconds')::INTERVAL
            LIMIT 1
            """,
            device_id,
            metric,
            str(within_s),
        )
    return row is not None


# ── Failures ──────────────────────────────────────────────────────────────────


async def insert_failure(
    pool: asyncpg.Pool,
    failure: FailureRecord,
) -> None:
    """Write an unprocessable message to the failures table."""
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO failures (raw_payload, error_reason)
            VALUES ($1, $2)
            """,
            failure.raw_payload,
            failure.error_reason,
        )


# ── Dashboard queries ─────────────────────────────────────────────────────────


async def get_fleet_status(pool: asyncpg.Pool) -> list[dict]:
    """All devices and their current status — for fleet overview panel."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT
                device_id, device_type, status,
                since, last_seen
            FROM device_status
            ORDER BY status DESC, device_id
            """
        )
    return [dict(r) for r in rows]


async def get_current_alerts(pool: asyncpg.Pool) -> list[dict]:
    """All active alerts — for the alert panel."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT
                device_id, metric, value, severity,
                detection_layer, message,
                first_seen, last_updated
            FROM current_alerts
            ORDER BY
                CASE severity
                    WHEN 'CRITICAL' THEN 1
                    WHEN 'WARNING'  THEN 2
                    ELSE 3
                END,
                last_updated DESC
            """
        )
    return [dict(r) for r in rows]


async def get_device_history(
    pool: asyncpg.Pool,
    device_id: str,
    minutes: int = 30,
) -> list[dict]:
    """Recent telemetry for a single device — for per-device charts."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT timestamp, metrics
            FROM telemetry
            WHERE
                device_id = $1
                AND timestamp > NOW() - ($2 || ' minutes')::INTERVAL
            ORDER BY timestamp ASC
            """,
            device_id,
            str(minutes),
        )
    return [dict(r) for r in rows]


async def get_alert_history(
    pool: asyncpg.Pool,
    device_id: str | None = None,
    limit: int = 50,
) -> list[dict]:
    """Recent alert history, optionally filtered by device."""
    async with pool.acquire() as conn:
        if device_id:
            rows = await conn.fetch(
                """
                SELECT
                    device_id, metric, value, severity,
                    detection_layer, message, timestamp
                FROM alert_history
                WHERE device_id = $1
                ORDER BY timestamp DESC
                LIMIT $2
                """,
                device_id,
                limit,
            )
        else:
            rows = await conn.fetch(
                """
                SELECT
                    device_id, metric, value, severity,
                    detection_layer, message, timestamp
                FROM alert_history
                ORDER BY timestamp DESC
                LIMIT $1
                """,
                limit,
            )
    return [dict(r) for r in rows]
