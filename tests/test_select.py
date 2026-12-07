"""Tests for the Ensto select platform."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant.const import CONF_ADDRESS, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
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


async def test_selects_report_device_values(
    hass: HomeAssistant,
) -> None:
    """Test the select entities report the device-stored values."""
    await _create_entry_with_data(
        hass,
        thermostat_data(sensor_type_name="47kOhm", energy_currency=1),
    )

    sensor_type = hass.states.get("select.kitchen_floor_sensor_type")
    assert sensor_type is not None
    assert sensor_type.state == "47kOhm"
    assert "10kOhm" in sensor_type.attributes["options"]

    currency = hass.states.get("select.kitchen_energy_currency")
    assert currency is not None
    assert currency.state == "EUR"


async def test_selects_are_config_category(
    hass: HomeAssistant,
) -> None:
    """The device-setting selects are configuration entities."""
    entry = await _create_entry_with_data(hass, thermostat_data())

    entity_registry = er.async_get(hass)
    categories = {
        entity_entry.unique_id: entity_entry.entity_category
        for entity_entry in er.async_entries_for_config_entry(
            entity_registry, entry.entry_id
        )
        if entity_entry.domain == "select"
    }

    assert categories[f"{ADDRESS}_sensor_type_name"] is EntityCategory.CONFIG
    assert categories[f"{ADDRESS}_energy_currency"] is EntityCategory.CONFIG


async def test_select_floor_sensor_type(
    hass: HomeAssistant,
) -> None:
    """Test selecting a floor sensor type writes to the device."""
    await _create_entry_with_data(
        hass, thermostat_data(sensor_type_name="10kOhm")
    )

    with patch.object(
        EnstoApi, "set_floor_sensor_type", new_callable=AsyncMock
    ) as write_mock:
        await hass.services.async_call(
            "select",
            "select_option",
            {
                "entity_id": "select.kitchen_floor_sensor_type",
                "option": "47kOhm",
            },
            blocking=True,
        )
        await hass.async_block_till_done()

    write_mock.assert_awaited_once_with("47kOhm")


async def test_select_energy_currency(
    hass: HomeAssistant,
) -> None:
    """Test selecting an energy currency writes to the device."""
    await _create_entry_with_data(hass, thermostat_data())

    with patch.object(
        EnstoApi, "set_energy_currency", new_callable=AsyncMock
    ) as write_mock:
        await hass.services.async_call(
            "select",
            "select_option",
            {
                "entity_id": "select.kitchen_energy_currency",
                "option": "USD",
            },
            blocking=True,
        )
        await hass.async_block_till_done()

    write_mock.assert_awaited_once_with("USD")


async def test_select_unavailable_for_unknown_device_value(
    hass: HomeAssistant,
) -> None:
    """A device value outside the option list shows as unavailable."""
    await _create_entry_with_data(
        hass,
        thermostat_data(sensor_type_name="Unknown (9)", energy_currency=99),
    )

    assert (
        hass.states.get("select.kitchen_floor_sensor_type").state
        == "unavailable"
    )
    assert (
        hass.states.get("select.kitchen_energy_currency").state
        == "unavailable"
    )
