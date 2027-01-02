# ADR-008: Database Least Privilege

- **Status:** Proposed — implementation complete locally; CI and production validation pending.
- **Date:** 2027-01-02
- **Author:** Krish

## Context

The original deployment shared PostgreSQL administrator credentials between database migrations, the telemetry consumer and the dashboard. Application services also received shared environment configuration containing credentials they did not require.

A compromised application could therefore perform database operations beyond its intended responsibilities.

## Decision Drivers

- Principle of least privilege.
- Separation of administrative and application responsibilities.
- Reduced credential exposure.
- Repeatable database provisioning.
- Compatibility with existing Alembic migrations and TimescaleDB retention jobs.
- Low operational complexity and cost.

## Considered Options

- Shared administrator credentials: simple configuration but excessive privileges and a large compromise impact.
- Independent restricted application roles: explicit permission boundaries and separate credentials with manageable operational overhead.
- External secrets management and dynamic credentials: stronger credential lifecycle capabilities but additional infrastructure and complexity.

## Decision

Use independent PostgreSQL login roles and permission-group roles.

| Role | Responsibility |
|---|---|
| `pipeline_owner` | Own application database objects and scheduled retention jobs |
| `pipeline_migrator` | Assume the ownership role to execute Alembic migrations |
| `pipeline_ingestion` | Define consumer database permissions |
| `pipeline_consumer` | Authenticate the consumer and inherit ingestion permissions |
| `pipeline_readonly` | Define approved dashboard read permissions |
| `pipeline_dashboard` | Authenticate the dashboard and inherit read-only permissions |

The PostgreSQL administrator remains separate from application services.

The ownership role requires the LOGIN attribute for TimescaleDB background job execution. Direct authentication as this role is prohibited through PostgreSQL authentication rules, and no password is assigned.

Administrative provisioning creates roles, configures credentials, initializes required extensions and transfers existing application ownership where necessary.

Alembic revision `0003` manages application permissions. Previously applied migrations remain unchanged.

Docker Compose explicitly supplies only the configuration required by each service. The simulator receives no database credentials.

PostgreSQL connections require SCRAM-SHA-256 authentication. Dashboard access to raw failure payloads and internal error reasons is prohibited at the database permission layer.

## Consequences

- Application compromise has a smaller database privilege boundary.
- Credentials can be managed independently.
- Database initialization requires an administrative provisioning step before application startup.
- Credential rotation requires coordination with application container recreation.
- Existing installations require ownership and authentication configuration changes.
- The dashboard remains capable of executing permitted read operations; least privilege does not prevent expensive queries or denial of service.

## Validation

Local validation includes:

- 27 automated database authorization checks.
- 10 automated database authentication checks.
- Repeat provisioning without duplicate roles or retention jobs.
- Application ingestion and dashboard smoke tests.
- 127 passing application unit tests with all coverage thresholds satisfied.

CI includes fresh provisioning, migration downgrade and re-upgrade, and legacy database transition tests. Successful CI execution and production verification are pending.

## Follow-up

Complete dashboard query hardening, ingress controls, operational monitoring and backup recovery validation in subsequent tasks.

Keep anonymous dashboard access disabled until the remaining public exposure controls are verified.

## References

- [Database documentation](../../database/README.md)
- [Deployment runbook](../deployment/aws-ec2-runbook.md)
- [Accepted risks](../deployment/accepted-risks.md)
- [Database migration management](004-database-migration-management.md)
- [Data retention strategy](005-data-retention-strategy.md)