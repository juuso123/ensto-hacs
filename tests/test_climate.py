"""Tests for the Ensto climate entity."""

from __future__ import annotations

from datetime import datetime
import importlib
from unittest.mock import AsyncMock

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_ADDRESS
from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ensto.const import (
    CONF_RESET_CODE,
    DOMAIN,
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

climate = importlib.import_module("custom_components.ensto.climate")


async def _setup_entry(
    hass, data=None, options=None, entry_data=None
) -> object:
    """Set up an Ensto config entry with mocked bluetooth and API."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=DEVICE_NAME,
        data={
            CONF_ADDRESS: ADDRESS,
            CONF_RESET_CODE: RESET_CODE,
            **(entry_data or {}),
        },
        unique_id=NORMALIZED_ADDRESS,
        options=options or {},
    )
    entry.add_to_hass(hass)
    with patch_bluetooth_device(mock_ble_device()), patch_api_get_data(
        data or thermostat_data()
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


def _climate(hass):
    """Get the Ensto climate entity."""
    return hass.states.get("climate.kitchen")


async def test_climate_entity_created(hass) -> None:
    """Test the climate entity is created with the device name."""
    await _setup_entry(hass)

    state = _climate(hass)
    assert state is not None
    assert state.state == "heat"
    assert state.attributes["hvac_modes"] == ["heat"]
    assert state.attributes["current_temperature"] == 20.5


async def test_current_temperature_follows_floor_heating_mode(hass) -> None:
    """Test floor heating mode reports the floor sensor temperature."""
    await _setup_entry(hass, thermostat_data(heating_mode=1))

    state = _climate(hass)
    assert state.attributes["current_temperature"] == 30.0


async def test_current_temperature_follows_room_heating_mode(hass) -> None:
    """Test room heating mode reports the room sensor temperature."""
    await _setup_entry(hass, thermostat_data(heating_mode=2))

    state = _climate(hass)
    assert state.attributes["current_temperature"] == 20.5


async def test_current_temperature_falls_back_to_room_when_floor_missing(
    hass,
) -> None:
    """Test floor mode falls back to room temperature without a floor reading."""
    await _setup_entry(
        hass, thermostat_data(heating_mode=1, floor_temperature=None)
    )

    state = _climate(hass)
    assert state.attributes["current_temperature"] == 20.5


async def test_hvac_action_from_relay_state(hass) -> None:
    """Test the HVAC action follows the thermostat relay state."""
    entry = await _setup_entry(hass)

    state = _climate(hass)
    assert state.attributes["hvac_action"] == "heating"

    coordinator = entry.runtime_data
    coordinator.data.relay_state = False
    coordinator.async_update_listeners()

    await hass.async_block_till_done()
    state = _climate(hass)
    assert state.attributes["hvac_action"] == "idle"


async def test_preset_from_boost(hass) -> None:
    """Test the preset mode follows the thermostat's boost state."""
    await _setup_entry(hass)

    state = _climate(hass)
    assert state.attributes["preset_mode"] == "boost"
    assert "boost" in state.attributes["preset_modes"]


async def test_preset_from_vacation(hass) -> None:
    """Test the preset mode follows the thermostat's vacation state."""
    entry = await _setup_entry(hass)

    coordinator = entry.runtime_data
    coordinator.data.boost.enabled = False
    coordinator.async_update_listeners()
    await hass.async_block_till_done()

    state = _climate(hass)
    assert state.attributes["preset_mode"] == "vacation"


async def test_preset_none_when_no_boost_or_vacation(hass) -> None:
    """Test the preset mode is none when boost and vacation are off."""
    entry = await _setup_entry(hass)

    coordinator = entry.runtime_data
    coordinator.data.boost.enabled = False
    coordinator.data.vacation.enabled = False
    coordinator.async_update_listeners()
    await hass.async_block_till_done()

    state = _climate(hass)
    assert state.attributes["preset_mode"] == "none"


async def test_attributes_expose_thermostat_settings(hass) -> None:
    """Test the thermostat's own settings are exposed as attributes."""
    await _setup_entry(hass)

    attributes = _climate(hass).attributes
    assert attributes["target_temperature"] == 25.0
    assert attributes["floor_temperature"] == 30.0
    assert attributes["active_mode"] == "manual"
    assert attributes["boost_remaining_minutes"] == 15
    assert attributes["boost_setpoint_minutes"] == 30
    assert attributes["boost_offset_degrees"] == 1.5
    assert attributes["vacation_start"] == "2026-01-02T08:30:00"
    assert attributes["vacation_end"] == "2026-01-09T08:30:00"
    assert attributes["vacation_offset_degrees"] == 1.5
    assert attributes["calendar_enabled"] is True


async def test_target_temperature_exposed_read_only(hass) -> None:
    """Test the target temperature is exposed without set support."""
    await _setup_entry(hass)

    state = _climate(hass)
    assert state.attributes["target_temperature"] == 25.0
    supported_features = int(state.attributes["supported_features"])
    target_temperature_flag = climate.ClimateEntityFeature.TARGET_TEMPERATURE
    assert not supported_features & target_temperature_flag


async def test_set_temperature_is_rejected(hass) -> None:
    """Test setting the target temperature raises a clear error."""
    await _setup_entry(hass)

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "climate",
            "set_temperature",
            {
                "entity_id": "climate.kitchen",
                "temperature": 22.0,
            },
            blocking=True,
        )

    entity = next(
        e
        for e in hass.data["entity_components"]["climate"].entities
        if e.entity_id == "climate.kitchen"
    )
    with pytest.raises(HomeAssistantError, match="target temperature"):
        await entity.async_set_temperature(temperature=22.0)


async def test_target_temperature_limits_from_device(hass) -> None:
    """Test min/max target temperature come from the thermostat limits."""
    await _setup_entry(hass)

    state = _climate(hass)
    assert state.attributes["min_temp"] == 5.0
    assert state.attributes["max_temp"] == 50.0


async def test_target_temperature_limits_fall_back_to_defaults(hass) -> None:
    """Test min/max target temperature fall back without usable limits."""
    await _setup_entry(
        hass,
        thermostat_data(target_temperature_min=None, target_temperature_max=None),
    )

    state = _climate(hass)
    assert state.attributes["min_temp"] == 7.0
    assert state.attributes["max_temp"] == 35.0


async def test_active_mode_attribute_names(hass) -> None:
    """Test the active mode attribute reports the mode name."""
    await _setup_entry(hass, thermostat_data(active_mode=3))

    assert _climate(hass).attributes["active_mode"] == "vacation"


async def test_set_preset_boost_uses_thermostat_settings(hass) -> None:
    """Test activating boost writes the thermostat's own boost settings."""
    entry = await _setup_entry(hass)
    coordinator = entry.runtime_data

    perform_action_mock = AsyncMock()
    coordinator.async_perform_action = perform_action_mock

    await climate.EnstoThermostatClimate(coordinator).async_set_preset_mode(
        "boost"
    )

    perform_action_mock.assert_called_once_with("set_boost", 1.5, 30)


async def test_set_preset_boost_uses_fallbacks(hass) -> None:
    """Test boost falls back to the configured offset and default duration."""
    entry = await _setup_entry(hass)
    coordinator = entry.runtime_data
    coordinator.data.boost.offset_degrees = None
    coordinator.data.boost.setpoint_minutes = 0

    perform_action_mock = AsyncMock()
    coordinator.async_perform_action = perform_action_mock

    await climate.EnstoThermostatClimate(coordinator).async_set_preset_mode(
        "boost"
    )

    perform_action_mock.assert_called_once_with(
        "set_boost",
        coordinator.temperature_offset,
        30,
    )


async def test_set_preset_vacation_enables_stored_period(hass) -> None:
    """Test activating vacation enables the stored vacation period."""
    entry = await _setup_entry(hass)
    coordinator = entry.runtime_data

    perform_action_mock = AsyncMock()
    refresh_mock = AsyncMock()
    coordinator.async_perform_action = perform_action_mock
    coordinator.async_request_refresh = refresh_mock

    await climate.EnstoThermostatClimate(coordinator).async_set_preset_mode(
        "vacation"
    )

    perform_action_mock.assert_called_once_with(
        "set_vacation",
        datetime(2026, 1, 2, 8, 30),
        datetime(2026, 1, 9, 8, 30),
        1.5,
        True,
    )
    refresh_mock.assert_awaited_once()


async def test_set_preset_none_disables_boost_and_vacation(hass) -> None:
    """Test clearing the preset disables boost and vacation."""
    entry = await _setup_entry(hass)
    coordinator = entry.runtime_data

    perform_action_mock = AsyncMock()
    refresh_mock = AsyncMock()
    coordinator.async_perform_action = perform_action_mock
    coordinator.async_request_refresh = refresh_mock

    await climate.EnstoThermostatClimate(coordinator).async_set_preset_mode(
        "none"
    )

    calls = perform_action_mock.call_args_list
    assert calls[0].args[0] == "set_boost_off"
    assert calls[1].args[0] == "set_vacation"
    assert calls[1].args[1] == datetime(2026, 1, 2, 8, 30)
    assert calls[1].args[2] == datetime(2026, 1, 9, 8, 30)
    assert calls[1].args[3] == 1.5
    assert calls[1].args[4] is False
    assert refresh_mock.await_count == 1


async def test_set_preset_vacation_without_stored_period_raises(hass) -> None:
    """Test activating vacation without a stored period raises an error."""
    entry = await _setup_entry(hass)
    coordinator = entry.runtime_data
    coordinator.data.vacation.start = None
    coordinator.data.vacation.end = None

    perform_action_mock = AsyncMock()
    coordinator.async_perform_action = perform_action_mock

    with pytest.raises(Exception) as exc_info:
        await climate.EnstoThermostatClimate(coordinator).async_set_preset_mode(
            "vacation"
        )
    assert "set_vacation" in str(exc_info.value)
    perform_action_mock.assert_not_awaited()


async def test_external_temperature_sensor_overrides_current(hass) -> None:
    """Test a configured external temperature sensor overrides the reading."""
    hass.states.async_set(
        "sensor.external_temp", "21.0", {"unit_of_measurement": "°C"}
    )
    await _setup_entry(
        hass, options={"external_temperature_entity": "sensor.external_temp"}
    )

    state = _climate(hass)
    assert state.attributes["current_temperature"] == 21.0


async def test_external_temperature_sensor_from_entry_data(hass) -> None:
    """Test an external sensor chosen in the config flow is used."""
    hass.states.async_set(
        "sensor.external_temp", "21.0", {"unit_of_measurement": "°C"}
    )
    await _setup_entry(
        hass,
        entry_data={"external_temperature_entity": "sensor.external_temp"},
    )

    state = _climate(hass)
    assert state.attributes["current_temperature"] == 21.0


async def test_external_temperature_sensor_unit_converted(hass) -> None:
    """Test an external sensor reporting °F is converted to the native unit."""
    hass.states.async_set(
        "sensor.external_temp", "68", {"unit_of_measurement": "°F"}
    )
    await _setup_entry(
        hass, options={"external_temperature_entity": "sensor.external_temp"}
    )

    state = _climate(hass)
    assert state.attributes["current_temperature"] == pytest.approx(20.0)


async def test_external_temperature_sensor_unavailable_falls_back(hass) -> None:
    """Test an unavailable external sensor falls back to the thermostat."""
    hass.states.async_set("sensor.external_temp", "unavailable")
    await _setup_entry(
        hass, options={"external_temperature_entity": "sensor.external_temp"}
    )

    state = _climate(hass)
    assert state.attributes["current_temperature"] == 20.5


async def test_external_temperature_sensor_update_propagates(hass) -> None:
    """Test a change in the external sensor updates the climate entity."""
    await _setup_entry(
        hass, options={"external_temperature_entity": "sensor.external_temp"}
    )
    assert _climate(hass).attributes["current_temperature"] == 20.5

    hass.states.async_set(
        "sensor.external_temp", "22.0", {"unit_of_measurement": "°C"}
    )
    await hass.async_block_till_done()

    assert _climate(hass).attributes["current_temperature"] == 22.0


async def test_external_humidity_sensor_reports_humidity(hass) -> None:
    """Test a configured external humidity sensor is reported as humidity."""
    hass.states.async_set(
        "sensor.external_hum", "45", {"unit_of_measurement": "%"}
    )
    await _setup_entry(
        hass, options={"external_humidity_entity": "sensor.external_hum"}
    )

    state = _climate(hass)
    assert state.attributes["current_humidity"] == 45
