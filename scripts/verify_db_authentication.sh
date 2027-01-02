#!/usr/bin/env bash

set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

docker compose "$@" exec -T \
    -e MIGRATOR_DB_PASSWORD \
    -e CONSUMER_DB_PASSWORD \
    -e DASHBOARD_DB_PASSWORD \
    timescaledb sh -ec '

    connect() {
        PGPASSWORD="$2" psql -X -w \
            -h 127.0.0.1 \
            -U "$1" \
            -d "$POSTGRES_DB" \
            -Atc "SELECT current_user"
    }

    expect_success() {
        result="$(connect "$1" "$2")"

        if [ "$result" != "$1" ]; then
            echo "FAIL: Unexpected identity for $1" >&2
            exit 1
        fi

        echo "PASS: Authentication succeeded for $1"
    }

    expect_failure() {
        if result="$(connect "$1" "$2" 2>&1)"; then
            echo "FAIL: Unexpected login for $1" >&2
            exit 1
        fi

        if ! printf "%s\n" "$result" | grep -Fq "$3"; then
            echo "FAIL: Unexpected connection error for $1" >&2
            exit 1
        fi

        echo "PASS: Authentication denied for $1"
    }

    expect_success "$POSTGRES_USER" "$POSTGRES_PASSWORD"
    expect_success pipeline_migrator "$MIGRATOR_DB_PASSWORD"
    expect_success pipeline_consumer "$CONSUMER_DB_PASSWORD"
    expect_success pipeline_dashboard "$DASHBOARD_DB_PASSWORD"

    expect_failure "$POSTGRES_USER" "" \
        "no password supplied"

    expect_failure pipeline_consumer "invalid-password" \
        "password authentication failed"

    expect_failure pipeline_dashboard "invalid-password" \
        "password authentication failed"

    expect_failure pipeline_owner "invalid-password" \
        "pg_hba.conf rejects connection"

    expect_failure pipeline_ingestion "invalid-password" \
        "pg_hba.conf rejects connection"

    expect_failure pipeline_readonly "invalid-password" \
        "pg_hba.conf rejects connection"

    echo "All database authentication tests passed"
'