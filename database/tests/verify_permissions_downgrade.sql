\set ON_ERROR_STOP on

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM public.alembic_version
        WHERE version_num = '0002'
    ) THEN
        RAISE EXCEPTION 'Expected migration revision 0002';
    END IF;

    IF has_table_privilege(
        'pipeline_consumer',
        'public.telemetry',
        'INSERT'
    ) THEN
        RAISE EXCEPTION 'Consumer INSERT privilege was not revoked';
    END IF;

    IF has_table_privilege(
        'pipeline_dashboard',
        'public.telemetry',
        'SELECT'
    ) THEN
        RAISE EXCEPTION 'Dashboard SELECT privilege was not revoked';
    END IF;

    IF has_column_privilege(
        'pipeline_dashboard',
        'public.failures',
        'failure_id',
        'SELECT'
    ) THEN
        RAISE EXCEPTION 'Dashboard column privilege was not revoked';
    END IF;

    RAISE NOTICE 'Permission downgrade validation passed';
END
$$;