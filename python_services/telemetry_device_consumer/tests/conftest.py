import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest


@pytest.fixture
def timestamp():
    return datetime(2026, 12, 24, tzinfo=UTC)


@pytest.fixture
def payload(timestamp):
    return dict(device_id='IN_BLR_CHIL_01', timestamp=timestamp.isoformat(),
                metrics={'coolant_pressure_psi': 120, 'flow_rate_l_min': 45,
                         'ambient_temp_c': 20})


@pytest.fixture
def raw(payload):
    return json.dumps(payload).encode()


@pytest.fixture
def db():
    pool = MagicMock()
    conn = AsyncMock()
    pool.acquire.return_value.__aenter__.return_value = conn
    return pool, conn
