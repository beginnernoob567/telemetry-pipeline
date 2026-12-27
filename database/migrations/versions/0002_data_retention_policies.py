"""data retention policies

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-27 06:44:10.703752

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""

    # Timestamp level retention
    op.execute("""
        CREATE INDEX idx_alert_history_retention
            ON public.alert_history (timestamp);
    """)

    # Received at level retention
    op.execute("""
        CREATE INDEX idx_failures_retention
            ON public.failures (received_at);
    """)

    # ============================================================================
    #  RETENTION POLICY - ALERTS HISTORY AND FAILURES
    # ============================================================================
    op.execute("""
    CREATE OR REPLACE PROCEDURE public.cleanup_historical_data(
    job_id INTEGER,
    config JSONB
    )
    LANGUAGE plpgsql
    AS $$
    BEGIN
        DELETE FROM public.alert_history
            WHERE alert_id IN (
            SELECT alert_id
            FROM public.alert_history
            WHERE timestamp < NOW() - INTERVAL '30 days'
            ORDER BY timestamp ASC
            LIMIT 5000
    );

        DELETE FROM public.failures
            WHERE failure_id IN (
            SELECT failure_id
            FROM public.failures
            WHERE received_at < NOW() - INTERVAL '7 days'
            ORDER BY received_at ASC
            LIMIT 5000
    );
    END;
    $$;
    """)

    op.execute("""
        SELECT add_job(
            'public.cleanup_historical_data',
            INTERVAL '15 minutes'
        );
    """)
    # ============================================================================
    # RETENTION POLICY - TELEMETRY
    # ============================================================================

    op.execute("""
        SELECT set_chunk_time_interval(
            'public.telemetry',
            INTERVAL '1 day'
        );
    """)

    op.execute("""
        SELECT add_retention_policy(
            'public.telemetry',
            INTERVAL '7 days',
            if_not_exists => TRUE
        );  
    """)


def downgrade() -> None:
    """Downgrade schema."""

    # ============================================================================
    # RETENTION POLICY - TELEMETRY DOWNGRADE
    # ============================================================================
    op.execute("SELECT remove_retention_policy('public.telemetry', if_exists => true);")
    op.execute("SELECT set_chunk_time_interval('public.telemetry', INTERVAL '7 days');")

    # ============================================================================
    #  RETENTION POLICY - ALERTS HISTORY AND FAILURES
    # ============================================================================
    op.execute("""
        SELECT delete_job(job_id)
        FROM timescaledb_information.jobs
        WHERE proc_schema = 'public'
        AND proc_name = 'cleanup_historical_data';
    """)
    op.execute("DROP PROCEDURE IF EXISTS public.cleanup_historical_data(INT, JSONB);")

    # Timestamp level retention downgrade
    op.execute("DROP INDEX public.idx_alert_history_retention")

    # Received at level retention downgrade
    op.execute("DROP INDEX public.idx_failures_retention")
