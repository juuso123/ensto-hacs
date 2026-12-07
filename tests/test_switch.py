"""Tests for the Ensto switch platform."""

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


async def test_config_switches_report_device_values(
    hass: HomeAssistant,
) -> None:
    """Test the config switch entities report the device-stored states."""
    await _create_entry_with_data(hass, thermostat_data())

    child_lock = hass.states.get("switch.kitchen_child_lock")
    assert child_lock is not None
    assert child_lock.state == "off"

    adaptive = hass.states.get("switch.kitchen_adaptive_control")
    assert adaptive is not None
    assert adaptive.state == "on"


async def test_config_switches_are_config_category(
    hass: HomeAssistant,
) -> None:
    """The device-setting switches are configuration entities."""
    entry = await _create_entry_with_data(hass, thermostat_data())

    entity_registry = er.async_get(hass)
    categories = {
        entity_entry.unique_id: entity_entry.entity_category
        for entity_entry in er.async_entries_for_config_entry(
            entity_registry, entry.entry_id
        )
        if entity_entry.domain == "switch"
    }

    assert categories[f"{ADDRESS}_child_lock"] is EntityCategory.CONFIG
    assert categories[f"{ADDRESS}_adaptive_control"] is EntityCategory.CONFIG


async def test_child_lock_switch_turns_on(
    hass: HomeAssistant,
) -> None:
    """Test turning the child lock switch on writes to the device."""
    await _create_entry_with_data(hass, thermostat_data(child_lock=False))

    with patch.object(
        EnstoApi, "set_child_lock", new_callable=AsyncMock
    ) as write_mock:
        await hass.services.async_call(
            "switch",
            "turn_on",
            {"entity_id": "switch.kitchen_child_lock"},
            blocking=True,
        )
        await hass.async_block_till_done()

    write_mock.assert_awaited_once_with(True)


async def test_adaptive_control_switch_turns_off(
    hass: HomeAssistant,
) -> None:
    """Test turning the adaptive control switch off writes to the device."""
    await _create_entry_with_data(hass, thermostat_data(adaptive_control=True))

    with patch.object(
        EnstoApi, "set_adaptive_control", new_callable=AsyncMock
    ) as write_mock:
        await hass.services.async_call(
            "switch",
            "turn_off",
            {"entity_id": "switch.kitchen_adaptive_control"},
            blocking=True,
        )
        await hass.async_block_till_done()

    write_mock.assert_awaited_once_with(False)


async def test_switch_unavailable_when_device_value_missing(
    hass: HomeAssistant,
) -> None:
    """The switches are unavailable when the device does not report state."""
    await _create_entry_with_data(
        hass,
        thermostat_data(child_lock=None, adaptive_control=None),
    )

    assert hass.states.get("switch.kitchen_child_lock").state == "unavailable"
    assert (
        hass.states.get("switch.kitchen_adaptive_control").state
        == "unavailable"
    )


async def test_daylight_saving_switch_turns_off(
    hass: HomeAssistant,
) -> None:
    """Test turning the day-light saving switch off writes to the device."""
    await _create_entry_with_data(hass, thermostat_data(dst_enabled=True))

    state = hass.states.get("switch.kitchen_day_light_saving")
    assert state is not None
    assert state.state == "on"

    with patch.object(
        EnstoApi, "set_daylight_saving", new_callable=AsyncMock
    ) as write_mock:
        await hass.services.async_call(
            "switch",
            "turn_off",
            {"entity_id": "switch.kitchen_day_light_saving"},
            blocking=True,
        )
        await hass.async_block_till_done()

    write_mock.assert_awaited_once_with(False)
