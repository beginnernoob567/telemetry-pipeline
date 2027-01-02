# Database Migration Management

Database schema changes in the telemetry pipeline are managed
using Alembic against PostgreSQL and TimescaleDB.

Migrations are maintained independently of application services
and executed through a dedicated Docker container.

## Directory Structure

```text
database/
├── Dockerfile
├── .dockerignore
├── requirements.txt
├── alembic.ini
├── migrations/
│   ├── env.py
│   ├── script.py.mako
│   └── versions/
│       ├── 0001_initial_schema.py
│       ├── 0002_data_retention_policies.py
│       └── 0003_database_permissions.py
├── security/
│   ├── bootstrap_database.sql
│   ├── pg_hba.conf
│   └── provision_roles.sql
├── tests/
│   ├── verify_schema.sql
│   ├── verify_downgrade.sql
│   ├── verify_retention.sql
│   ├── verify_retention_downgrade.sql
│   ├── test_retention_behavior.sql
│   ├── verify_permissions.sql
│   └── verify_permissions_downgrade.sql
└── README.md
```

## Architecture

Database initialization separates administrative provisioning from application schema migrations.

```text
TimescaleDB
     |
     | Database healthy
     v
Administrative provisioning
     |
     | Roles, credentials, extensions,
     | ownership and authentication
     v
 db-migrate
     |
     | Alembic upgrade completed
     |
     +-----------> Consumer
     |
     +-----------> Dashboard
```

Administrative provisioning is executed through `scripts/provision_database.sh`.

The migration container connects using `pipeline_migrator` and assumes `pipeline_owner` before executing Alembic migrations.

The migration service follows a one-shot execution model. An exited migration container with exit code 0 is expected behavior.

The consumer and dashboard depend on successful migration completion during Docker Compose startup.

Fresh installations must complete administrative provisioning before starting application services. Existing installations must follow the reviewed migration procedure in the deployment runbook.

## Configuration

Database connection details are supplied through environment
variables.

| Variable | Description |
|---|---|
| POSTGRES_HOST | Database hostname |
| POSTGRES_PORT | Internal PostgreSQL port |
| POSTGRES_DB | Database name |
| POSTGRES_USER | Database username |
| POSTGRES_PASSWORD | Database password |

The Alembic environment constructs the database connection URL
dynamically using SQLAlchemy.

Database credentials must not be committed to version control.

The migration container connects to TimescaleDB through the
internal Docker network using port 5432, regardless of the
database port exposed on the host.

## Database Security and Least Privilege

Application services use independent PostgreSQL identities rather than shared administrator credentials.

### Role Architecture

| Role | LOGIN | Responsibility |
|---|---|---|
| `pipeline_owner` | Yes — direct authentication blocked | Owns application database objects and retention jobs |
| `pipeline_migrator` | Yes | Assumes the ownership role for migrations |
| `pipeline_ingestion` | No | Consumer permission group |
| `pipeline_consumer` | Yes | Inherits ingestion permissions |
| `pipeline_readonly` | No | Dashboard permission group |
| `pipeline_dashboard` | Yes | Inherits approved read permissions |

The database administrator remains separate from these six roles.

The ownership role requires LOGIN for TimescaleDB background job execution. It has no password, and direct authentication is prohibited through `pg_hba.conf`.

The migrator can explicitly assume the ownership role using `SET ROLE`. Runtime application roles cannot assume the ownership role.

### Application Permission Matrix

| Database object | Consumer | Dashboard |
|---|---|---|
| `telemetry` | SELECT, INSERT | SELECT |
| `device_status` | SELECT, INSERT, UPDATE | SELECT |
| `current_alerts` | SELECT, INSERT, UPDATE, DELETE | SELECT |
| `alert_history` | SELECT, INSERT | SELECT |
| `failures` | INSERT | Restricted column SELECT |
| `alembic_version` | None | None |

Dashboard access to `failures` is restricted to `failure_id`, `received_at` and `resolved`.

Neither runtime application role owns application tables or receives schema creation, role administration or superuser privileges.

The simulator receives no database credentials.

### Administrative Provisioning

The provisioning process is divided into the following components:

- `provision_roles.sql`: creates and configures database roles, memberships and service credentials.
- `bootstrap_database.sql`: initializes extensions, configures schema access and transfers existing application ownership where necessary.
- `pg_hba.conf`: enforces SCRAM-SHA-256 authentication and prohibits direct authentication as ownership and permission-group roles.
- Alembic revision `0003`: manages application table and column permissions.

The provisioning script coordinates these operations and verifies that the database reaches the latest Alembic revision.

### Fresh Installation

From the repository root, create `.env` from `.env.example` and generate independent service passwords.

```bash
cp .env.example .env
chmod 600 .env

for role in MIGRATOR CONSUMER DASHBOARD; do
    name="${role}_DB_PASSWORD"
    sed -i "/^${name}=/d" .env
    printf '%s=%s\n' "$name" "$(openssl rand -hex 32)" >> .env
done

docker compose build

(
    set -euo pipefail
    set -a
    source .env
    set +a

    ./scripts/provision_database.sh
)

docker compose up -d --wait
```

Do not overwrite an existing environment file when upgrading an installation.

### Existing Database Transition

Databases already at Alembic revision `0002` require administrative provisioning before applying revision `0003`.

Provisioning transfers existing application tables and retention job ownership to `pipeline_owner`.

The custom historical cleanup job is recreated when ownership transfer is required. Its job identifier and execution history may change.

Existing application records are retained by the ownership transfer and permission migration.

Follow the deployment runbook for backup, maintenance, verification and recovery procedures.

### Credential Rotation

1. Generate a new password for the affected service.
2. Update the protected environment file.
3. Stop affected application services.
4. Rerun administrative provisioning with the updated credentials.
5. Recreate affected containers.
6. Verify authentication and application functionality.

Editing the environment file alone does not change PostgreSQL role passwords.

Administrator credential rotation is a separate administrative operation.

### Authentication Verification

```bash
(
    set -euo pipefail
    set -a
    source .env
    set +a

    ./scripts/verify_db_authentication.sh
)
```

The authentication tests verify valid service credentials, reject missing or incorrect passwords and confirm that ownership and permission-group roles cannot authenticate directly.

### Authorization Verification

```bash
docker compose exec -T timescaledb \
  sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" psql -X -w \
  -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -v ON_ERROR_STOP=1' \
  < database/tests/verify_permissions.sql
```

The authorization tests verify permitted operations and expected permission failures. Test modifications are rolled back.

See [ADR-008: Database Least Privilege](../docs/adr/008-database-least-privilege.md) for architectural decisions and trade-offs.

## Migration Conventions

Migration revisions are stored in `database/migrations/versions/`.

Use sequential revision identifiers and descriptive filenames.

```text
0001_initial_schema.py
0002_descriptive_migration_name.py
0003_descriptive_migration_name.py
```

Each migration must:

- Define a unique revision identifier.
- Reference its preceding revision through `down_revision`.
- Implement an explicit `upgrade()` function.
- Implement a `downgrade()` function where reversal is possible.
- Document destructive or irreversible operations.
- Pass automated migration integration tests.

Raw SQL may be executed through Alembic's `op.execute()` to
support PostgreSQL and TimescaleDB-specific functionality.

SQLAlchemy ORM models are not required.

Do not modify migrations that have already been applied to
deployed databases. Introduce schema changes through new revisions.

## Creating a Migration

Start the database and build the migration image:

```bash
docker compose up -d --wait timescaledb
docker compose build db-migrate
```

Generate a migration revision using a local Alembic environment:

```bash
cd database

python3.11 -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt

alembic revision --rev-id 0004 -m "descriptive migration name"
```

Implement the required upgrade and downgrade operations in the
generated migration script.

Rebuild the migration image after modifying migration scripts:

```bash
cd ..
docker compose build db-migrate
```

Migration scripts are packaged into the container image at build
time. Changes to local migration files are not automatically
reflected in an existing image.

## Migration Operations

Run the following commands from the repository root.

### Apply Pending Migrations

The following migration commands assume administrative
provisioning has already completed successfully.

For fresh installations or database security transitions,
run `scripts/provision_database.sh` first.

```bash
docker compose run --rm db-migrate alembic upgrade head
```

### Check Current Database Revision

```bash
docker compose run --rm db-migrate alembic current
```

### Check Latest Available Revision

```bash
docker compose run --rm db-migrate alembic heads
```

### Verify Database Is Up to Date

```bash
docker compose run --rm db-migrate alembic current --check-heads
```

### View Migration History

```bash
docker compose run --rm db-migrate alembic history --verbose
```

### Upgrade to a Specific Revision

```bash
docker compose run --rm db-migrate alembic upgrade 0001
```

### Downgrade by One Revision

```bash
docker compose run --rm db-migrate alembic downgrade -1
```

### Downgrade to a Specific Revision

```bash
docker compose run --rm db-migrate alembic downgrade 0001
```

### Downgrade to Base

```bash
docker compose run --rm db-migrate alembic downgrade base
```

WARNING: Downgrading to base removes application tables and
their associated data.

Never execute this operation against a production database
without an explicitly reviewed recovery procedure.

## Revision Tracking

Alembic maintains database revision state in the
`alembic_version` table.

Inspect the revision directly:

```bash
docker compose exec -T timescaledb \
  sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" psql -X -w -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -c "SELECT * FROM alembic_version;"'
```

Alembic uses the current revision to determine which migrations
need to be applied.

Executing `alembic upgrade head` against an up-to-date database
does not reapply completed migrations.

## Adopting Alembic on an Existing Database

This section describes historical adoption of Alembic on
databases without revision tracking. It is not the Task 014b
upgrade procedure for databases already at revision 0002.

The legacy stamping procedure requires a separately reviewed
ownership and administrative provisioning plan under the new
database security architecture.

Databases initialized using the legacy SQL initialization script
may already contain the application schema without Alembic
revision tracking.

Running the initial migration directly against such a database
may fail because database objects already exist.

The adoption procedure is:

1. Stop application services that access the database.
2. Create and verify a database backup.
3. Inspect the existing database schema.
4. Verify that the schema matches revision 0001, including column
   definitions, constraints, indexes, extensions and hypertables.
5. Stamp the database with revision 0001.
6. Apply subsequent pending migrations.
7. Verify the database revision and application functionality.

Stamp the verified database:

```bash
docker compose run --rm db-migrate alembic stamp 0001
```

Apply pending migrations:

```bash
docker compose run --rm db-migrate alembic upgrade head
```

The stamp command updates Alembic revision tracking without
executing the corresponding migration operations.

Never stamp a database solely to bypass migration errors.

The schema verification script provides basic object existence
checks but is not sufficient by itself to establish complete
schema equivalence.

## Data Retention

Database retention is managed through Alembic revision `0002`.

### Retention Configuration

| Table | Retention Period | Cleanup Mechanism |
|---|---|---|
| `telemetry` | 7 days | Native TimescaleDB retention |
| `alert_history` | 30 days | Batched row deletion |
| `failures` | 7 days | Batched row deletion |
| `device_status` | No age-based retention | Current operational state |
| `current_alerts` | No age-based retention | Current alert state |

The telemetry hypertable uses a one-day chunk interval.

The native retention policy executes daily and removes entire expired chunks rather than individual rows.

The `public.cleanup_historical_data` procedure executes every 15 minutes through a TimescaleDB background job.

Each execution deletes up to 5,000 expired records per historical table, processing the oldest eligible records first.

The nominal maximum deletion capacity is 480,000 records per table per day.

Expired failure records are removed regardless of their resolution status.

### Inspect Retention Jobs

Connect to the database:

```bash
docker compose exec timescaledb \
  sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" psql -X -w \
  -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Inspect configured retention jobs:

```sql
SELECT
    job_id,
    proc_name,
    schedule_interval,
    scheduled,
    config
FROM timescaledb_information.jobs
WHERE proc_name IN (
    'cleanup_historical_data',
    'policy_retention'
);
```

Inspect job execution statistics:

```sql
SELECT
    job_id,
    last_run_status,
    last_successful_finish,
    total_runs,
    total_successes,
    total_failures,
    next_start
FROM timescaledb_information.job_stats
WHERE job_id IN (
    SELECT job_id
    FROM timescaledb_information.jobs
    WHERE proc_name IN (
        'cleanup_historical_data',
        'policy_retention'
    )
);
```

Inspect the telemetry chunk interval:

```sql
SELECT hypertable_name, time_interval
FROM timescaledb_information.dimensions
WHERE hypertable_name = 'telemetry';
```

Job identifiers are assigned dynamically by TimescaleDB and must not be hardcoded.

### Retention Limitations

- Retention policies do not enforce a strict disk-space limit.
- Chunk-based deletion may retain records beyond the configured retention period.
- Existing chunks are not resized when the chunk interval changes.
- Historical cleanup backlog may grow if ingestion exceeds deletion capacity.
- Downgrading revision `0002` removes retention configuration but does not recover deleted records.

See [ADR-005: Data Retention Strategy](../docs/adr/005-data-retention-strategy.md) for architectural decisions and trade-offs.


## Integration Testing

Migration integration tests execute against a real, isolated
TimescaleDB instance.

The tests validate:

- Initial schema creation.
- Database revision tracking.
- Required tables and extensions.
- TimescaleDB hypertable creation.
- Required indexes and constraints.
- Repeat migration execution.
- Downgrade to base.
- Application schema removal.
- Successful re-upgrade and schema restoration.
- Native telemetry retention configuration.
- Historical cleanup procedure and scheduling.
- Retention index creation.
- Expired-record deletion and recent-record preservation.
- Maximum cleanup batch-size enforcement.
- Retention downgrade from revision 0002 to 0001.
- Baseline schema preservation after retention downgrade.
- Retention configuration restoration after re-upgrade.

### Local Integration Testing

**Warning:** Migration lifecycle tests perform destructive database operations. Run them only against an isolated, disposable database.

The `migration-integration` job in `.github/workflows/docker.yml` is the authoritative reference for the complete migration test lifecycle.

The test environment must have independent database volumes, service credentials and non-conflicting container names and ports.

The integration test lifecycle covers:

1. Generate independent test credentials.
2. Build the database and migration images.
3. Execute administrative provisioning and upgrade to head.
4. Verify schema, retention, authentication and authorization.
5. Test retention behavior and cleanup batch limits.
6. Repeat provisioning and verify authentication.
7. Downgrade to revision `0002` and verify permission removal.
8. Downgrade to revision `0001` and verify retention removal.
9. Downgrade to base and verify schema removal.
10. Reapply migrations and verify restored permissions and retention.
11. Recreate a legacy administrator-owned database at revision `0002`.
12. Execute the security transition and verify ownership, representative data preservation, authentication, authorization and retention.

The disposable test database is removed after verification.

Never execute volume deletion or destructive migration lifecycle tests against the deployed database.

## Continuous Integration

The migration integration tests are implemented as a dedicated
job in `.github/workflows/docker.yml`.

The `migration-integration` job executes the migration lifecycle
described above, collects diagnostic logs on failure and removes
disposable test resources after execution.

Migration scripts are also validated through Ruff linting and
formatting checks.

The migration container image undergoes blocking Trivy scans
for fixable HIGH and CRITICAL vulnerabilities.

## Production Deployment

Production Docker Compose consumes prebuilt container images
rather than building images from source.

The migration image is configured through the
`DB_MIGRATE_IMAGE` environment variable.

Validate the production configuration:

```bash
docker compose --env-file .env.prod \
  -f compose.prod.yml config --quiet
```

(
    set -euo pipefail
    set -a
    source .env.prod
    set +a

    sudo --preserve-env=MIGRATOR_DB_PASSWORD,CONSUMER_DB_PASSWORD,DASHBOARD_DB_PASSWORD \
        bash scripts/provision_database.sh \
        --env-file .env.prod \
        -f compose.prod.yml
)

Start the production stack using available prebuilt images:

```bash
docker compose --env-file .env.prod \
  -f compose.prod.yml up -d --no-build
```

Inspect migration execution:

```bash
docker compose --env-file .env.prod \
  -f compose.prod.yml logs db-migrate
```

Inspect container status:

```bash
docker compose --env-file .env.prod \
  -f compose.prod.yml ps -a
```

Verify the deployed database revision:

```bash
docker compose --env-file .env.prod \
  -f compose.prod.yml run --rm \
  db-migrate alembic current --check-heads
```

For subsequent production deployments:

- Review pending migrations for destructive operations.
- Create and verify database backups.
- Assess compatibility with existing application versions.
- Stop affected application services when required.
- Execute and verify migrations before starting updated services.
- Validate application functionality after deployment.

Docker Compose startup dependencies do not automatically stop
already-running application services when a subsequent migration
fails.

Automated production deployment orchestration will be documented
separately when the CD pipeline is implemented.

## Rollback Strategy

Downgrading revision 0003 removes application permission grants.
It does not reverse administrative role creation, credential
changes, ownership transfers or PostgreSQL authentication policy.

Application image rollback alone is therefore insufficient to
reverse the complete database security transition.

Database rollback and application rollback must be considered
together.

Before downgrading a production database:

- Identify the currently deployed database revision.
- Review the target migration's downgrade operations.
- Determine whether the downgrade is destructive.
- Verify compatibility with the previous application version.
- Ensure a recoverable database backup is available.
- Stop affected application services where necessary.

A compatible migration image containing the relevant revision
history must be used to execute the downgrade.

Downgrade operations provide schema reversibility but do not
guarantee recovery of deleted or transformed data.

For irreversible migrations, a reviewed forward-fix migration
or database backup restoration may be required.

Never remove production database volumes as a routine rollback
or migration strategy.

## Troubleshooting

| Issue | Possible Cause |
|---|---|
| Database connection refused | Database unavailable or incorrect host or port |
| Authentication failure | Incorrect database credentials |
| Relation already exists | Legacy schema or inconsistent revision state |
| Revision not found | Migration image missing required revision history |
| Migration container exits with code 0 | Expected successful one-shot execution |
| Migration container exits with non-zero code | Migration execution failure |
| Consumer or dashboard fails to start | Migration or another startup dependency failed |
| Schema assertion fails | Missing or inconsistent database objects |

Inspect migration logs:

```bash
docker compose logs db-migrate
```

Inspect database logs:

```bash
docker compose logs timescaledb
```

Inspect revision state:

```bash
docker compose run --rm db-migrate alembic current
docker compose run --rm db-migrate alembic heads
docker compose run --rm db-migrate alembic history
```

Investigate the underlying failure before retrying migrations
or modifying revision tracking.

## Current Limitations

- Schema assertions verify object existence and selected constraints rather than complete schema definitions.
- Legacy migration testing verifies representative data preservation rather than every existing record.
- Migration reversibility depends on individual downgrade implementations.
- Administrative provisioning and authentication changes are not reversed automatically by Alembic.
- Credential rotation requires coordinated provisioning and service recreation.
- Authentication policy recovery has not yet been exercised through an intentional failure test.
- CI runners independently build migration and database images.
- Retention behavior tests require an isolated, disposable database.
- Sustained storage growth under production workloads requires further measurement.
- Retention configuration does not guarantee a strict storage limit.
- Least-privilege permissions do not prevent expensive permitted queries or application-level denial of service.
- Production validation of the database security transition remains pending.

## References

- [ADR-004: Database Migration Management](../docs/adr/004-database-migration-management.md)
- [Alembic Documentation](https://alembic.sqlalchemy.org/)
- [TimescaleDB Documentation](https://docs.timescale.com/)
- [Docker Compose Startup Order](https://docs.docker.com/compose/how-tos/startup-order/)
- [Pull Request #9](https://github.com/krishrajpal03/telemetry-pipeline/pull/9)
- [ADR-005: Data Retention Strategy](../docs/adr/005-data-retention-strategy.md)