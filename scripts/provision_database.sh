#!/usr/bin/env bash

set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

# Validate credentials before making database changes.
for name in \
    MIGRATOR_DB_PASSWORD \
    CONSUMER_DB_PASSWORD \
    DASHBOARD_DB_PASSWORD
do
    if [[ -z "${!name:-}" ]]; then
        printf 'Missing required variable: %s\n' "$name" >&2
        exit 1
    fi
done

run_sql() {
    local sql_file="$1"
    shift

    printf '\nApplying %s\n' "$sql_file"

    docker compose "$@" exec -T \
        -e MIGRATOR_DB_PASSWORD \
        -e CONSUMER_DB_PASSWORD \
        -e DASHBOARD_DB_PASSWORD \
        timescaledb \
        sh -c '
            export PGPASSWORD="$POSTGRES_PASSWORD"
            exec psql -X -w -v ON_ERROR_STOP=1 \
                -h 127.0.0.1 \
                -U "$POSTGRES_USER" \
                -d "$POSTGRES_DB"
        ' < "$sql_file"
}

printf '\nStarting database\n'
docker compose "$@" up -d --wait timescaledb

# Administrative provisioning.
run_sql database/security/provision_roles.sql "$@"
run_sql database/security/bootstrap_database.sql "$@"

printf '\nInstalling database authentication policy\n'

test -s database/security/pg_hba.conf

docker compose "$@" exec -T -u postgres timescaledb sh -ec '
    cp -p "$PGDATA/pg_hba.conf" \
          "$PGDATA/pg_hba.conf.previous"

    restore_hba() {
        echo "Restoring previous authentication policy" >&2

        cp -p "$PGDATA/pg_hba.conf.previous" \
              "$PGDATA/pg_hba.conf"

        pg_ctl reload -D "$PGDATA"
    }

    admin_psql() {
        PGPASSWORD="$POSTGRES_PASSWORD" \
            psql -X -w -v ON_ERROR_STOP=1 \
                -h 127.0.0.1 \
                -U "$POSTGRES_USER" \
                -d "$POSTGRES_DB" "$@"
    }

    cat > "$PGDATA/pg_hba.conf.new"
    test -s "$PGDATA/pg_hba.conf.new"
    chmod 600 "$PGDATA/pg_hba.conf.new"

    mv "$PGDATA/pg_hba.conf.new" \
       "$PGDATA/pg_hba.conf"

    if ! admin_psql -Atc "
        SELECT COUNT(*) = 6
           AND COUNT(error) = 0
        FROM pg_hba_file_rules
    " | grep -qx t; then
        restore_hba
        exit 1
    fi

    if ! admin_psql -Atc "SELECT pg_reload_conf()" |
        grep -qx t; then
        restore_hba
        exit 1
    fi

    sleep 2

    if ! admin_psql -c "SELECT current_user"; then
        restore_hba
        exit 1
    fi

    echo "Authentication policy installed successfully"
' < database/security/pg_hba.conf

# Apply schema migrations and application permissions.
printf '\nApplying Alembic migrations\n'

docker compose "$@" run --rm --no-deps \
    db-migrate alembic upgrade head

printf '\nVerifying Alembic revision\n'

docker compose "$@" run --rm --no-deps \
    db-migrate alembic current --check-heads

printf '\nDatabase provisioning completed successfully\n'
