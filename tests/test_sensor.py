"""Tests for the Ensto sensor platform."""

from __future__ import annotations

from homeassistant.const import CONF_ADDRESS, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ensto.const import (
    CONF_RESET_CODE,
    CONF_TEMPERATURE_OFFSET,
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


async def _setup_entry(
    hass: HomeAssistant,
    entry: MockConfigEntry,
) -> None:
    """Set up an Ensto config entry with mocked bluetooth and API."""
    with (
        patch_bluetooth_device(mock_ble_device()),
        patch_api_get_data(thermostat_data()),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


async def _create_entry(hass: HomeAssistant) -> MockConfigEntry:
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
    await _setup_entry(hass, entry)
    return entry


async def test_temperature_sensors(
    hass: HomeAssistant,
) -> None:
    """Test temperature sensors report the raw thermostat values."""
    await _create_entry(hass)

    room = hass.states.get("sensor.kitchen_room_temperature")
    assert room is not None
    assert float(room.state) == 20.5
    assert room.attributes["device_class"] == "temperature"
    assert room.attributes["state_class"] == "measurement"
    assert room.attributes["unit_of_measurement"] == "°C"

    floor = hass.states.get("sensor.kitchen_floor_temperature")
    assert floor is not None
    assert float(floor.state) == 30.0

    target = hass.states.get("sensor.kitchen_target_temperature")
    assert target is not None
    assert float(target.state) == 25.0


async def test_temperature_offset_option_not_applied_to_sensors(
    hass: HomeAssistant,
) -> None:
    """Test the offset option never changes displayed temperatures."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=DEVICE_NAME,
        data={
            CONF_ADDRESS: ADDRESS,
            CONF_RESET_CODE: RESET_CODE,
        },
        options={CONF_TEMPERATURE_OFFSET: 5},
        unique_id=NORMALIZED_ADDRESS,
    )
    entry.add_to_hass(hass)
    await _setup_entry(hass, entry)

    room = hass.states.get("sensor.kitchen_room_temperature")
    assert room is not None
    assert float(room.state) == 20.5

    floor = hass.states.get("sensor.kitchen_floor_temperature")
    assert floor is not None
    assert float(floor.state) == 30.0

    target = hass.states.get("sensor.kitchen_target_temperature")
    assert target is not None
    assert float(target.state) == 25.0


async def test_signal_strength_sensor(
    hass: HomeAssistant,
) -> None:
    """Test the signal strength diagnostic sensor."""
    await _create_entry(hass)

    rssi = hass.states.get("sensor.kitchen_signal_strength")
    assert rssi is not None
    assert rssi.state == "-58"
    assert rssi.attributes["device_class"] == "signal_strength"
    assert rssi.attributes["unit_of_measurement"] == "dBm"

    entity_registry = er.async_get(hass)
    registry_entry = entity_registry.async_get(
        "sensor.kitchen_signal_strength"
    )
    assert registry_entry is not None
    assert registry_entry.entity_category is EntityCategory.DIAGNOSTIC


async def test_energy_sensors(
    hass: HomeAssistant,
) -> None:
    """Test energy sensor states, units and device class."""
    await _create_entry(hass)

    current_hour = hass.states.get("sensor.kitchen_energy_current_hour")
    assert current_hour is not None
    assert float(current_hour.state) == 0.5
    assert current_hour.attributes["device_class"] == "energy"
    assert current_hour.attributes["unit_of_measurement"] == "kWh"

    last_25_hours = hass.states.get("sensor.kitchen_energy_last_25_hours")
    assert last_25_hours is not None
    assert float(last_25_hours.state) == 1.5

    last_7_days = hass.states.get("sensor.kitchen_energy_last_7_days")
    assert last_7_days is not None
    assert float(last_7_days.state) == 10.0

    last_12_months = hass.states.get("sensor.kitchen_energy_last_12_months")
    assert last_12_months is not None
    assert float(last_12_months.state) == 100.0


async def test_entities_linked_to_device(
    hass: HomeAssistant,
) -> None:
    """Test that all entities belong to the thermostat device."""
    entry = await _create_entry(hass)

    device_registry = dr.async_get(hass)
    device = device_registry.async_get_device(identifiers={(DOMAIN, ADDRESS)})
    assert device is not None

    entity_registry = er.async_get(hass)
    entries = er.async_entries_for_config_entry(entity_registry, entry.entry_id)
    assert entries
    for entity_entry in entries:
        assert entity_entry.device_id == device.id


async def _create_entry_with_data(
    hass: HomeAssistant,
    data: object,
) -> MockConfigEntry:
    """Create and set up a loaded Ensto config entry with given device data."""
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
        patch_api_get_data(data),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


async def test_heating_mode_sensor_reports_thermostat_mode(
    hass: HomeAssistant,
) -> None:
    """Test the heating mode sensor reports the mode set on the thermostat."""
    await _create_entry_with_data(hass, thermostat_data(heating_mode=1))

    state = hass.states.get("sensor.kitchen_heating_mode")
    assert state is not None
    assert state.state == "floor"
    assert state.attributes["device_class"] == "enum"
    assert state.attributes["options"] == [
        "floor",
        "room",
        "combination",
        "power",
        "force",
    ]


async def test_heating_mode_sensor_follows_thermostat(
    hass: HomeAssistant,
) -> None:
    """Test the heating mode sensor follows the thermostat's mode value."""
    await _create_entry_with_data(hass, thermostat_data(heating_mode=3))

    assert hass.states.get("sensor.kitchen_heating_mode").state == "combination"


async def test_heating_mode_sensor_unknown_value(
    hass: HomeAssistant,
) -> None:
    """Test an unrecognized mode value reports unknown."""
    await _create_entry_with_data(hass, thermostat_data(heating_mode=9))

    assert hass.states.get("sensor.kitchen_heating_mode").state == "unknown"


async def test_output_percentage_sensors(
    hass: HomeAssistant,
) -> None:
    """Test the target and potentiometer percentage sensors."""
    await _create_entry_with_data(
        hass,
        thermostat_data(
            heating_mode=4,
            target_percentage=75,
            potentiometer_percentage=42,
        ),
    )

    target = hass.states.get("sensor.kitchen_target_percentage")
    assert target is not None
    assert float(target.state) == 75
    assert target.attributes["unit_of_measurement"] == "%"
    assert target.attributes["state_class"] == "measurement"

    potentiometer = hass.states.get("sensor.kitchen_potentiometer_percentage")
    assert potentiometer is not None
    assert float(potentiometer.state) == 42


async def test_output_percentage_sensors_unavailable_in_temperature_modes(
    hass: HomeAssistant,
) -> None:
    """The percentage sensors are hidden unless the device regulates by %."""
    entry = await _create_entry_with_data(
        hass,
        thermostat_data(
            heating_mode=1,
            target_percentage=75,
            potentiometer_percentage=42,
        ),
    )

    assert hass.states.get("sensor.kitchen_target_percentage").state == "unavailable"
    assert (
        hass.states.get("sensor.kitchen_potentiometer_percentage").state
        == "unavailable"
    )

    coordinator = entry.runtime_data
    coordinator.data.heating_mode = 5
    coordinator.async_update_listeners()
    await hass.async_block_till_done()

    assert hass.states.get("sensor.kitchen_target_percentage").state == "75"
    assert hass.states.get("sensor.kitchen_potentiometer_percentage").state == "42"


async def test_output_percentage_sensors_unavailable_when_missing(
    hass: HomeAssistant,
) -> None:
    """The percentage sensors are unavailable when the device omits them."""
    await _create_entry_with_data(
        hass,
        thermostat_data(
            heating_mode=4,
            target_percentage=None,
            potentiometer_percentage=None,
        ),
    )

    assert hass.states.get("sensor.kitchen_target_percentage").state == "unavailable"
    assert (
        hass.states.get("sensor.kitchen_potentiometer_percentage").state
        == "unavailable"
    )


async def test_active_mode_sensor(
    hass: HomeAssistant,
) -> None:
    """Test the active mode sensor reports the thermostat's active mode."""
    await _create_entry_with_data(hass, thermostat_data(active_mode=2))

    active = hass.states.get("sensor.kitchen_active_mode")
    assert active is not None
    assert active.state == "calendar"
    assert active.attributes["device_class"] == "enum"


async def test_boost_remaining_sensor(
    hass: HomeAssistant,
) -> None:
    """Test the boost remaining sensor reports the remaining minutes."""
    entry = await _create_entry_with_data(hass, thermostat_data())

    remaining = hass.states.get("sensor.kitchen_boost_remaining")
    assert remaining is not None
    assert float(remaining.state) == 15
    assert remaining.attributes["unit_of_measurement"] == "min"

    coordinator = entry.runtime_data
    coordinator.data.boost.enabled = False
    coordinator.async_update_listeners()
    await hass.async_block_till_done()

    assert (
        hass.states.get("sensor.kitchen_boost_remaining").state
        == "unavailable"
    )

    coordinator.data.boost.enabled = True
    coordinator.data.boost.remaining_minutes = None
    coordinator.async_update_listeners()
    await hass.async_block_till_done()

    assert (
        hass.states.get("sensor.kitchen_boost_remaining").state
        == "unavailable"
    )


async def test_heating_power_sensor(
    hass: HomeAssistant,
) -> None:
    """Test the heating power sensor reports the rated power."""
    await _create_entry_with_data(hass, thermostat_data(heating_power=270))

    power = hass.states.get("sensor.kitchen_heating_power")
    assert power is not None
    assert float(power.state) == 270
    assert power.attributes["unit_of_measurement"] == "W"


async def test_diagnostic_settings_sensors(
    hass: HomeAssistant,
) -> None:
    """Test the diagnostic floor area, sensor type, offset and limits."""
    await _create_entry_with_data(
        hass,
        thermostat_data(
            floor_area=40,
            sensor_type_name="47kOhm",
            floor_sensor_offset=-0.8,
            target_temperature_min=10.0,
            target_temperature_max=45.0,
        ),
    )

    area = hass.states.get("sensor.kitchen_floor_area")
    assert area is not None
    assert float(area.state) == 40
    assert area.attributes["unit_of_measurement"] == "m²"

    sensor_type = hass.states.get("sensor.kitchen_floor_sensor_type")
    assert sensor_type is not None
    assert sensor_type.state == "47kOhm"

    offset = hass.states.get("sensor.kitchen_floor_sensor_offset")
    assert offset is not None
    assert float(offset.state) == -0.8
    assert offset.attributes["unit_of_measurement"] == "°C"

    limit_min = hass.states.get("sensor.kitchen_minimum_temperature_limit")
    assert limit_min is not None
    assert float(limit_min.state) == 10.0

    limit_max = hass.states.get("sensor.kitchen_maximum_temperature_limit")
    assert limit_max is not None
    assert float(limit_max.state) == 45.0
