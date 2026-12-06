"""Tests for the Ensto diagnostics."""

from __future__ import annotations

import json

from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ensto.const import (
    CONF_RESET_CODE,
    DOMAIN,
)
from custom_components.ensto.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import (
    ADDRESS,
    DEVICE_NAME,
    NORMALIZED_ADDRESS,
    RESET_CODE,
    mock_ble_device,
    patch_api_get_data,
    patch_bluetooth_device,
    thermostat_data,
)


async def _setup_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Create and set up a loaded Ensto config entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=DEVICE_NAME,
        data={
            CONF_ADDRESS: ADDRESS,
            CONF_RESET_CODE: RESET_CODE,
        },
        unique_id=NORMALIZED_ADDRESS,
    )
    entry.add_to_hass(hass)
    with (
        patch_bluetooth_device(mock_ble_device()),
        patch_api_get_data(thermostat_data()),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


async def test_diagnostics_redact_credentials(
    hass: HomeAssistant,
) -> None:
    """Test that the reset code and address are redacted."""
    entry = await _setup_entry(hass)

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    dumped = json.dumps(diagnostics, default=str)

    assert diagnostics["domain"] == DOMAIN
    assert diagnostics["entry"]["title"] == DEVICE_NAME
    assert RESET_CODE not in dumped
    assert "1, 2, 3, 4" not in dumped
    assert ADDRESS not in dumped
    assert NORMALIZED_ADDRESS not in dumped.lower()


async def test_diagnostics_include_availability(
    hass: HomeAssistant,
) -> None:
    """Test that diagnostics report availability data."""
    entry = await _setup_entry(hass)

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)

    assert diagnostics["availability"]["available"] is True
    assert diagnostics["availability"]["last_update_success"] is True
    assert diagnostics["availability"]["consecutive_failures"] == 0


async def test_diagnostics_include_device_settings(
    hass: HomeAssistant,
) -> None:
    """Diagnostics include floor area, sensor type, offset and temp limits."""
    entry = await _setup_entry(hass)

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)

    device_data = diagnostics["device_data"]
    assert device_data["floor_area"] is None
    assert device_data["sensor_type_name"] is None
    assert device_data["floor_sensor_offset"] is None
    assert device_data["target_temperature_min"] is not None
    assert device_data["target_temperature_max"] is not None


async def test_diagnostics_include_populated_settings(
    hass: HomeAssistant,
) -> None:
    """Populated settings values end up in the diagnostics dump."""
    entry = await _setup_entry(hass)
    coordinator = entry.runtime_data
    coordinator.data.floor_area = 40
    coordinator.data.sensor_type_name = "47kOhm"
    coordinator.data.floor_sensor_offset = -0.8
    coordinator.async_update_listeners()
    await hass.async_block_till_done()

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)

    device_data = diagnostics["device_data"]
    assert device_data["floor_area"] == 40
    assert device_data["sensor_type_name"] == "47kOhm"
    assert device_data["floor_sensor_offset"] == -0.8
