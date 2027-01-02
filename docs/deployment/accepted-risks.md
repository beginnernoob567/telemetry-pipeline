# Task 013 — Interim deployment decision and accepted-risk register

- **Date:** 29 December 2026
- **Status:** Interim strategy implemented; documentation and PR review pending.
- **Risk owner:** Project maintainer (proposed).
- **Scope:** Synthetic-data portfolio demo only, not business-critical production.

## Decision

Complete Task 013 using Nginx Basic Authentication over HTTPS, rather than expanding the deployment PR into application/database hardening. Internet reachable does not mean anonymous access. Detailed diagnostics remain restricted to trusted visitors. No real customer data or shared public credentials. The user chose this strategy; the individual risk ratings, owners, thresholds and follow-up task boundaries below are proposed for review, not independently approved.

## Mandatory controls before exposure (not deferred)

- [x] Apply pending SQLite host security update and verify services.
- [x] Prepare password file outside repository/web root, restricted permissions, supported password hash (password strength not independently verified); never log or commit credentials.
- [x] Replace current HTTP proxy with ACME challenge-only routing before opening port 80; no plaintext dashboard or authentication challenge. After TLS, redirect ordinary HTTP requests to HTTPS.
- [x] Provision trusted certificate, enforce TLS and Basic Auth across dashboard routes including WebSocket and health endpoints; keep ACME challenge accessible as needed. Strip Authorization before proxying if application does not need it.
- [x] Restrict security group to intended HTTP/HTTPS and existing restricted SSH; keep dashboard/console loopback and DB/broker private (external tests passed; final SG screenshot pending).
- [x] Verify unauthenticated and wrong-password requests return 401 on HTTPS, authenticated UI and WebSocket work, backend ports inaccessible externally, unknown hosts rejected, certificate renewal dry run succeeds.
- [ ] Record config, rollback and operational checks; no secrets in PR. Review risk register before declaring deployment complete.

## Accepted-risk register (interim, conditional)

| ID | Priority | Residual risk | Interim mitigation / constraint | Follow-up |
|---|---|---|---|---|
| R01 | High | Shared DB superuser and unnecessary credential exposure in the deployed environment | Dedicated roles, restricted grants, SCRAM authentication and service credential isolation implemented and locally verified. CI and production rollout pending. | 014b |
| R02 | High | Sensitive failure diagnostics and dynamic HTML | Dashboard access to raw failure payloads and error reasons restricted locally under Task 014b. Production rollout and remaining presentation security controls pending. Keep Basic Auth enabled. | 014b/014c |
| R03 | High | Unbounded public connection pressure and query workload | Strong unique password, HTTPS only, inspect logs/resources; Basic Auth does not stop DoS. | 014/017 |
| R04 | High | Potential skipped Kafka offsets after failed writes | Synthetic data only; investigate errors; no zero-loss claim. | 015 |
| R05 | High | Disk exhaustion and simulator timing mismatch | Environment-driven simulator timing implemented; production deployment and resource savings verification pending. Continue daily disk monitoring; see triggers below. | 016/017 |
| R06 | Medium | Repeated queries, connection churn, missing timeouts and false healthy empty states | Restrict audience; manually verify pipeline freshness and DB health. | 014/016 |
| R07 | High | No automated alerts; burst CPU surplus charges possible | Manual checks of host, AWS billing and CPU credits. | 017 |
| R08 | High | Single host/volume, no tested backup or restore | Disposable synthetic data only; retain reproducible configuration and release digests. | 018 |
| R09 | Medium | Manual deployment and rollback; configuration drift | Record exact digests, configuration and smoke tests; no secret commits. | 019 |
| R10 | Medium | Root application containers and dependency vulnerabilities | Existing CI scanning, patch review and restricted access; review existing exception expiry separately. | 014 |

## Capacity and operational guardrails

Observed short sample: ~49.2 rows/s, ~709 bytes/row effective hypertable footprint including indexes, approximately 2.8 GiB/day or 19.7 GiB over seven days. With a 30 GiB EBS volume and roughly 8 GiB already used, this is tight even before additional WAL, broker and log growth. This is an extrapolation, not a sustained measurement; retention expiry has not been demonstrated. Basic Auth does not reduce ingestion.

Simulator configuration follow-up (2026-12-31):
Environment-driven timing
has been implemented with startup validation and regression tests.
The production template now specifies a 500 ms base interval and 30 ms
jitter. Production rollout and sustained resource measurements remain
pending. Disk exhaustion risk remains open.

Proposed initial checks: daily `df -h /`, `sudo docker system df`, `sudo docker stats --no-stream`, service health, Nginx logs and AWS billing/CPU credits. Review again within 24–48 hours of deployment and continue daily checks until storage growth is understood and capacity is stable. At 70% disk usage investigate and plan capacity; at 80% act promptly (reduce ingestion through a verified configuration change, expand storage or pause simulator safely); at 90% treat as urgent and suspend nonessential ingestion. Do not delete database volumes or blindly prune. These thresholds are proposed, not configured alarms. If growth is faster than expected, bring Task 016/017 forward immediately.

## Acceptance boundaries and review

Reassess before anonymous access, real data ingestion, material traffic growth, credential disclosure, repeated failures or resource alerts. Review each risk at its linked task and at least weekly until mitigated. No fixed expiry was agreed; propose first formal review 5 January 2027 or earlier if triggers occur. Record closure evidence and residual risk; do not silently renew acceptance. If mandatory controls fail, keep public access closed. If compromise is suspected, restrict ingress, rotate credentials and investigate.

## Limitations

Static source review and local deployment checks are not penetration, load, permission or recovery tests. No confirmed secret leak or message loss. The deployed simulator source still needs reconciliation with repository source. Basic Auth/TLS controls are live and tested; final SG screenshot remains pending. Single-instance architecture is not HA. This document records the agreed strategy and proposed conditional risk treatment, not a claim of full production readiness.

## Database security follow-up — 2027-01-02

Task 014b implements dedicated database identities, least-privilege
permissions, explicit service environment configuration and SCRAM
authentication.

Local authorization, authentication, application smoke tests and
repeat provisioning checks passed.

Production mitigation remains pending until successful CI execution,
deployment and post-deployment verification.

Anonymous access remains disabled.

## Public dashboard resource and ingress limitations

Introduced by Task 014c and documented in ADR 009.

| Risk | Mitigation | Follow-up |
|---|---|---|
| Public traffic exhausts dashboard resources | Container resource limits, caching and Nginx ingress limits | Monitor after deployment |
| Legitimate users receive HTTP 429 | Burst allowance and bounded concurrency | Review observed traffic |
| Cached information becomes stale | Short cache TTL | Explicit freshness indicators in Task 020 |
| Partial information remains visible after a late query failure | Generic database error boundary | Improve presentation in Task 020 |
| WebSocket messages bypass HTTP request-rate limiting | Connection limits and container resource limits | Monitor public session behaviour |
| Local tests underestimate production load | Runtime resource checks and staged launch | Verify on EC2 before anonymous access |

These controls reduce exposure but do not guarantee protection
against distributed denial-of-service attacks.

Public launch remains conditional on production verification,
operational safeguards and review of outstanding dependency
security exceptions.
