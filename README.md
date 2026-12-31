## Project Problem Statement: Real-Time Equipment Telemetry Monitoring and Anomaly Detection System

### **Context**

In modern industrial and data center environments, operators manage a fleet of complex physical assets (e.g., cooling units, pumps, motors). Each asset continuously generates thousands of high-frequency telemetry readings—such as temperature, vibration, pressure, and power draw. Because it is humanly impossible for operators to monitor this massive influx of raw data in real time, software must act as the first line of defense to process, store, and interpret these signals.

### **The Core Problem**

Raw sensor data is inherently messy, noisy, and prone to anomalies (e.g., out-of-order packets, missing values, temporary spikes, or complete sensor failures). Simply flooding an operator with raw metrics or naive threshold alerts leads to "alarm fatigue" and masks genuine, impending equipment failures.

There is a critical need for an automated service that can ingest continuous, simulated streams of noisy telemetry data, store it efficiently, and apply intelligent analysis to surface only the equipment that genuinely **needs attention**—specifically identifying assets heading toward failure before a critical breakdown occurs.

### **Objectives & Scope**

To solve this problem, the system must implement three core capabilities:

1. **Ingestion & Resilient Storage:** Build a scalable service to consume continuous stream readings structured as `(device_id, metric, value, timestamp)`. The system must elegantly handle data imperfections (noise, gaps, or duplicates).
2. **Predictive & Context-Aware Analysis:** Define and implement data-driven rules or algorithms to differentiate between harmless noise (e.g., a single spike) and true indicators of degradation (e.g., sustained drift or escalating vibration).
3. **Actionable Operator Interface:** Design an intuitive dashboard or interface that surfaces the health state of the fleet. Rather than displaying raw data dumps, it must prioritize actionable insights, highlighting _why_ a device needs attention so operators can intervene early.

---

### **Key Technical Challenges to Address**

- **Signal vs. Noise:** Filtering out transient spikes while capturing gradual, catastrophic trends (e.g., a bearing slowly wearing out over time).
- **Sensor vs. Equipment Failure:** Distinguishing between a faulty sensor reporting `0` or missing data, versus an actual hardware failure.
- **Data Ingestion Integrity:** Handling out-of-order or duplicate timestamps gracefully without corrupting the historical timeline.

## How to Run

**Prerequisites:** Docker and Docker Compose.

```bash
git clone https://github.com/krishrajpal03/telemetry-pipeline.git
cd telemetry-pipeline

cp .env.example .env

docker compose build
docker compose up -d --wait
```

Inspect container status:

```bash
docker compose ps -a
```

The `db-migrate` and `redpanda-init` services are one-shot initialization containers. Successful execution is indicated by exit code 0.

### Service Access

| Service | Address |
|---|---|
| Streamlit dashboard | http://localhost:8501 |
| Redpanda console | http://localhost:8080 |
| TimescaleDB | localhost:5433 |

### Stop the Stack

```bash
docker compose down
```

The TimescaleDB named volume is preserved.
Production Compose also uses a persistent Redpanda volume.

### Reset the Development Environment

```bash
docker compose down -v
```

**Warning:** This operation permanently removes associated volumes and stored data. Use it only when intentionally resetting a disposable development environment.

Database schema updates do not require volume deletion.

---

## System Architecture

```text
Telemetry Simulator
        |
        v
     Redpanda
        |
        v
Telemetry Consumer
        |
        v
    TimescaleDB
        |
        v
Streamlit Dashboard
```

The simulator generates device telemetry and publishes messages to Redpanda.

The consumer validates incoming messages, performs anomaly detection, manages alerts and persists readings to TimescaleDB.

The Streamlit dashboard provides historical telemetry, device health information and actionable alerts.

Database migrations and Redpanda topic initialization are managed through dedicated one-shot containers.

---

## Environment Variables

Copy `.env.example` to `.env` before starting the development environment.

Selected configuration variables:

| Variable | Purpose |
|---|---|
| `REDPANDA_BROKERS` | Internal broker address |
| `POSTGRES_HOST` | Internal database hostname |
| `POSTGRES_PORT` | Internal database port |
| `POSTGRES_DB` | Database name |
| `POSTGRES_USER` | Database username |
| `POSTGRES_PASSWORD` | Database password |
| `TIMESCALEDB_HOST_PORT` | Published development database port |
| `BASE_TICK_MS` | Simulator base tick interval in milliseconds (default: 200; production template: 500) |
| `JITTER_MS` | Per-device timing jitter in milliseconds (default: 30; must be non-negative and smaller than `BASE_TICK_MS`) |

Refer to `.env.example` and `.env.prod.example` for environment-specific configuration.

Do not commit environment files containing credentials or other sensitive configuration.

---

## Database Schema

Five application tables are maintained in TimescaleDB:

- **`telemetry`** — Valid, deduplicated sensor readings. A time-partitioned hypertable with a uniqueness constraint on `(device_id, timestamp, metrics)`. Metrics are stored as JSONB.
- **`device_status`** — Current device health state, including healthy, unhealthy and disconnected devices.
- **`current_alerts`** — Active alerts, with one record per device and metric combination.
- **`alert_history`** — Historical alert records supporting device timelines and alert cooldown checks.
- **`failures`** — Unprocessable message payloads, error reasons and resolution status for operator triage.

Database schema changes are managed through Alembic migrations.

Apply pending migrations:

```bash
docker compose run --rm db-migrate alembic upgrade head
```

Verify the database revision:

```bash
docker compose run --rm db-migrate alembic current --check-heads
```

See [Database Migration Management](database/README.md) for migration operations, integration testing and rollback procedures.

See [Database Schema](docs/schema.md) for the schema reference.

---

## Data Retention and Storage Management

| Data | Retention |
|---|---|
| Telemetry readings | 7 days |
| Alert history | 30 days |
| Failed messages | 7 days |
| Redpanda topic messages | 24 hours |
| Current device status | No age-based retention |
| Current alerts | No age-based retention |

Telemetry retention uses native TimescaleDB chunk deletion with a one-day chunk interval.

Historical alerts and failures are cleaned through a scheduled database procedure that executes every 15 minutes and deletes up to 5,000 expired records per table per execution.

The simulator reads its timing configuration from environment variables.
The production template specifies a 500 ms base tick with 30 ms jitter.
The initial EC2 deployment used a hardcoded 200 ms interval and produced
approximately 49 rows/s. The revised configuration is expected to reduce
ingestion by approximately 60%. Actual resource savings require
post-deployment verification. Continue monitoring disk capacity.

Retention policies reduce uncontrolled storage accumulation but do not guarantee a fixed maximum disk usage.

See [ADR-005: Data Retention Strategy](docs/adr/005-data-retention-strategy.md) for architectural decisions and operational trade-offs.

---

## Production Configuration

Production uses a separate Docker Compose configuration and prebuilt container images.

```bash
cp .env.prod.example .env.prod
```

Configure production credentials and pin all seven image references to reviewed GHCR digests before deployment. Restrict `.env.prod` to mode 0600.

Validate the production configuration:

```bash
docker compose --env-file .env.prod \
  -f compose.prod.yml config --quiet
```

Start the stack after the required images are available:

```bash
docker compose --env-file .env.prod \
  -f compose.prod.yml up -d --no-build --pull never
```

Inspect service status:

```bash
docker compose --env-file .env.prod \
  -f compose.prod.yml ps -a
```

The production configuration keeps TimescaleDB and Redpanda on the internal Docker network. Dashboard and console are published only on loopback. Pull the reviewed images before starting the stack.

### Hosted demo

[telemetry.krishrajpal.dev](https://telemetry.krishrajpal.dev) — AWS EC2, Cloudflare DNS-only, Nginx TLS and Basic Authentication. Access is restricted to trusted visitors; contact the maintainer for access. Certificate renewal is automated and staging-tested. This is a synthetic-data portfolio deployment, not a fully production-ready service.

See the [deployment runbook](docs/deployment/aws-ec2-runbook.md) and [accepted risks](docs/deployment/accepted-risks.md).

---

## Continuous Integration

GitHub Actions validates repository changes through:

- Ruff linting and formatting checks.
- Python unit tests and coverage reporting.
- CodeQL static security analysis.
- Docker Compose configuration validation.
- Docker image build validation.
- Trivy container vulnerability scanning.
- Database migration integration testing.
- Retention configuration and functional behavior testing.
- Python dependency auditing and Gitleaks secret scanning.
- GHCR publishing of validated images on main after CI gates pass.

Migration integration tests run against an isolated TimescaleDB instance and validate schema creation, repeated migration execution, retention behavior, downgrade and re-upgrade.

---

## Project Structure

```text
telemetry-pipeline/
├── .github/
│   └── workflows/                  # CI workflows
├── python_services/
│   ├── telemetry_device_sim/       # Simulator
│   ├── telemetry_device_consumer/  # Consumer and anomaly detection
│   └── streamlit_dashboard/        # Operator dashboard
├── database/
│   ├── migrations/                # Alembic migrations
│   ├── tests/                     # Database integration tests
│   ├── Dockerfile
│   └── README.md
├── infra/                         # Host Nginx and Certbot configuration
├── docs/
│   ├── adr/                       # Architecture decision records
│   ├── deployment/                # Runbook and risk register
│   ├── decisions.md
│   ├── schema.md
│   └── project.md
├── docker-compose.yml             # Development configuration
├── compose.prod.yml               # Production configuration
├── .env.example
├── .env.prod.example
└── README.md
```

## Architecture Decisions

Architectural decisions and their trade-offs are documented in [`docs/adr/`](docs/adr/).

- [Database Migration Management](docs/adr/004-database-migration-management.md)
- [Data Retention Strategy](docs/adr/005-data-retention-strategy.md)

- [AWS Deployment Strategy](docs/adr/006-aws-deployment-strategy.md)
- [Ingress and TLS Management](docs/adr/007-ingress-and-tls-management.md)
