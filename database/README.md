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
│       └── 0002_data_retention_policies.py
├── tests/
│   ├── verify_schema.sql
│   ├── verify_downgrade.sql
│   ├── verify_retention.sql
│   ├── verify_retention_downgrade.sql
│   └── test_retention_behavior.sql
└── README.md
```

## Architecture

The database migration service follows a one-shot execution model.

```text
TimescaleDB
     |
     | Database healthy
     v
 db-migrate
     |
     | Migration completed successfully
     |
     +-----------> Consumer
     |
     +-----------> Dashboard
```

The migration container executes `alembic upgrade head` and exits
after completion.

The consumer and dashboard depend on successful migration
completion during Docker Compose startup.

An exited migration container with exit code 0 is expected
behavior.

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

alembic revision --rev-id 0003 -m "descriptive migration name"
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
  sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -c "SELECT * FROM alembic_version;"'
```

Alembic uses the current revision to determine which migrations
need to be applied.

Executing `alembic upgrade head` against an up-to-date database
does not reapply completed migrations.

## Adopting Alembic on an Existing Database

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
  sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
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

**Warning:** These tests perform destructive database operations. Run them only against an isolated, disposable test database.

Stop any existing stack that could conflict with the test environment through fixed container names or published ports.

Build and start the disposable test environment:

```bash
docker compose -p migration-test build timescaledb db-migrate

docker compose -p migration-test up -d --wait timescaledb
```

Apply migrations:

```bash
docker compose -p migration-test run --rm \
  db-migrate alembic upgrade head
```

Verify the database revision:

```bash
docker compose -p migration-test run --rm \
  db-migrate alembic current --check-heads
```

Verify the database schema:

```bash
docker compose -p migration-test exec -T timescaledb \
  sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -v ON_ERROR_STOP=1' \
  < database/tests/verify_schema.sql
```

Verify retention configuration:

```bash
docker compose -p migration-test exec -T timescaledb \
  sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -v ON_ERROR_STOP=1' \
  < database/tests/verify_retention.sql
```

Test retention behavior:

```bash
docker compose -p migration-test exec -T timescaledb \
  sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -v ON_ERROR_STOP=1' \
  < database/tests/test_retention_behavior.sql
```

Verify repeat migration execution:

```bash
docker compose -p migration-test run --rm \
  db-migrate alembic upgrade head
```

Downgrade the retention migration:

```bash
docker compose -p migration-test run --rm \
  db-migrate alembic downgrade 0001
```

Verify retention configuration removal:

```bash
docker compose -p migration-test exec -T timescaledb \
  sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -v ON_ERROR_STOP=1' \
  < database/tests/verify_retention_downgrade.sql
```

Verify baseline schema preservation:

```bash
docker compose -p migration-test exec -T timescaledb \
  sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -v ON_ERROR_STOP=1' \
  < database/tests/verify_schema.sql
```

Downgrade the disposable database to base:

```bash
docker compose -p migration-test run --rm \
  db-migrate alembic downgrade base
```

Verify the downgrade state:

```bash
docker compose -p migration-test exec -T timescaledb \
  sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -v ON_ERROR_STOP=1' \
  < database/tests/verify_downgrade.sql
```

Reapply migrations:

```bash
docker compose -p migration-test run --rm \
  db-migrate alembic upgrade head
```

Verify the restored database revision:

```bash
docker compose -p migration-test run --rm \
  db-migrate alembic current --check-heads
```

Verify the restored schema and retention configuration:

```bash
docker compose -p migration-test exec -T timescaledb \
  sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -v ON_ERROR_STOP=1' \
  < database/tests/verify_schema.sql

docker compose -p migration-test exec -T timescaledb \
  sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -v ON_ERROR_STOP=1' \
  < database/tests/verify_retention.sql
```

Remove the disposable test environment:

```bash
docker compose -p migration-test down -v
```

The `-v` flag removes associated database volumes. Use it only against the disposable test project.


## Continuous Integration

The migration integration tests are implemented as a dedicated
job in `.github/workflows/docker.yml`.

The `migration-integration` job:

1. Builds the TimescaleDB and migration images.
2. Starts an isolated database instance.
3. Applies migrations and verifies the database revision and schema.
4. Verifies retention configuration.
5. Tests retention behavior and batch-size enforcement.
6. Verifies repeat migration execution.
7. Downgrades to revision 0001 and verifies retention removal.
8. Verifies baseline schema preservation.
9. Downgrades to base and validates schema removal.
10. Reapplies migrations and verifies schema and retention restoration.
11. Collects diagnostic logs on failure.
12. Removes test containers, networks and volumes.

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

- Integration tests use an initially empty database.
- Data preservation during upgrades is not explicitly tested.
- Schema assertions verify object existence and selected
  constraint types rather than complete schema definitions.
- Migration reversibility depends on individual downgrade
  implementations.
- Database credentials are currently shared with the existing
  database configuration.
- CI runners independently build migration and database images.
- Retention behavior tests require an isolated, disposable database.
- Sustained storage growth under production workloads has not yet
  been measured.
- Retention configuration does not guarantee a strict storage limit.

## References

- [ADR-004: Database Migration Management](../docs/adr/004-database-migration-management.md)
- [Alembic Documentation](https://alembic.sqlalchemy.org/)
- [TimescaleDB Documentation](https://docs.timescale.com/)
- [Docker Compose Startup Order](https://docs.docker.com/compose/how-tos/startup-order/)
- [Pull Request #9](https://github.com/beginnernoob567/telemetry-pipeline/pull/9)
- [ADR-005: Data Retention Strategy](../docs/adr/005-data-retention-strategy.md)