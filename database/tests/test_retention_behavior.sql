BEGIN;

-- Insert 5,001 expired alerts
INSERT INTO public.alert_history (
    device_id,
    device_type,
    metric,
    value,
    timestamp,
    severity,
    detection_layer,
    message
)
SELECT
    'RETENTION_TEST',
    'chiller',
    'temperature',
    50,
    NOW() - INTERVAL '31 days',
    'WARNING',
    'threshold',
    'Expired test alert'
FROM generate_series(1, 5001);

-- Insert one valid alert
INSERT INTO public.alert_history (
    device_id,
    device_type,
    metric,
    value,
    timestamp,
    severity,
    detection_layer,
    message
)
VALUES (
    'RETENTION_TEST',
    'chiller',
    'temperature',
    50,
    NOW() - INTERVAL '29 days',
    'WARNING',
    'threshold',
    'Valid test alert'
);

-- Insert 5,001 expired failures
INSERT INTO public.failures (
    raw_payload,
    error_reason,
    received_at
)
SELECT
    'RETENTION_TEST',
    'Expired test failure',
    NOW() - INTERVAL '8 days'
FROM generate_series(1, 5001);

-- Insert one valid failure
INSERT INTO public.failures (
    raw_payload,
    error_reason,
    received_at
)
VALUES (
    'RETENTION_TEST',
    'Valid test failure',
    NOW() - INTERVAL '6 days'
);

-- Execute cleanup directly
CALL public.cleanup_historical_data(NULL, NULL);

DO $$
BEGIN
    -- Verify alert batch limit
    IF (
        SELECT COUNT(*)
        FROM public.alert_history
        WHERE device_id = 'RETENTION_TEST'
          AND message = 'Expired test alert'
    ) <> 1 THEN
        RAISE EXCEPTION 'Alert cleanup batch limit failed';
    END IF;

    -- Verify failure batch limit
    IF (
        SELECT COUNT(*)
        FROM public.failures
        WHERE raw_payload = 'RETENTION_TEST'
          AND error_reason = 'Expired test failure'
    ) <> 1 THEN
        RAISE EXCEPTION 'Failure cleanup batch limit failed';
    END IF;

    RAISE NOTICE 'Cleanup batch limit validation passed';
END;
$$;

-- Execute cleanup again
CALL public.cleanup_historical_data(NULL, NULL);

DO $$
BEGIN
    -- Verify remaining expired alerts removed
    IF EXISTS (
        SELECT 1
        FROM public.alert_history
        WHERE device_id = 'RETENTION_TEST'
          AND message = 'Expired test alert'
    ) THEN
        RAISE EXCEPTION 'Expired alerts remain';
    END IF;

    -- Verify remaining expired failures removed
    IF EXISTS (
        SELECT 1
        FROM public.failures
        WHERE raw_payload = 'RETENTION_TEST'
          AND error_reason = 'Expired test failure'
    ) THEN
        RAISE EXCEPTION 'Expired failures remain';
    END IF;

    -- Verify valid alert preserved
    IF (
        SELECT COUNT(*)
        FROM public.alert_history
        WHERE device_id = 'RETENTION_TEST'
          AND message = 'Valid test alert'
    ) <> 1 THEN
        RAISE EXCEPTION 'Valid alert was not preserved';
    END IF;

    -- Verify valid failure preserved
    IF (
        SELECT COUNT(*)
        FROM public.failures
        WHERE raw_payload = 'RETENTION_TEST'
          AND error_reason = 'Valid test failure'
    ) <> 1 THEN
        RAISE EXCEPTION 'Valid failure was not preserved';
    END IF;

    RAISE NOTICE 'Custom cleanup behavior validation passed';
END;
$$;

ROLLBACK;

-- Discover the native retention job dynamically
SELECT job_id AS retention_job_id
FROM timescaledb_information.jobs
WHERE proc_name = 'policy_retention'
  AND hypertable_schema = 'public'
  AND hypertable_name = 'telemetry'
\gset

-- Insert expired and valid telemetry
INSERT INTO public.telemetry (
    timestamp,
    device_id,
    country,
    city,
    device_type,
    unit_id,
    metrics,
    scenario
)
VALUES
(
    NOW() - INTERVAL '15 days',
    'RETENTION_TEST',
    'IN',
    'BLR',
    'chiller',
    'TEST01',
    '{"temperature": 50}',
    'retention_expired'
),
(
    NOW() - INTERVAL '2 days',
    'RETENTION_TEST',
    'IN',
    'BLR',
    'chiller',
    'TEST01',
    '{"temperature": 50}',
    'retention_valid'
);

-- Execute native retention policy
CALL run_job(:retention_job_id);

DO $$
BEGIN
    -- Verify expired telemetry removed
    IF EXISTS (
        SELECT 1
        FROM public.telemetry
        WHERE device_id = 'RETENTION_TEST'
          AND scenario = 'retention_expired'
    ) THEN
        RAISE EXCEPTION 'Expired telemetry was not removed';
    END IF;

    -- Verify recent telemetry preserved
    IF (
        SELECT COUNT(*)
        FROM public.telemetry
        WHERE device_id = 'RETENTION_TEST'
          AND scenario = 'retention_valid'
    ) <> 1 THEN
        RAISE EXCEPTION 'Valid telemetry was not preserved';
    END IF;

    RAISE NOTICE 'Native telemetry retention validation passed';
END;
$$;

-- Clean up surviving test data
DELETE FROM public.telemetry
WHERE device_id = 'RETENTION_TEST';