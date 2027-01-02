# telemetry_device_consumer/consumer.py
import asyncio
import logging
import os
import sys
from typing import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "common"))

import asyncpg
from aiokafka import AIOKafkaConsumer
from alerting import handle_anomalies, resolve_alert
from analyser import Analyser
from config import (
    CONSUMER_GROUP_ID,
    DISCONNECTION_THRESHOLD_S,
    REDPANDA_BROKERS,
    TOPICS,
    WATCHDOG_INTERVAL_S,
)
from storage import (
    insert_failure,
    insert_telemetry,
    mark_devices_disconnected,
    update_last_seen,
)
from validator import validate

logger = logging.getLogger(__name__)


class TelemetryConsumer:
    def __init__(self, pool: asyncpg.Pool):
        self.pool = pool
        self.analyser = Analyser()
        self._consumer: AIOKafkaConsumer | None = None
        self._clean_streak: dict[str, int] = defaultdict(int)

    async def start(self):
        self._consumer = AIOKafkaConsumer(
            *TOPICS,
            bootstrap_servers=REDPANDA_BROKERS,
            group_id=CONSUMER_GROUP_ID,
            enable_auto_commit=False,  # manual commit after write + analysis
            auto_offset_reset="earliest",
            value_deserializer=lambda v: v,  # raw bytes — we decode in validator
        )
        await self._consumer.start()
        logger.info(
            "Consumer started | brokers=%s | topics=%s",
            REDPANDA_BROKERS,
            TOPICS,
        )

    async def stop(self):
        if self._consumer:
            await self._consumer.stop()
            logger.info("Consumer stopped")

    async def run(self):
        """Main consume loop — runs indefinitely."""
        async for message in self._consumer:
            await self._process(message)

    async def _process(self, message):
        raw = message.value

        # ── Step 1: Validate ──────────────────────────────────────────────────
        result = validate(raw)

        if not result.is_valid:
            await insert_failure(self.pool, result.failure)
            await self._consumer.commit()
            return

        reading = result.reading

        # ── Step 2: Write telemetry ───────────────────────────────────────────
        try:
            inserted = await insert_telemetry(self.pool, reading)
        except Exception as exc:
            logger.error(
                "Failed to write telemetry for %s: %s",
                reading.device_id,
                exc,
            )
            # do not commit — replay this message on restart
            return

        # ── Step 3: Update device connectivity ───────────────────────────────
        advances_live_state = await update_last_seen(
            pool=self.pool,
            device_id=reading.device_id,
            device_type=reading.device_type,
            now=reading.timestamp,
        )

        if not inserted or not advances_live_state:
            logger.debug(
                "Skipping live analysis for duplicate or stale reading: %s",
                reading.device_id,
            )
            await self._consumer.commit()
            return

        # ── Step 4: Anomaly detection ─────────────────────────────────────────
        anomalies = await asyncio.to_thread(
            self.analyser.analyse,
            device_id=reading.device_id,
            device_type=reading.device_type,
            timestamp=reading.timestamp,
            metrics=reading.metrics,
        )

        # ── Step 5: Handle alerts ─────────────────────────────────────────────
        if anomalies:
            self._clean_streak[reading.device_id] = 0
            await handle_anomalies(
                pool=self.pool,
                device_id=reading.device_id,
                device_type=reading.device_type,
                anomalies=anomalies,
            )
        else:
            self._clean_streak[reading.device_id] += 1
            if self._clean_streak[reading.device_id] >= 3:
                await self._check_resolutions(reading)

        # ── Step 6: Commit offset ─────────────────────────────────────────────
        await self._consumer.commit()

    async def _check_resolutions(self, reading):
        """
        For each metric in a clean reading, check if there's
        an active alert for it that can now be resolved.
        """
        async with self.pool.acquire() as conn:
            active = await conn.fetch(
                """
                SELECT metric FROM current_alerts
                WHERE device_id = $1
                """,
                reading.device_id,
            )

        active_metrics = {r["metric"] for r in active}
        clean_metrics = set(reading.metrics.keys())

        for metric in active_metrics & clean_metrics:
            await resolve_alert(
                pool=self.pool,
                device_id=reading.device_id,
                metric=metric,
            )


async def run_watchdog(pool: asyncpg.Pool):
    """
    Background task that periodically checks for devices
    that have gone silent and marks them disconnected.
    Runs every WATCHDOG_INTERVAL_S seconds.
    """
    logger.info(
        "Watchdog started — checking every %ds, threshold=%ds",
        WATCHDOG_INTERVAL_S,
        DISCONNECTION_THRESHOLD_S,
    )
    while True:
        await asyncio.sleep(WATCHDOG_INTERVAL_S)
        try:
            await mark_devices_disconnected(
                pool=pool,
                disconnection_threshold_s=DISCONNECTION_THRESHOLD_S,
            )
        except Exception as exc:
            logger.error("Watchdog error: %s", exc)
