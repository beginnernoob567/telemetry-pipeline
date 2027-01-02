import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta
from uuid import uuid4

from analyser import AnomalyResult
from alerting import handle_anomalies, resolve_alert
from storage import (
    DISCONNECTION_THRESHOLD_S,
    create_pool,
    mark_devices_disconnected,
    update_device_health,
    update_last_seen,
)


class TransactionPool:
    """Expose one transactional connection through the pool interface."""

    def __init__(self, connection):
        self.connection = connection

    @asynccontextmanager
    async def acquire(self):
        yield self.connection


async def main():
    pool = await create_pool()
    device = f"IN_BLR_CHIL_TEST{uuid4().hex[:8]}"
    metric = "ambient_temp_c"
    passed = 0

    def check(condition, description):
        nonlocal passed

        if not condition:
            raise AssertionError(description)

        passed += 1
        print(f"PASS {passed:02d}: {description}", flush=True)

    try:
        async with pool.acquire() as conn:
            transaction = conn.transaction()
            await transaction.start()

            try:
                db = TransactionPool(conn)

                async def state():
                    return await conn.fetchrow(
                        """
                        SELECT status, since, last_seen
                        FROM device_status
                        WHERE device_id = $1
                        """,
                        device,
                    )

                async def alert_count():
                    return await conn.fetchval(
                        """
                        SELECT COUNT(*) FROM current_alerts
                        WHERE device_id = $1
                        """,
                        device,
                    )

                async def history_count():
                    return await conn.fetchval(
                        """
                        SELECT COUNT(*) FROM alert_history
                        WHERE device_id = $1
                        """,
                        device,
                    )

                async def heartbeat(timestamp):
                    return await update_last_seen(
                        db, device, "CHIL", timestamp
                    )

                async def anomaly(timestamp):
                    return await handle_anomalies(
                        db,
                        device,
                        "CHIL",
                        [
                            AnomalyResult(
                                device,
                                metric,
                                35,
                                "CRITICAL",
                                "threshold",
                                "Synthetic integration test",
                                timestamp,
                            )
                        ],
                    )

                role = await conn.fetchval("SELECT current_user")

                check(
                    role == "pipeline_consumer",
                    "Connected using restricted consumer role",
                )

                now = await conn.fetchval("SELECT NOW()")

                old = now - timedelta(
                    seconds=DISCONNECTION_THRESHOLD_S + 60
                )

                check(
                    not await heartbeat(old),
                    "Historical first reading is not live telemetry",
                )

                check(
                    (await state())["status"] == "disconnected",
                    "Historical first reading creates disconnected device",
                )

                fresh = now - timedelta(seconds=2)

                check(
                    await heartbeat(fresh),
                    "Fresh heartbeat advances live state",
                )

                healthy = await state()

                check(
                    healthy["status"] == "healthy",
                    "Disconnected device recovers to healthy",
                )

                newer = fresh + timedelta(milliseconds=100)

                await heartbeat(newer)
                repeated = await state()

                check(
                    repeated["since"] == healthy["since"],
                    "Repeated healthy heartbeat preserves since",
                )

                check(
                    repeated["last_seen"] == newer,
                    "New heartbeat advances last_seen",
                )

                check(
                    not await heartbeat(fresh),
                    "Out-of-order heartbeat is rejected",
                )

                check(
                    (await state())["last_seen"] == newer,
                    "Out-of-order heartbeat cannot regress last_seen",
                )

                check(
                    not await heartbeat(newer),
                    "Equal-timestamp heartbeat does not advance live state",
                )

                check(
                    await anomaly(newer) == 1,
                    "First anomaly writes alert history",
                )

                unhealthy = await state()

                check(
                    unhealthy["status"] == "unhealthy",
                    "Anomaly marks device unhealthy",
                )

                check(
                    unhealthy["last_seen"] == newer,
                    "Anomaly does not manufacture a heartbeat",
                )

                check(
                    await alert_count() == 1,
                    "Current alert is present",
                )

                await resolve_alert(db, device, metric)

                check(
                    (await state())["status"] == "healthy",
                    "Resolving final alert restores healthy status",
                )

                check(
                    (await state())["last_seen"] == newer,
                    "Alert resolution preserves last_seen",
                )

                check(
                    await anomaly(newer) == 0,
                    "Cooldown suppresses repeated alert history",
                )

                check(
                    await alert_count() == 1,
                    "Cooldown does not suppress current alert",
                )

                check(
                    await history_count() == 1,
                    "Cooldown preserves historical alert count",
                )

                check(
                    (await state())["status"] == "unhealthy",
                    "Recurring anomaly restores unhealthy status",
                )

                # Simulate an expired heartbeat without waiting.
                await conn.execute(
                    """
                    UPDATE device_status
                    SET last_seen = $2
                    WHERE device_id = $1
                    """,
                    device,
                    old,
                )

                disconnected = await mark_devices_disconnected(
                    db, DISCONNECTION_THRESHOLD_S
                )

                check(
                    device in disconnected,
                    "Watchdog disconnects silent device",
                )

                before = await state()

                await update_device_health(
                    db, device, "healthy"
                )

                check(
                    await state() == before,
                    "Health update cannot reconnect disconnected device",
                )

                check(
                    not await heartbeat(
                        old + timedelta(seconds=1)
                    ),
                    "Newer but expired telemetry cannot reconnect device",
                )

                check(
                    (await state())["status"] == "disconnected",
                    "Expired telemetry preserves disconnected status",
                )

                await heartbeat(newer)

                check(
                    (await state())["status"] == "unhealthy",
                    "Fresh telemetry with active alert restores unhealthy",
                )

                # Disconnect again and resolve the outstanding alert.
                await conn.execute(
                    """
                    UPDATE device_status
                    SET last_seen = $2
                    WHERE device_id = $1
                    """,
                    device,
                    old,
                )

                await mark_devices_disconnected(
                    db, DISCONNECTION_THRESHOLD_S
                )

                before = await state()

                await resolve_alert(db, device, metric)

                check(
                    await state() == before,
                    "Alert resolution cannot reconnect disconnected device",
                )

                check(
                    await alert_count() == 0,
                    "Outstanding alert was resolved",
                )

                await heartbeat(newer)

                check(
                    (await state())["status"] == "healthy",
                    "Fresh telemetry without active alerts restores healthy",
                )

            finally:
                await transaction.rollback()
                print("Database test transaction rolled back")

            remaining = await conn.fetchval(
                """
                SELECT COUNT(*) FROM device_status
                WHERE device_id = $1
                """,
                device,
            )

            check(
                remaining == 0,
                "No synthetic device remains after rollback",
            )

    finally:
        await pool.close()

    print(f"\nSUCCESS: {passed} integration checks passed")


if __name__ == "__main__":
    asyncio.run(main())
