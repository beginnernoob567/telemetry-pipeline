# ADR-005: Data Retention and Storage Management Strategy

**Status:** Proposed  
**Date:** 2026-12-27  
**Author:** Krish

## Context

The telemetry pipeline continuously generates, transports, processes and stores device telemetry. Without retention policies, both Redpanda and TimescaleDB would accumulate data indefinitely, increasing storage consumption and operational costs.

The production deployment is planned for a resource-constrained AWS EC2 instance with 30 GiB of gp3 EBS storage.

A retention strategy is required to balance historical data availability, message replay capabilities, database performance and infrastructure costs.

## Decision Drivers

- Prevent uncontrolled historical data accumulation.
- Preserve sufficient telemetry history for dashboard analysis.
- Maintain a reasonable message replay and consumer recovery window.
- Minimize database cleanup overhead.
- Automate retention configuration through version-controlled migrations.
- Support repeatable deployments and automated validation.
- Reduce unnecessary ingestion load in production.

## Considered Options

### Option 1: No automated retention

Retain all telemetry, alerts, failures and broker messages indefinitely.

**Advantages:**
- Complete historical data availability.
- Minimal implementation complexity.

**Disadvantages:**
- Unbounded storage growth.
- Increasing infrastructure costs.
- Risk of disk exhaustion and service disruption.

### Option 2: Scheduled row-level deletion for all database tables

Use scheduled SQL DELETE operations to remove expired records.

**Advantages:**
- Consistent cleanup mechanism across tables.
- Fine-grained control over individual records.

**Disadvantages:**
- Expensive for high-volume telemetry.
- Additional WAL generation and index maintenance.
- Dead tuples requiring vacuuming.
- Potentially large cleanup transactions.

### Option 3: Native hypertable retention with batched historical cleanup

Use TimescaleDB's native chunk-based retention for telemetry, scheduled batched deletion for regular historical tables and topic-level retention in Redpanda.

**Advantages:**
- Efficient removal of expired telemetry chunks.
- Bounded row deletion per cleanup execution.
- Independent retention periods based on data responsibilities.
- Native database scheduling without an additional application service.

**Disadvantages:**
- Multiple retention mechanisms to maintain.
- Chunk-based deletion does not provide exact row-level expiration.
- Batched cleanup can accumulate a backlog if ingestion exceeds deletion capacity.

## Decision

Adopt Option 3.

### Database retention configuration

| Table | Retention | Mechanism |
|---|---|---|
| telemetry | 7 days | Native TimescaleDB retention policy |
| alert_history | 30 days | Scheduled batched deletion |
| failures | 7 days | Scheduled batched deletion |
| device_status | No age-based retention | Current operational state |
| current_alerts | No age-based retention | Current alert state |

The telemetry hypertable chunk interval is reduced from seven days to one day to improve retention granularity.

The native retention policy executes daily and removes chunks whose complete time range falls outside the retention window.

### Historical cleanup

A custom PostgreSQL procedure, `public.cleanup_historical_data`, is registered as a TimescaleDB background job.

The procedure:

- Executes every 15 minutes.
- Deletes a maximum of 5,000 expired records per historical table per execution.
- Processes the oldest eligible records first.
- Uses timestamp indexes to support efficient record selection.
- Deletes expired failure records regardless of their resolution status.

The nominal maximum deletion capacity is:

```text
Executions per day = 24 × 60 / 15 = 96

Maximum deletions per table per day
= 96 × 5,000
= 480,000 records
```

Actual deletion capacity depends on successful job execution and database performance.

### Redpanda retention

Configure the following topics with a retention period of 24 hours:

- `telemetry.cooling-units`
- `telemetry.pump-motors`
- `telemetry.failures`

Topic configuration:

```text
retention.ms = 86400000
cleanup.policy = delete
```

Retention configuration is applied through the topic initialization service in both development and production Compose environments.

Redpanda provides temporary message buffering and replay capabilities, while TimescaleDB provides historical storage for dashboard queries.

### Production ingestion frequency

Increase the production simulator tick interval from 200 milliseconds to 1,000 milliseconds.

Development retains the existing 200-millisecond interval.

This reduces the nominal tick frequency by 80%, although actual ingestion throughput and resource consumption depend on simulator behavior and workload.

### Migration management

Implement database retention configuration through Alembic revision `0002`.

The migration manages:

- Historical cleanup indexes.
- Custom cleanup procedure.
- Scheduled cleanup job.
- Telemetry chunk interval.
- Native telemetry retention policy.

Downgrade removes the retention-related objects and restores the original seven-day chunk interval.

Job identifiers are discovered dynamically rather than hardcoded.

Downgrading the migration does not recover previously deleted data.

## Consequences

### Positive

- Automated historical data cleanup.
- Reduced risk of uncontrolled storage accumulation.
- More predictable telemetry retention granularity.
- Efficient chunk-based deletion for high-volume telemetry.
- No additional cleanup container or external scheduler.
- Version-controlled and repeatable retention configuration.
- Automated migration lifecycle and retention behavior tests.

### Negative

- Historical data becomes unavailable after expiration.
- Consumer outages exceeding the available Redpanda retention window may result in unprocessed message loss.
- Expired unresolved failure records are also deleted.
- Cleanup backlog may grow if historical ingestion exceeds deletion capacity.
- Smaller chunks increase the number of chunks managed by TimescaleDB.
- Regular table deletion still requires PostgreSQL vacuum maintenance.

## Mitigation and Follow-up

- Monitor disk utilization and database growth after deployment.
- Monitor retention job execution status and failures.
- Monitor consumer lag and message processing health.
- Adjust cleanup batch size or execution frequency if expired-record backlog grows.
- Reassess retention periods if storage consumption or operational requirements change.
- Consider archival and backup strategies if longer historical recovery becomes necessary.

Retention policies are time-based and do not enforce a strict disk-space limit.

Changing the chunk interval affects newly created chunks and does not repartition existing chunks.

Redpanda retention is segment-based, and physical deletion may occur after the configured retention period.

## Validation

Local development validation completed:

- Migration upgrade, downgrade and re-upgrade.
- Retention configuration assertions.
- Historical cleanup execution.
- Maximum batch-size enforcement.
- Preservation of non-expired records.
- Native telemetry chunk deletion.
- Baseline schema preservation after retention downgrade.

Local production Compose validation completed:

- Successful migration from revision `0001` to `0002`.
- Successful initialization of all services.
- Database retention configuration verification.
- Redpanda topic retention configuration verification.
- Production simulator tick interval verification.
- Continuous telemetry ingestion for both device types.
- Dashboard availability.

Observed production smoke-test throughput was approximately 48 telemetry readings per second.

A single resource utilization snapshot showed approximately 672 MiB of combined container memory consumption and 60% of one CPU core.

These observations are preliminary and do not establish sustained resource consumption or storage growth.

Automated retention tests have been integrated into the migration integration CI job. GitHub Actions execution remains pending.

## References

- https://docs.timescale.com/use-timescale/latest/data-retention/
- https://docs.timescale.com/use-timescale/latest/jobs/
- https://docs.redpanda.com/
- https://alembic.sqlalchemy.org/
- ADR-004: Database Migration Management

## Deployment observation — 2026-12-29

During the initial EC2 deployment, the intended 1,000 ms production
interval was ineffective because the simulator hardcoded a 200 ms interval. A short EC2 sample measured ~49.2 rows/s and ~709 bytes/row including indexes, extrapolating to ~2.8 GiB/day or ~19.7 GiB in seven days, excluding other growth. With 30 GiB EBS and ~8 GiB already used, capacity is tight. Retention expiry has not been observed over a full window. Monitor daily initially and prioritize simulator configuration and storage optimization (Tasks 016/017). See [accepted risks](../deployment/accepted-risks.md).

### Simulator configuration follow-up — 2026-12-31

The simulator now reads and validates `BASE_TICK_MS` and `JITTER_MS`
from environment variables. The production template specifies 500 ms
and 30 ms respectively.

Based on the initial ingestion sample, the revised interval is expected
to reduce ingestion to approximately 19.7 rows/s and telemetry storage
growth to approximately 1.12 GiB/day, assuming proportional scaling.

These estimates exclude WAL, broker storage and other filesystem growth.
Post-deployment measurements are required to validate the improvement.
Existing retention policies remain unchanged.
