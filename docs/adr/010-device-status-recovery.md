# ADR 010 — Separate device connectivity from health management

- Status: Accepted; production deployment pending
- Date: 2027-01-02
- Task: 015a

## Context

Devices could remain disconnected despite continuously
sending valid telemetry.

The consumer updated last_seen without restoring connectivity.
Alert management also modified last_seen, meaning an alert
resolution could artificially refresh a device heartbeat.

Additional issues included timestamp regression, accumulated
rather than consecutive clean readings, and alert cooldown
suppressing current operational state.

## Decision

Retain the existing database schema and separate connectivity
updates from device health updates.

### Connectivity

- last_seen represents the latest accepted telemetry event time.
- Older and equal-timestamp readings cannot advance live state.
- Historical readings remain eligible for telemetry storage.
- Fresh telemetry restores disconnected devices.
- Recovery considers existing active alerts.
- since changes when device status changes.
- The watchdog remains responsible for detecting silent devices.

### Health management

- Health updates do not modify last_seen.
- Health updates cannot reconnect disconnected devices.
- Anomalous readings reset the clean streak.
- Three consecutive clean readings are required for resolution.
- Alert cooldown suppresses repeated historical records, not
  current alert state or unhealthy status.

### Database implementation

Use conditional PostgreSQL updates to prevent timestamp
regression and inappropriate connectivity transitions.

Explicitly cast SQL parameters where necessary to avoid
ambiguous prepared-statement parameter types.

Retain the restricted pipeline_consumer database role.
No schema migration or privilege expansion is required.

## Alternatives considered

### Separate connectivity and health database columns

This would provide a clearer long-term state model but require
schema migrations and additional dashboard changes.

Deferred to avoid expanding the public-launch scope.

### Use processing time as last_seen

This would make historical Kafka backlog appear to represent
live device connectivity.

Rejected in favour of telemetry event-time freshness.

## Validation

- 57 consumer unit tests passed.
- Consumer coverage increased from 80% to 82%.
- 29 real database integration checks passed.
- Integration tests used restricted consumer credentials.
- Synthetic test records were rolled back.
- Before the fix, only 2 of 10 devices recovered after a
  controlled simulator outage.
- After the fix, all 10 devices recovered.
- Maximum telemetry age after recovery was 2.22 seconds.
- Observed Kafka lag decreased from 8878 to 1.
- Consumer restart count was zero after successful recreation.
- No OOM termination was reported.
- Dashboard HTTP health check passed.

## Integration blocker encountered

Mocked unit tests passed, but PostgreSQL rejected the new
heartbeat query because parameter $1 had conflicting text
and varchar type inference.

Explicit parameter casts resolved the failure.

The consumer was stopped, corrected and rebuilt. Real
database integration checks were required to pass before
recreating the consumer.

This demonstrates the importance of validating SQL against
an actual database rather than relying only on mocks.

## Consequences and limitations

- Historical readings are excluded from live anomaly analysis.
- Equal-timestamp readings do not advance live state.
- Current alerts are updated even during history cooldown,
  potentially increasing database write activity.
- Clean streak state remains in consumer memory.
- Clean streaks are not explicitly reset across connectivity
  outages.
- Future-dated telemetry handling remains unresolved.
- Kafka partial-write and replay guarantees remain unresolved.
- Sequential integration tests do not prove concurrent
  transaction race safety.
- Local resource measurements are not production load tests.

Production verification remains required during the combined
public-launch deployment.
