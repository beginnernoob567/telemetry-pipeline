DO $$
BEGIN
    -- Verify migration revision
    IF NOT EXISTS (
        SELECT 1
        FROM public.alembic_version
        WHERE version_num = '0002'
    ) THEN
        RAISE EXCEPTION 'Expected migration revision 0002';
    END IF;

    -- Verify telemetry chunk interval
    IF NOT EXISTS (
        SELECT 1
        FROM timescaledb_information.dimensions
        WHERE hypertable_schema = 'public'
          AND hypertable_name = 'telemetry'
          AND column_name = 'timestamp'
          AND time_interval = INTERVAL '1 day'
    ) THEN
        RAISE EXCEPTION 'Incorrect telemetry chunk interval';
    END IF;

    -- Verify native telemetry retention policy
    IF NOT EXISTS (
        SELECT 1
        FROM timescaledb_information.jobs
        WHERE proc_name = 'policy_retention'
          AND hypertable_schema = 'public'
          AND hypertable_name = 'telemetry'
          AND (config->>'drop_after')::INTERVAL = INTERVAL '7 days'
          AND schedule_interval = INTERVAL '1 day'
          AND scheduled = TRUE
    ) THEN
        RAISE EXCEPTION 'Incorrect telemetry retention policy';
    END IF;

    -- Verify custom cleanup procedure
    IF to_regprocedure(
        'public.cleanup_historical_data(integer,jsonb)'
    ) IS NULL THEN
        RAISE EXCEPTION 'Missing historical cleanup procedure';
    END IF;

    -- Verify exactly one scheduled cleanup job
    IF (
        SELECT COUNT(*)
        FROM timescaledb_information.jobs
        WHERE proc_schema = 'public'
          AND proc_name = 'cleanup_historical_data'
    ) <> 1 THEN
        RAISE EXCEPTION 'Expected exactly one historical cleanup job';
    END IF;

    -- Verify cleanup schedule
    IF NOT EXISTS (
        SELECT 1
        FROM timescaledb_information.jobs
        WHERE proc_schema = 'public'
          AND proc_name = 'cleanup_historical_data'
          AND schedule_interval = INTERVAL '15 minutes'
          AND scheduled = TRUE
    ) THEN
        RAISE EXCEPTION 'Incorrect historical cleanup schedule';
    END IF;

    -- Verify alert history retention index
    IF NOT EXISTS (
        SELECT 1
        FROM pg_indexes
        WHERE schemaname = 'public'
          AND tablename = 'alert_history'
          AND indexname = 'idx_alert_history_retention'
    ) THEN
        RAISE EXCEPTION 'Missing alert history retention index';
    END IF;

    -- Verify failures retention index
    IF NOT EXISTS (
        SELECT 1
        FROM pg_indexes
        WHERE schemaname = 'public'
          AND tablename = 'failures'
          AND indexname = 'idx_failures_retention'
    ) THEN
        RAISE EXCEPTION 'Missing failures retention index';
    END IF;

    RAISE NOTICE 'Retention configuration validation passed';
END;
$$;
