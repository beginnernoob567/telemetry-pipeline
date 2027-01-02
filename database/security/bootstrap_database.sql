\set ON_ERROR_STOP on

BEGIN;

-- 1. Bootstrap required extensions.
CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- 2. Configure database and schema access.
SELECT format(
    'GRANT CONNECT ON DATABASE %I TO pipeline_migrator, pipeline_ingestion, pipeline_readonly',
    current_database()
)
\gexec

REVOKE CREATE ON SCHEMA public FROM PUBLIC;

GRANT USAGE, CREATE ON SCHEMA public TO pipeline_owner;
GRANT USAGE ON SCHEMA public TO pipeline_ingestion, pipeline_readonly;

-- 3. Transfer existing application tables.
SELECT format(
    'ALTER TABLE %I.%I OWNER TO pipeline_owner',
    schemaname,
    tablename
)
FROM pg_tables
WHERE schemaname = 'public'
  AND tablename IN (
      'alembic_version',
      'telemetry',
      'device_status',
      'current_alerts',
      'alert_history',
      'failures'
  )
  AND tableowner <> 'pipeline_owner'
\gexec

-- 4. Transfer the existing cleanup procedure.
DO $$
BEGIN
    IF to_regprocedure(
        'public.cleanup_historical_data(integer,jsonb)'
    ) IS NOT NULL THEN
        ALTER PROCEDURE public.cleanup_historical_data(
            INTEGER, JSONB
        ) OWNER TO pipeline_owner;
    END IF;
END
$$;

COMMIT;

-- 5. Transfer the existing application cleanup job.
BEGIN;

SELECT EXISTS (
    SELECT 1
    FROM timescaledb_information.jobs
    WHERE proc_schema = 'public'
      AND proc_name = 'cleanup_historical_data'
      AND owner::text <> 'pipeline_owner'
) AS transfer_required
\gset

\if :transfer_required

SELECT delete_job(job_id)
FROM timescaledb_information.jobs
WHERE proc_schema = 'public'
  AND proc_name = 'cleanup_historical_data'
  AND owner::text <> 'pipeline_owner';

SET LOCAL ROLE pipeline_owner;

SELECT add_job(
    'public.cleanup_historical_data',
    INTERVAL '15 minutes',
    scheduled => TRUE,
    fixed_schedule => TRUE
);

\endif

COMMIT;