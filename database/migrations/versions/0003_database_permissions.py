"""Configure least-privilege application database permissions."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    # Consumer permissions.
    op.execute("""
        GRANT SELECT, INSERT
        ON public.telemetry
        TO pipeline_ingestion
    """)

    op.execute("""
        GRANT SELECT, INSERT, UPDATE
        ON public.device_status
        TO pipeline_ingestion
    """)

    op.execute("""
        GRANT SELECT, INSERT, UPDATE, DELETE
        ON public.current_alerts
        TO pipeline_ingestion
    """)

    op.execute("""
        GRANT SELECT, INSERT
        ON public.alert_history
        TO pipeline_ingestion
    """)

    op.execute("""
        GRANT INSERT
        ON public.failures
        TO pipeline_ingestion
    """)

    # Dashboard permissions.
    op.execute("""
        GRANT SELECT
        ON public.telemetry,
           public.device_status,
           public.current_alerts,
           public.alert_history
        TO pipeline_readonly
    """)

    # Restrict access to sensitive failure diagnostics.
    op.execute("""
        REVOKE ALL ON public.failures
        FROM pipeline_readonly
    """)

    op.execute("""
        GRANT SELECT (failure_id, received_at, resolved)
        ON public.failures
        TO pipeline_readonly
    """)

    # Restrict execution of the maintenance procedure.
    op.execute("""
        REVOKE EXECUTE
        ON PROCEDURE public.cleanup_historical_data(INTEGER, JSONB)
        FROM PUBLIC
    """)


def downgrade():
    op.execute("""
        REVOKE SELECT (failure_id, received_at, resolved)
        ON public.failures
        FROM pipeline_readonly
    """)

    op.execute("""
        REVOKE ALL PRIVILEGES
        ON public.telemetry,
           public.device_status,
           public.current_alerts,
           public.alert_history,
           public.failures
        FROM pipeline_ingestion, pipeline_readonly
    """)

    op.execute("""
        GRANT EXECUTE
        ON PROCEDURE public.cleanup_historical_data(INTEGER, JSONB)
        TO PUBLIC
    """)
