DO $$
DECLARE
    object_name TEXT;
BEGIN
    -- Verify application tables have been removed
    FOREACH object_name IN ARRAY ARRAY[
        'telemetry',
        'alert_history',
        'failures',
        'device_status',
        'current_alerts'
    ]
    LOOP
        IF to_regclass('public.' || object_name) IS NOT NULL THEN
            RAISE EXCEPTION 'Table still exists after downgrade: %',
                object_name;
        END IF;
    END LOOP;

    -- Verify no active Alembic revision remains
    IF EXISTS (SELECT 1 FROM public.alembic_version) THEN
        RAISE EXCEPTION 'Alembic revision remains after downgrade';
    END IF;

    RAISE NOTICE 'Database downgrade validation passed';
END;
$$;
