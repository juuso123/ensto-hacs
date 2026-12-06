"""Tests for the Ensto binary sensor platform."""

from __future__ import annotations

from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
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


async def _setup(hass: HomeAssistant, data_overrides: dict | None = None):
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
        patch_api_get_data(thermostat_data(**(data_overrides or {}))),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


async def test_relay_state_on(
    hass: HomeAssistant,
) -> None:
    """Test the relay binary sensor when heating is on."""
    await _setup(hass)

    relay = hass.states.get("binary_sensor.kitchen_relay_state")
    assert relay is not None
    assert relay.state == "on"
    assert relay.attributes["device_class"] == "heat"


async def test_relay_state_off(
    hass: HomeAssistant,
) -> None:
    """Test the relay binary sensor when heating is off."""
    await _setup(hass, {"relay_state": False})

    relay = hass.states.get("binary_sensor.kitchen_relay_state")
    assert relay is not None
    assert relay.state == "off"


async def test_boost_binary_sensor(
    hass: HomeAssistant,
) -> None:
    """Test the boost binary sensor and its attributes."""
    await _setup(hass)

    boost = hass.states.get("binary_sensor.kitchen_boost")
    assert boost is not None
    assert boost.state == "on"
    assert boost.attributes["device_class"] == "heat"
    assert boost.attributes["remaining_minutes"] == 15
    assert boost.attributes["setpoint_minutes"] == 30
    assert boost.attributes["offset_degrees"] == 1.5


async def test_boost_binary_sensor_off(
    hass: HomeAssistant,
) -> None:
    """Test the boost binary sensor when boost is disabled."""
    await _setup(hass, {"boost": type(thermostat_data().boost)(enabled=False)})

    boost = hass.states.get("binary_sensor.kitchen_boost")
    assert boost is not None
    assert boost.state == "off"


async def test_boost_binary_sensor_unavailable_when_read_failed(
    hass: HomeAssistant,
) -> None:
    """Test the boost binary sensor is unavailable without a boost read."""
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    coordinator.data.boost = type(coordinator.data.boost)()
    coordinator.async_update_listeners()
    await hass.async_block_till_done()

    boost = hass.states.get("binary_sensor.kitchen_boost")
    assert boost is not None
    assert boost.state == "unavailable"


async def test_calendar_binary_sensor(
    hass: HomeAssistant,
) -> None:
    """Test the calendar binary sensor and its attributes."""
    await _setup(hass)

    calendar = hass.states.get("binary_sensor.kitchen_calendar")
    assert calendar is not None
    assert calendar.state == "on"
    assert calendar.attributes["name"] == "Program 1"


async def test_vacation_binary_sensor(
    hass: HomeAssistant,
) -> None:
    """Test the vacation binary sensor and its attributes."""
    await _setup(hass)

    vacation = hass.states.get("binary_sensor.kitchen_vacation")
    assert vacation is not None
    assert vacation.state == "on"
    assert vacation.attributes["start"] == "2026-01-02T08:30:00"
    assert vacation.attributes["end"] == "2026-01-09T08:30:00"


async def test_alarm_binary_sensor(
    hass: HomeAssistant,
) -> None:
    """Test the alarm binary sensor reports active alarms."""
    entry = await _setup(hass)
    coordinator = entry.runtime_data

    coordinator.data.alarm = {"code": 0x40, "alarms": ["floor_sensor_broken"]}
    coordinator.async_update_listeners()
    await hass.async_block_till_done()

    alarm = hass.states.get("binary_sensor.kitchen_alarm")
    assert alarm is not None
    assert alarm.state == "on"
    assert alarm.attributes["device_class"] == "problem"
    assert alarm.attributes["alarms"] == ["floor_sensor_broken"]
    assert alarm.attributes["code"] == 0x40

    coordinator.data.alarm = {"code": 0, "alarms": []}
    coordinator.async_update_listeners()
    await hass.async_block_till_done()

    assert hass.states.get("binary_sensor.kitchen_alarm").state == "off"


async def test_alarm_binary_sensor_unavailable_when_missing(
    hass: HomeAssistant,
) -> None:
    """The alarm binary sensor is unavailable without an alarm read."""
    await _setup(hass)

    alarm = hass.states.get("binary_sensor.kitchen_alarm")
    assert alarm is not None
    assert alarm.state == "unavailable"
