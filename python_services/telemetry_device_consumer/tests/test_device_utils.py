import pytest
from device_utils import parse_device_id


@pytest.mark.parametrize("device_type", ["CHIL", "PUMO"])
def test_parse_device_id(device_type):
    assert parse_device_id(f"IN_BLR_{device_type}_01") == dict(
        country="IN", city="BLR", device_type=device_type, unit_id="01"
    )


@pytest.mark.parametrize("device_id", ["invalid", "IN_BLR_OTHER_01", "IN_BLR_CHIL_01_X"])
def test_invalid_device_id(device_id):
    with pytest.raises(ValueError):
        parse_device_id(device_id)
