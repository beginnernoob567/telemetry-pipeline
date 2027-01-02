\set ON_ERROR_STOP on

BEGIN;

-- Verify consumer permissions.
SET SESSION AUTHORIZATION pipeline_consumer;

SELECT device_id FROM public.telemetry LIMIT 1;

SELECT 1 FROM public.alert_history LIMIT 1;

INSERT INTO public.failures (raw_payload, error_reason)
VALUES ('{}', 'permission_test');

UPDATE public.device_status
SET status = 'healthy'
WHERE FALSE;

DELETE FROM public.current_alerts
WHERE FALSE;

DO $$
DECLARE
    statement TEXT;
BEGIN
    FOREACH statement IN ARRAY ARRAY[
        'SELECT raw_payload FROM public.failures LIMIT 1',
        'SELECT error_reason FROM public.failures LIMIT 1',
        'DELETE FROM public.telemetry WHERE FALSE',
        'UPDATE public.telemetry SET scenario = ''test'' WHERE FALSE',
        'DELETE FROM public.alert_history WHERE FALSE',
        'TRUNCATE TABLE public.failures',
        'CREATE TABLE public._permission_test (id INTEGER)',
        'SET ROLE pipeline_owner',
        'SELECT * FROM public.alembic_version'
    ]
    LOOP
        BEGIN
            EXECUTE statement;

            RAISE EXCEPTION
                'Consumer unexpectedly permitted: %', statement;

        EXCEPTION
            WHEN insufficient_privilege THEN
                RAISE NOTICE
                    'PASS: Consumer denied: %', statement;
        END;
    END LOOP;
END
$$;

RESET SESSION AUTHORIZATION;

ROLLBACK;

-- Verify dashboard permissions.
BEGIN;

SET SESSION AUTHORIZATION pipeline_dashboard;

SELECT device_id, timestamp
FROM public.telemetry
LIMIT 1;

SELECT failure_id, received_at, resolved
FROM public.failures
LIMIT 1;

SELECT COUNT(*)
FROM public.failures
WHERE resolved = FALSE;

DO $$
DECLARE
    statement TEXT;
BEGIN
    FOREACH statement IN ARRAY ARRAY[
        'SELECT raw_payload FROM public.failures LIMIT 1',
        'SELECT error_reason FROM public.failures LIMIT 1',
        'SELECT * FROM public.failures LIMIT 1',
        'INSERT INTO public.failures (raw_payload, error_reason)
         VALUES (''{}'', ''permission_test'')',
        'UPDATE public.device_status SET status = ''healthy'' WHERE FALSE',
        'DELETE FROM public.telemetry WHERE FALSE',
        'TRUNCATE TABLE public.failures',
        'CREATE TABLE public._permission_test (id INTEGER)',
        'SET ROLE pipeline_owner',
        'SELECT * FROM public.alembic_version'
    ]
    LOOP
        BEGIN
            EXECUTE statement;

            RAISE EXCEPTION
                'Dashboard unexpectedly permitted: %', statement;

        EXCEPTION
            WHEN insufficient_privilege THEN
                RAISE NOTICE
                    'PASS: Dashboard denied: %', statement;
        END;
    END LOOP;
END
$$;

RESET SESSION AUTHORIZATION;

ROLLBACK;

\echo 'All database permission tests passed'