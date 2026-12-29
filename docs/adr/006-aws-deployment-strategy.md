# ADR-006: AWS Deployment Strategy

- **Status:** Accepted
- **Date:** 2026-12-29
- **Author:** Krish (maintainer review pending)

## Context
Deploy a synthetic telemetry portfolio workload with reproducible releases and limited operating cost.

## Decision Drivers
Cost, operational simplicity, persistent storage, private backend services and hands-on infrastructure learning.

## Considered Options
- Single EC2 with Compose: low complexity and cost, single failure domain.
- ECS or Kubernetes: orchestration and scaling capabilities, additional operational complexity.
- Private subnet with load balancer/NAT: stronger separation, additional recurring cost.

## Decision
Use Mumbai (ap-south-1), a single Ubuntu 24.04 amd64 t3a.medium (2 vCPU, 4 GiB RAM), 30 GiB encrypted gp3 EBS, default VPC public subnet, internet gateway and Elastic IP. Restrict SSH to maintainer IPv4 /32; expose only HTTP/HTTPS. Require IMDSv2. Use Docker Compose and seven digest-pinned GHCR images, with one-shot topic initialization and Alembic migration. Persist database and broker volumes. No automatic CD yet.

## Consequences
Simple deployment and rollback of compatible image releases; no HA or tested recovery. CPU Unlimited can incur surplus charges. Illustrative monthly estimate at 730 hours: compute $17.96, storage $2.74, IPv4 $3.65, total $24.35 before domain, tax, transfer or surplus CPU. Not a billing guarantee. Stopping EC2 does not eliminate storage and retained IPv4 costs.

## Mitigation and Follow-up
Monitor capacity and billing; restrict access; implement Tasks 014–019. Observed ~49.2 rows/s and ~709 bytes/row suggest ~2.8 GiB/day of telemetry footprint; 30 GiB is tight. Do not assume retention alone prevents exhaustion.

## Validation
Seven images pulled on amd64; six long-running services and two successful initialization jobs; database ingestion and browser functionality observed. No sustained capacity, failover or restore test.

## References
- [Runbook](../deployment/aws-ec2-runbook.md)
- [Accepted risks](../deployment/accepted-risks.md)
- [AWS EC2 documentation](https://docs.aws.amazon.com/ec2/)
