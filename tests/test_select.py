"""Tests for the Ensto select platform."""
from __future__ import annotations

from unittest.mock import AsyncMock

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


def _select(hass: HomeAssistant):
    """Get the Ensto heating mode select entity."""
    return hass.states.get("select.kitchen_heating_mode")


async def test_select_entity_created(hass: HomeAssistant) -> None:
    """Test the heating mode select entity is created with options."""
    await _setup(hass, {"heating_mode": 2})

    state = _select(hass)
    assert state is not None
    assert state.state == "room"
    assert state.attributes["options"] == [
        "floor",
        "room",
        "combination",
        "power",
        "force",
    ]


async def test_select_reflects_floor_mode(hass: HomeAssistant) -> None:
    """Test the select shows the active heating mode from the thermostat."""
    await _setup(hass, {"heating_mode": 1})

    assert _select(hass).state == "floor"


async def test_select_unknown_mode(hass: HomeAssistant) -> None:
    """Test the select state is unknown without a heating mode reading."""
    await _setup(hass, {"heating_mode": None})

    assert _select(hass).state == "unknown"


async def test_select_option_writes_heating_mode(
    hass: HomeAssistant,
) -> None:
    """Test selecting an option writes the heating mode and refreshes."""
    entry = await _setup(hass, {"heating_mode": 2})
    coordinator = entry.runtime_data

    api_mode_mock = AsyncMock(return_value=True)
    coordinator._api.set_heating_mode = api_mode_mock
    refresh_mock = AsyncMock()
    coordinator.async_request_refresh = refresh_mock

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.kitchen_heating_mode", "option": "floor"},
        blocking=True,
    )

    api_mode_mock.assert_awaited_once_with(1)
    refresh_mock.assert_awaited_once()
