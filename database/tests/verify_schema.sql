DO $$
DECLARE
    object_name TEXT;
BEGIN
    -- Verify required application tables
    FOREACH object_name IN ARRAY ARRAY[
        'telemetry',
        'alert_history',
        'failures',
        'device_status',
        'current_alerts'
    ]
    LOOP
        IF to_regclass('public.' || object_name) IS NULL THEN
            RAISE EXCEPTION 'Missing table: %', object_name;
        END IF;
    END LOOP;

    -- Verify required extensions
    FOREACH object_name IN ARRAY ARRAY[
        'timescaledb',
        'uuid-ossp'
    ]
    LOOP
        IF NOT EXISTS (
            SELECT 1
            FROM pg_extension
            WHERE extname = object_name
        ) THEN
            RAISE EXCEPTION 'Missing extension: %', object_name;
        END IF;
    END LOOP;

    -- Verify telemetry hypertable
    IF NOT EXISTS (
        SELECT 1
        FROM timescaledb_information.hypertables
        WHERE hypertable_schema = 'public'
          AND hypertable_name = 'telemetry'
    ) THEN
        RAISE EXCEPTION 'Telemetry is not a hypertable';
    END IF;

    -- Verify required indexes
    FOREACH object_name IN ARRAY ARRAY[
        'idx_telemetry_device_time',
        'idx_telemetry_device_type',
        'idx_telemetry_metrics',
        'idx_alert_history_cooldown',
        'idx_alert_history_severity',
        'idx_failures_unresolved',
        'idx_device_status_status'
    ]
    LOOP
        IF NOT EXISTS (
            SELECT 1
            FROM pg_indexes
            WHERE schemaname = 'public'
              AND indexname = object_name
        ) THEN
            RAISE EXCEPTION 'Missing index: %', object_name;
        END IF;
    END LOOP;

    -- Verify telemetry uniqueness constraint
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'uq_telemetry_reading'
          AND conrelid = 'public.telemetry'::regclass
          AND contype = 'u'
    ) THEN
        RAISE EXCEPTION 'Missing telemetry uniqueness constraint';
    END IF;

    -- Verify primary key constraints
    FOREACH object_name IN ARRAY ARRAY[
        'alert_history',
        'failures',
        'device_status',
        'current_alerts'
    ]
    LOOP
        IF NOT EXISTS (
            SELECT 1
            FROM pg_constraint
            WHERE conrelid = to_regclass('public.' || object_name)
              AND contype = 'p'
        ) THEN
            RAISE EXCEPTION 'Missing primary key: %', object_name;
        END IF;
    END LOOP;

    RAISE NOTICE 'Database schema validation passed';
END;
$$;