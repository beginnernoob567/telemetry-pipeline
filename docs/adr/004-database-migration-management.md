# ADR-004: Database Migration Management

- **Date:** 2026-12-27
- **Status:** Proposed
- **Author:** Krish

## Context

The telemetry pipeline initially relied on SQL initialization
scripts mounted into the TimescaleDB container to create database
tables, indexes, constraints and extensions.

These initialization scripts execute only when the database is
initialized with an empty data directory. Changes to these scripts
are not automatically applied to existing databases backed by
persistent Docker volumes.

Upcoming database changes, including data retention policies,
additional indexes and scheduled cleanup jobs, require a reliable
mechanism for managing incremental schema changes without
recreating the database or losing existing data.

A decision is required to manage database schema evolution
consistently across development, CI and production environments.

## Decision Drivers

- Maintain version-controlled database schema changes.
- Support incremental migrations against existing databases.
- Provide explicit upgrade and downgrade mechanisms.
- Maintain compatibility with PostgreSQL and TimescaleDB.
- Ensure consistent database schemas across environments.
- Prevent application startup when database migrations fail.
- Validate database migrations automatically through CI.
- Minimize licensing costs and operational complexity.
- Remain within the project's current scope and resource
  constraints.

## Considered Options

### Option 1: Continue using Docker initialization scripts

**Advantages:**

- Simple implementation with no additional dependencies.
- Supported by the existing database container.
- Suitable for initializing fresh databases.

**Disadvantages:**

- Scripts execute only during initial database initialization.
- Existing databases do not receive incremental schema changes.
- No database schema revision tracking.
- No standardized downgrade mechanism.
- Manual schema changes can introduce inconsistencies between
  environments.

### Option 2: Adopt Flyway

**Advantages:**

- Dedicated database migration management tool.
- Supports version-controlled SQL migrations.
- Provides migration history and checksum validation.
- Supports PostgreSQL databases.
- Independent of application programming languages.

**Disadvantages:**

- Flyway's built-in undo migration capability requires a paid
  edition.
- Introduces an additional tool into the existing Python-based
  technology stack.
- Additional dependency and configuration maintenance.

### Option 3: Adopt Alembic

**Advantages:**

- Open-source database migration management tool.
- Supports explicit upgrade and downgrade operations without
  additional licensing costs.
- Integrates with the existing Python and SQLAlchemy ecosystem.
- Supports raw SQL execution for TimescaleDB-specific operations.
- Provides database revision tracking.
- Can be packaged as an independent migration container.
- Supports automated migration lifecycle testing.

**Disadvantages:**

- Requires maintaining Python-based migration scripts.
- Introduces an additional container image and dependencies.
- Downgrade operations must be explicitly implemented.
- Incorrectly implemented migrations can cause data loss.
- Requires developers to understand database migration
  conventions.

## Decision

Option 3 has been selected.

Alembic will be used to manage database schema changes through
version-controlled migration scripts.

Database migrations will be maintained independently of the
application services within the database directory.

Raw SQL statements will be used where necessary to support
PostgreSQL and TimescaleDB-specific database operations.
SQLAlchemy ORM models are not required for migration management.

The existing database initialization script will be replaced
with an initial Alembic migration representing the existing
database schema.

A dedicated database migration container will execute migrations
against the TimescaleDB instance.

Both development and production Docker Compose configurations
will include the migration service.

The migration service will:

- Wait for TimescaleDB to become healthy.
- Execute all pending migrations up to the latest revision.
- Exit successfully after migration completion.
- Prevent dependent application services from starting during
  Compose startup if migration execution fails.

The consumer and dashboard services will depend on successful
migration completion before startup.

Database credentials will be supplied through environment
variables rather than hardcoded into migration configuration.

The migration container will run as a non-root operating system
user and undergo blocking Trivy vulnerability scans consistent
with the project's container vulnerability management policy.

A dedicated migration integration testing job will validate
database migrations against an isolated TimescaleDB instance
during CI.

The integration tests will validate:

- Initial database migration.
- Alembic revision tracking.
- Required database tables and extensions.
- TimescaleDB hypertable creation.
- Required indexes and constraints.
- Repeat migration execution.
- Downgrade to the base revision.
- Database schema removal following downgrade.
- Successful re-upgrade and schema restoration.

This approach provides controlled database schema evolution
while maintaining consistency with the existing technology
stack and deployment architecture.

## Consequences

### Positive

- Database schema changes are version-controlled and auditable.
- Existing databases can receive incremental schema updates
  without requiring volume recreation.
- Consistent migration execution across development, CI and
  production environments.
- Explicit database revision tracking.
- Improved visibility into database migration failures.
- Dependent application services are gated on successful
  migration completion during Compose startup.
- Automated validation of migration compatibility with
  TimescaleDB.
- Independent migration image build and vulnerability scanning.
- Reduced dependency on manual database administration.
- Improved extensibility for future database changes.

### Negative

- Additional container image and Python dependencies must
  be maintained.
- Database migrations introduce an additional deployment step.
- Developers must maintain explicit upgrade and downgrade
  implementations.
- Destructive migrations may cause irreversible data loss.
- Separate CI runners introduce duplicate database and
  migration image builds.
- Database migration failures may delay application deployment.
- Successful migration tests against an empty database do not
  guarantee compatibility with existing production data.
- Schema existence assertions do not guarantee complete schema
  correctness or application compatibility.

## Mitigation and Follow-up

- Maintain database migrations within version control.
- Avoid modifying migration revisions that have already been
  applied to deployed databases.
- Introduce subsequent schema changes through new migration
  revisions.
- Validate upgrades and downgrades through automated integration
  tests before merging changes.
- Review migration scripts for destructive operations before
  production deployments.
- Back up persistent databases before applying potentially
  destructive migrations.
- Verify existing database schemas before adopting Alembic
  revision tracking through the stamp command.
- Never use database volume recreation as a routine production
  migration strategy.
- Maintain operational documentation for migration execution,
  troubleshooting and rollback procedures.
- Extend migration integration tests as new database
  functionality is introduced.
- Introduce representative seeded-data migration tests when
  data preservation requirements increase.
- Reassess database migration permissions and credential
  isolation as production security requirements evolve.

Database downgrade support provides schema reversibility where
explicitly implemented. It does not guarantee recovery of
deleted or transformed data and is not a replacement for
database backups.

Docker Compose startup dependencies provide initial startup
ordering but do not automatically stop already-running
application services during subsequent migration failures.
Production deployment procedures must account for this
behavior.

## References

- [Pull Request #9](https://github.com/beginnernoob567/telemetry-pipeline/pull/9)
- [Alembic Documentation](https://alembic.sqlalchemy.org/)
- [SQLAlchemy Documentation](https://docs.sqlalchemy.org/)
- [TimescaleDB Documentation](https://docs.timescale.com/)
- [Docker Compose Startup Order](https://docs.docker.com/compose/how-tos/startup-order/)
- [ADR-003: Container Vulnerability Management](003-container-vulnerability-management.md)