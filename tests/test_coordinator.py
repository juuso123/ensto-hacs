"""Tests for the Ensto coordinator."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.const import CONF_ADDRESS, CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import UpdateFailed
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ensto.const import (
    CONF_RESET_CODE,
    CONF_TEMPERATURE_OFFSET,
    DOMAIN,
)
from custom_components.ensto.coordinator import (
    EnstoBluetoothDeviceCoordinator,
)
from custom_components.ensto.ensto_api import EnstoError

from .conftest import ADDRESS, DEVICE_NAME, RESET_CODE, thermostat_data


@pytest.fixture
def coordinator(
    hass: HomeAssistant,
) -> EnstoBluetoothDeviceCoordinator:
    """Create a coordinator for tests."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=DEVICE_NAME,
        data={
            CONF_ADDRESS: ADDRESS,
            CONF_RESET_CODE: RESET_CODE,
        },
        unique_id="aa:bb:cc:dd:ee:ff",
    )
    entry.add_to_hass(hass)
    config = {
        CONF_NAME: DEVICE_NAME,
        CONF_ADDRESS: ADDRESS,
        CONF_RESET_CODE: RESET_CODE,
        CONF_TEMPERATURE_OFFSET: 2.0,
    }
    return EnstoBluetoothDeviceCoordinator(hass, entry, config)


async def test_update_success(
    coordinator: EnstoBluetoothDeviceCoordinator,
) -> None:
    """Test a successful update marks the device connected."""
    with patch(
        "custom_components.ensto.ensto_api.EnstoApi.get_data",
        return_value=thermostat_data(),
    ):
        data = await coordinator._async_update_data()

    assert data.room_temperature == 20.5
    assert coordinator.connected is True
    assert coordinator.connection_fail_count == 0
    assert coordinator.last_success_age_seconds is not None


async def test_update_averages_rssi(
    coordinator: EnstoBluetoothDeviceCoordinator,
) -> None:
    """Test that RSSI samples are averaged."""
    samples = [-60, -56, -58]
    with patch(
        "custom_components.ensto.ensto_api.EnstoApi.get_data",
        side_effect=[
            thermostat_data(signal_strength=rssi) for rssi in samples
        ],
    ):
        for expected in (-60, -58, -58):
            data = await coordinator._async_update_data()
            assert data.signal_strength == expected


async def test_update_failure_raises_update_failed(
    coordinator: EnstoBluetoothDeviceCoordinator,
) -> None:
    """Test that an EnstoError is converted to UpdateFailed."""
    with patch(
        "custom_components.ensto.ensto_api.EnstoApi.get_data",
        side_effect=EnstoError("boom"),
    ):
        with pytest.raises(UpdateFailed):
            await coordinator._async_update_data()

    assert coordinator.connected is False
    assert coordinator.connection_fail_count == 1

    with patch(
        "custom_components.ensto.ensto_api.EnstoApi.get_data",
        side_effect=EnstoError("boom"),
    ):
        with pytest.raises(UpdateFailed):
            await coordinator._async_update_data()

    assert coordinator.connection_fail_count == 2


async def test_update_unexpected_exception_propagates(
    coordinator: EnstoBluetoothDeviceCoordinator,
) -> None:
    """Test that unexpected exceptions are not swallowed."""
    with patch(
        "custom_components.ensto.ensto_api.EnstoApi.get_data",
        side_effect=ValueError("unexpected"),
    ):
        with pytest.raises(ValueError):
            await coordinator._async_update_data()

    assert coordinator.connected is False
    assert coordinator.connection_fail_count == 1


async def test_perform_action_rejects_unknown_action(
    coordinator: EnstoBluetoothDeviceCoordinator,
) -> None:
    """Test that unknown API actions are rejected."""
    with pytest.raises(ValueError, match="not allowed"):
        await coordinator.async_perform_action("not_an_action")


async def test_temperature_offset(
    coordinator: EnstoBluetoothDeviceCoordinator,
) -> None:
    """Test temperature offset get and set."""
    assert coordinator.temperature_offset == 2.0
    coordinator.temperature_offset = 5.0
    assert coordinator.temperature_offset == 5.0
