\set ON_ERROR_STOP on

\getenv migrator_password MIGRATOR_DB_PASSWORD
\getenv consumer_password CONSUMER_DB_PASSWORD
\getenv dashboard_password DASHBOARD_DB_PASSWORD

BEGIN;

-- ============================================================
-- Ownership and permission roles
-- TimescaleDB background jobs require the owner to have LOGIN.
-- Direct password authentication is disabled for pipeline_owner.
-- ============================================================

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'pipeline_owner'
    ) THEN
        CREATE ROLE pipeline_owner LOGIN;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'pipeline_ingestion'
    ) THEN
        CREATE ROLE pipeline_ingestion NOLOGIN;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'pipeline_readonly'
    ) THEN
        CREATE ROLE pipeline_readonly NOLOGIN;
    END IF;
END
$$;

-- ============================================================
-- Service authentication roles (LOGIN)
-- ============================================================

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'pipeline_migrator'
    ) THEN
        CREATE ROLE pipeline_migrator LOGIN;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'pipeline_consumer'
    ) THEN
        CREATE ROLE pipeline_consumer LOGIN;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'pipeline_dashboard'
    ) THEN
        CREATE ROLE pipeline_dashboard LOGIN;
    END IF;
END
$$;

-- ============================================================
-- Enforce role attributes
-- ============================================================

ALTER ROLE pipeline_owner
    LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS PASSWORD NULL;

ALTER ROLE pipeline_ingestion
    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS;

ALTER ROLE pipeline_readonly
    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS;

ALTER ROLE pipeline_migrator
    LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS;

ALTER ROLE pipeline_consumer
    LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS;

ALTER ROLE pipeline_dashboard
    LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS;

-- ============================================================
-- Assign role memberships
-- ============================================================

GRANT pipeline_owner TO pipeline_migrator
    WITH ADMIN FALSE, INHERIT FALSE, SET TRUE;

GRANT pipeline_ingestion TO pipeline_consumer
    WITH ADMIN FALSE, INHERIT TRUE, SET FALSE;

GRANT pipeline_readonly TO pipeline_dashboard
    WITH ADMIN FALSE, INHERIT TRUE, SET FALSE;

-- Configure service authentication credentials.
SET LOCAL password_encryption = 'scram-sha-256';

ALTER ROLE pipeline_migrator
    PASSWORD :'migrator_password';

ALTER ROLE pipeline_consumer
    PASSWORD :'consumer_password';

ALTER ROLE pipeline_dashboard
    PASSWORD :'dashboard_password';

COMMIT;