# Consumer database integration tests

These tests exercise the actual consumer storage and alerting
functions against a running local TimescaleDB instance.

## Prerequisites

- Local Docker Compose infrastructure is running.
- Database roles have been provisioned.
- Alembic migrations are applied.
- Consumer database credentials are configured.

## Execution

Run from the repository root:

```bash
docker compose build consumer

docker compose run \
    --rm \
    --no-deps \
    -T \
    -e PYTHONPATH=/consumer \
    --entrypoint python \
    consumer - \
    < python_services/telemetry_device_consumer/integration_tests/test_device_recovery.py
