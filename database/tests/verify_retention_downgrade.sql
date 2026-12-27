DO $$
BEGIN
    -- Verify migration revision
    IF NOT EXISTS (
        SELECT 1
        FROM public.alembic_version
        WHERE version_num = '0001'
    ) THEN
        RAISE EXCEPTION 'Expected migration revision 0001';
    END IF;

    -- Verify native retention policy removal
    IF EXISTS (
        SELECT 1
        FROM timescaledb_information.jobs
        WHERE proc_name = 'policy_retention'
          AND hypertable_schema = 'public'
          AND hypertable_name = 'telemetry'
    ) THEN
        RAISE EXCEPTION 'Telemetry retention policy still exists';
    END IF;

    -- Verify custom cleanup job removal
    IF EXISTS (
        SELECT 1
        FROM timescaledb_information.jobs
        WHERE proc_schema = 'public'
          AND proc_name = 'cleanup_historical_data'
    ) THEN
        RAISE EXCEPTION 'Historical cleanup job still exists';
    END IF;

    -- Verify cleanup procedure removal
    IF to_regprocedure(
        'public.cleanup_historical_data(integer,jsonb)'
    ) IS NOT NULL THEN
        RAISE EXCEPTION 'Historical cleanup procedure still exists';
    END IF;

    -- Verify retention index removal
    IF EXISTS (
        SELECT 1
        FROM pg_indexes
        WHERE schemaname = 'public'
          AND indexname IN (
              'idx_alert_history_retention',
              'idx_failures_retention'
          )
    ) THEN
        RAISE EXCEPTION 'Retention indexes still exist';
    END IF;

    -- Verify original chunk interval restoration
    IF NOT EXISTS (
        SELECT 1
        FROM timescaledb_information.dimensions
        WHERE hypertable_schema = 'public'
          AND hypertable_name = 'telemetry'
          AND column_name = 'timestamp'
          AND time_interval = INTERVAL '7 days'
    ) THEN
        RAISE EXCEPTION 'Original chunk interval not restored';
    END IF;

    RAISE NOTICE 'Retention downgrade validation passed';
END;
$$;
