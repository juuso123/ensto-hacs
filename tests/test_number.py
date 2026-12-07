"""Tests for the Ensto number platform."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant.const import CONF_ADDRESS, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ensto.const import CONF_RESET_CODE, DOMAIN
from custom_components.ensto.ensto_api import EnstoApi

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


async def _create_entry_with_data(
    hass: HomeAssistant,
    data: object,
):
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


async def test_config_numbers_report_device_values(
    hass: HomeAssistant,
) -> None:
    """Test the config number entities report the device-stored values."""
    await _create_entry_with_data(hass, thermostat_data())

    assert (
        hass.states.get("number.kitchen_floor_limit_minimum").state == "5.0"
    )
    assert (
        hass.states.get("number.kitchen_floor_limit_maximum").state == "50.0"
    )
    assert (
        hass.states.get("number.kitchen_room_sensor_calibration").state
        == "0.0"
    )
    assert (
        hass.states.get("number.kitchen_power_control_cycle").state == "60"
    )
    assert hass.states.get("number.kitchen_energy_price").state == "0.12"


async def test_config_numbers_are_config_category(
    hass: HomeAssistant,
) -> None:
    """The device-setting numbers are configuration entities."""
    entry = await _create_entry_with_data(hass, thermostat_data())

    entity_registry = er.async_get(hass)
    categories = {
        entity_entry.unique_id: entity_entry.entity_category
        for entity_entry in er.async_entries_for_config_entry(
            entity_registry, entry.entry_id
        )
        if entity_entry.domain == "number"
    }

    assert categories[f"{ADDRESS}_target_temperature_min"] is EntityCategory.CONFIG
    assert categories[f"{ADDRESS}_target_temperature_max"] is EntityCategory.CONFIG
    assert categories[f"{ADDRESS}_room_calibration"] is EntityCategory.CONFIG
    assert categories[f"{ADDRESS}_power_control_cycle"] is EntityCategory.CONFIG
    assert categories[f"{ADDRESS}_target_percentage"] is EntityCategory.CONFIG
    assert categories[f"{ADDRESS}_energy_price"] is EntityCategory.CONFIG


async def test_force_percentage_number_unavailable_outside_force_mode(
    hass: HomeAssistant,
) -> None:
    """The force output number needs the device-reported target percentage."""
    await _create_entry_with_data(
        hass,
        thermostat_data(heating_mode=1, target_percentage=None),
    )

    assert (
        hass.states.get("number.kitchen_force_output_percentage").state
        == "unavailable"
    )


async def test_set_calibration_offset(
    hass: HomeAssistant,
) -> None:
    """Test the calibration number writes the offset to the device."""
    entry = await _create_entry_with_data(hass, thermostat_data())

    with patch.object(
        EnstoApi, "set_calibration_offset", new_callable=AsyncMock
    ) as write_mock:
        await hass.services.async_call(
            "number",
            "set_value",
            {
                "entity_id": "number.kitchen_room_sensor_calibration",
                "value": 1.5,
            },
            blocking=True,
        )
        await hass.async_block_till_done()

    write_mock.assert_awaited_once_with(1.5)
    assert entry.runtime_data is not None


async def test_set_floor_limit_minimum_keeps_maximum(
    hass: HomeAssistant,
) -> None:
    """Test the floor limit minimum writes both limits."""
    await _create_entry_with_data(hass, thermostat_data())

    with patch.object(
        EnstoApi, "set_floor_limits", new_callable=AsyncMock
    ) as write_mock:
        await hass.services.async_call(
            "number",
            "set_value",
            {
                "entity_id": "number.kitchen_floor_limit_minimum",
                "value": 12,
            },
            blocking=True,
        )
        await hass.async_block_till_done()

    write_mock.assert_awaited_once_with(12.0, 50.0)


async def test_set_floor_limit_maximum_keeps_minimum(
    hass: HomeAssistant,
) -> None:
    """Test the floor limit maximum writes both limits."""
    await _create_entry_with_data(hass, thermostat_data())

    with patch.object(
        EnstoApi, "set_floor_limits", new_callable=AsyncMock
    ) as write_mock:
        await hass.services.async_call(
            "number",
            "set_value",
            {
                "entity_id": "number.kitchen_floor_limit_maximum",
                "value": 40,
            },
            blocking=True,
        )
        await hass.async_block_till_done()

    write_mock.assert_awaited_once_with(5.0, 40.0)


async def test_floor_limit_validation_error_surfaces(
    hass: HomeAssistant,
) -> None:
    """A spec-violating limit pair raises a HomeAssistantError."""
    await _create_entry_with_data(hass, thermostat_data())

    with patch.object(
        EnstoApi,
        "set_floor_limits",
        new_callable=AsyncMock,
        side_effect=ValueError(
            "High floor limit must be at least 8 °C above the low limit"
        ),
    ):
        with pytest.raises(HomeAssistantError, match="at least 8"):
            await hass.services.async_call(
                "number",
                "set_value",
                {
                    "entity_id": "number.kitchen_floor_limit_minimum",
                    "value": 45,
                },
                blocking=True,
            )


async def test_set_power_control_cycle(
    hass: HomeAssistant,
) -> None:
    """Test the power control cycle number writes minutes."""
    await _create_entry_with_data(hass, thermostat_data())

    with patch.object(
        EnstoApi, "set_power_control_cycle", new_callable=AsyncMock
    ) as write_mock:
        await hass.services.async_call(
            "number",
            "set_value",
            {
                "entity_id": "number.kitchen_power_control_cycle",
                "value": 90,
            },
            blocking=True,
        )
        await hass.async_block_till_done()

    write_mock.assert_awaited_once_with(90)


async def test_set_force_percentage(
    hass: HomeAssistant,
) -> None:
    """Test the force output number writes the percentage."""
    await _create_entry_with_data(
        hass,
        thermostat_data(heating_mode=5, target_percentage=80),
    )

    with patch.object(
        EnstoApi, "set_force_percentage", new_callable=AsyncMock
    ) as write_mock:
        await hass.services.async_call(
            "number",
            "set_value",
            {
                "entity_id": "number.kitchen_force_output_percentage",
                "value": 65,
            },
            blocking=True,
        )
        await hass.async_block_till_done()

    write_mock.assert_awaited_once_with(65)


async def test_set_energy_price(
    hass: HomeAssistant,
) -> None:
    """Test the energy price number writes the price."""
    await _create_entry_with_data(hass, thermostat_data())

    with patch.object(
        EnstoApi, "set_energy_price", new_callable=AsyncMock
    ) as write_mock:
        await hass.services.async_call(
            "number",
            "set_value",
            {
                "entity_id": "number.kitchen_energy_price",
                "value": 0.15,
            },
            blocking=True,
        )
        await hass.async_block_till_done()

    write_mock.assert_awaited_once_with(0.15)


async def test_heating_power_and_floor_area_numbers(
    hass: HomeAssistant,
) -> None:
    """Test the heating power and floor area config numbers."""
    await _create_entry_with_data(
        hass,
        thermostat_data(heating_power=270, floor_area=40),
    )

    power = hass.states.get("number.kitchen_heating_power")
    assert power is not None
    assert float(power.state) == 270
    assert power.attributes["unit_of_measurement"] == "W"

    area = hass.states.get("number.kitchen_floor_area")
    assert area is not None
    assert float(area.state) == 40
    assert area.attributes["unit_of_measurement"] == "m²"


async def test_set_heating_power(
    hass: HomeAssistant,
) -> None:
    """Test the heating power number writes to the device."""
    await _create_entry_with_data(hass, thermostat_data(heating_power=270))

    with patch.object(
        EnstoApi, "set_heating_power", new_callable=AsyncMock
    ) as write_mock:
        await hass.services.async_call(
            "number",
            "set_value",
            {"entity_id": "number.kitchen_heating_power", "value": 300},
            blocking=True,
        )
        await hass.async_block_till_done()

    write_mock.assert_awaited_once_with(300)


async def test_set_floor_area(
    hass: HomeAssistant,
) -> None:
    """Test the floor area number writes to the device."""
    await _create_entry_with_data(hass, thermostat_data(floor_area=40))

    with patch.object(
        EnstoApi, "set_floor_area", new_callable=AsyncMock
    ) as write_mock:
        await hass.services.async_call(
            "number",
            "set_value",
            {"entity_id": "number.kitchen_floor_area", "value": 45},
            blocking=True,
        )
        await hass.async_block_till_done()

    write_mock.assert_awaited_once_with(45)


async def test_led_numbers_report_and_write(
    hass: HomeAssistant,
) -> None:
    """Test the LED brightness numbers report state and write one channel."""
    await _create_entry_with_data(hass, thermostat_data())

    red = hass.states.get("number.kitchen_led_red")
    assert red is not None
    assert float(red.state) == 50

    with patch.object(
        EnstoApi, "set_led_brightness", new_callable=AsyncMock
    ) as write_mock:
        await hass.services.async_call(
            "number",
            "set_value",
            {"entity_id": "number.kitchen_led_green", "value": 80},
            blocking=True,
        )
        await hass.async_block_till_done()

    write_mock.assert_awaited_once_with("green", 80)
