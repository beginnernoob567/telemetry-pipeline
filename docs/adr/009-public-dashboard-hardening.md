# ADR 009 — Public dashboard and ingress hardening

**Status:** Accepted for implementation; production verification pending
**Date:** 2027-01-02
**Related task:** Task 014c

## Context

The telemetry dashboard was initially protected by HTTP Basic
Authentication. Making it publicly accessible introduces additional
risks, including excessive database queries, resource exhaustion,
unsafe rendering and disclosure of internal diagnostic information.

Database least privilege was implemented separately in ADR 008.

## Decision

### Database access

- Explicitly close database connections after each query.
- Use a three-second connection timeout.
- Enforce a five-second statement timeout.
- Enforce a two-second lock timeout.
- Distinguish database failures from legitimate empty results.
- Log database errors internally and display generic public errors.

### Query caching and bounds

Cache successful query results using Streamlit's shared data cache.

| Setting | Limit |
|---|---|
| Cache TTL | 10 seconds |
| Cache entries | 128 |
| Minimum refresh interval | 10 seconds |
| Fleet results | 100 rows |
| Active alerts | 100 rows |
| Telemetry window | 5–60 minutes |
| Telemetry results | 10,000 rows |
| Device alert history | 200 rows |
| Visible device alert history | 50 rows |
| Failure pagination | 20 rows per page |
| Maximum failure pages | 50 |

Fetch device alert history once per render and reuse it for
chart markers and the alert history panel.

Aggregate counts remain independent of display limits.

### Public presentation

- Remove unsafe HTML rendering.
- Render database-derived identifiers and labels as plain text.
- Exclude free-form alert messages from public queries.
- Keep raw failure payloads and diagnostic details private.
- Suppress detailed Streamlit exception output.
- Enable XSRF and CORS protection.
- Disable Streamlit usage statistics collection.

### Container security

Apply the following controls to the simulator, consumer and dashboard
in both development and production Compose configurations:

- Drop all Linux capabilities.
- Enable no-new-privileges.
- Retain the existing non-root runtime identity.

Apply additional dashboard resource limits:

| Resource | Limit |
|---|---|
| Memory | 512 MiB |
| CPU | 0.75 vCPU |
| PIDs | 128 |

Database and broker container resource settings remain unchanged.

### Ingress protection

Configure Nginx with:

- 10 HTTP requests per second per client IP.
- Burst allowance of 40 requests.
- 10 concurrent connections per client IP.
- 50 concurrent connections across the dashboard.
- HTTP 429 responses when limits are exceeded.
- Maximum request body size of 1 MiB.
- Upstream connection timeout of five seconds.
- Existing WebSocket upgrade headers and 300-second proxy timeouts.

Install shared limit zones in the Nginx HTTP context.

Basic Authentication remains enabled until the public launch
is explicitly approved.

## Alternatives considered

- External Redis caching: unnecessary additional infrastructure
  for the current workload.
- Database connection pooling: deferred until measurements
  demonstrate a need.
- Managed WAF or load balancer: additional cost and operational
  complexity for the current single-instance deployment.
- Unlimited dashboard queries: rejected due to resource
  exhaustion risk.

## Validation

Local validation completed before production deployment:

- 18 automated validation checks passed.
- 49 dashboard unit tests passed.
- Dashboard test coverage reached 82.51%.
- Runtime capability sets were verified to be zero.
- NoNewPrivs and seccomp filtering were verified.
- Dashboard resource limits were verified at runtime.
- Streamlit CLI configuration checks passed.
- A deliberately slow SQL query was cancelled after five seconds.
- The database connection recovered after rollback.
- Nginx test configuration passed syntax validation.
- A 100-request burst produced 41 HTTP 200 responses and
  59 HTTP 429 responses.
- Normal HTTP service recovered after the burst.
- Dashboard memory remained between 140.4 and 141.5 MiB
  across three samples.
- No dashboard restarts or OOM kills were observed.

## Consequences and limitations

- Cached information can be temporarily stale.
- Cache entry limits are not byte-based memory limits.
- Display limits can truncate historical information.
- Resource and ingress limits can reject legitimate traffic.
- Users sharing an IP address also share per-IP ingress limits.
- Nginx HTTP request limiting does not limit individual
  WebSocket messages.
- Removing alert messages from queries does not revoke
  database-level access to those columns.
- A late database failure can leave partially rendered content.
- Short local resource samples do not establish maximum capacity.
- Production TLS, WebSocket behaviour, connection-limit behaviour
  and sustained resource usage require further verification.

## References

- [Database least privilege](008-database-least-privilege.md)
- [Ingress and TLS management](007-ingress-and-tls-management.md)
- [Production Compose](../../compose.prod.yml)
- [Nginx virtual host](../../infra/nginx/telemetry.conf)
- [Nginx limit zones](../../infra/nginx/limits.conf)
- [AWS deployment runbook](../deployment/aws-ec2-runbook.md)
