"""Initial Schema.

Revision ID: 0001
Revises:
Create Date: 2026-12-26 16:45:48.915193
"""

from collections.abc import Sequence

from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""

    # ========================================================================
    # EXTENSIONS & SYSTEM INITIALISATION
    # ========================================================================

    op.execute("CREATE EXTENSION IF NOT EXISTS timescaledb;")
    op.execute('CREATE EXTENSION IF NOT EXISTS "uuid-ossp";')

    # ========================================================================
    # TIME-SERIES LEDGER: TELEMETRY
    # ========================================================================

    op.execute("""
        CREATE TABLE telemetry (
            timestamp   TIMESTAMPTZ NOT NULL,
            device_id   VARCHAR(50) NOT NULL,
            country     VARCHAR(10) NOT NULL,
            city        VARCHAR(10) NOT NULL,
            device_type VARCHAR(20) NOT NULL,
            unit_id     VARCHAR(10) NOT NULL,
            metrics     JSONB       NOT NULL,
            scenario    VARCHAR(30) NULL
        );
    """)

    op.execute("""
        SELECT create_hypertable('telemetry', 'timestamp');
    """)

    # Real-time asset tracking and dashboards
    op.execute("""
        CREATE INDEX idx_telemetry_device_time
            ON telemetry (device_id, timestamp DESC);
    """)

    # Fleet-level filtering by device type
    op.execute("""
        CREATE INDEX idx_telemetry_device_type
            ON telemetry (device_type, timestamp DESC);
    """)

    # Metric-level queries
    op.execute("""
        CREATE INDEX idx_telemetry_metrics
            ON telemetry USING GIN (metrics);
    """)

    op.execute("""
        ALTER TABLE telemetry
            ADD CONSTRAINT uq_telemetry_reading
            UNIQUE (device_id, timestamp, metrics);
    """)

    # ========================================================================
    # INCIDENT LOGS: ALERT HISTORY
    # ========================================================================

    op.execute("""
        CREATE TABLE alert_history (
            alert_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            device_id       VARCHAR(50) NOT NULL,
            device_type     VARCHAR(20) NOT NULL,
            metric          VARCHAR(50) NOT NULL,
            value           FLOAT NOT NULL,
            timestamp       TIMESTAMPTZ DEFAULT NOW(),
            severity        VARCHAR(20) NOT NULL
                            CHECK (severity IN (
                                'INFO', 'WARNING', 'CRITICAL'
                            )),
            detection_layer VARCHAR(30) NOT NULL
                            CHECK (detection_layer IN (
                                'threshold',
                                'rolling_zscore',
                                'isolation_forest'
                            )),
            message         TEXT NOT NULL,
            first_seen      TIMESTAMPTZ DEFAULT NOW()
        );
    """)

    # Cooldown enforcement
    op.execute("""
        CREATE INDEX idx_alert_history_cooldown
            ON alert_history (device_id, metric, timestamp DESC);
    """)

    # Dashboard filtering by severity
    op.execute("""
        CREATE INDEX idx_alert_history_severity
            ON alert_history (severity, timestamp DESC);
    """)

    # ========================================================================
    # QUARANTINE LEDGER: PIPELINE FAILURES (DLQ)
    # ========================================================================

    op.execute("""
        CREATE TABLE failures (
            failure_id   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            raw_payload  TEXT NOT NULL,
            error_reason TEXT NOT NULL,
            received_at  TIMESTAMPTZ DEFAULT NOW(),
            resolved     BOOLEAN DEFAULT FALSE
        );
    """)

    # Dashboard filtering of unresolved failures
    op.execute("""
        CREATE INDEX idx_failures_unresolved
            ON failures (resolved, received_at DESC);
    """)

    # ========================================================================
    # DEVICE HEALTH: CURRENT STATUS
    # ========================================================================

    op.execute("""
        CREATE TABLE device_status (
            device_id   VARCHAR(50) PRIMARY KEY,
            device_type VARCHAR(20) NOT NULL,
            status      VARCHAR(20) NOT NULL DEFAULT 'healthy'
                        CHECK (status IN (
                            'healthy', 'unhealthy', 'disconnected'
                        )),
            since       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            last_seen   TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
    """)

    op.execute("""
        CREATE INDEX idx_device_status_status
            ON device_status (status);
    """)

    # ========================================================================
    # CURRENT ALERTS: LATEST ALERT PER DEVICE + METRIC
    # ========================================================================

    op.execute("""
        CREATE TABLE current_alerts (
            device_id       VARCHAR(50) NOT NULL,
            metric          VARCHAR(50) NOT NULL,
            value           FLOAT NOT NULL,
            severity        VARCHAR(20) NOT NULL
                            CHECK (severity IN (
                                'INFO', 'WARNING', 'CRITICAL'
                            )),
            detection_layer VARCHAR(30) NOT NULL
                            CHECK (detection_layer IN (
                                'threshold',
                                'rolling_zscore',
                                'isolation_forest'
                            )),
            message         TEXT NOT NULL,
            first_seen      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            last_updated    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            PRIMARY KEY (device_id, metric)
        );
    """)


def downgrade() -> None:
    """Downgrade schema.

    WARNING: Removes all application tables and their stored data.
    Database extensions are intentionally preserved.
    """

    op.drop_table("current_alerts")
    op.drop_table("device_status")
    op.drop_table("failures")
    op.drop_table("alert_history")
    op.drop_table("telemetry")
