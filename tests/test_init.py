"""Tests for the Ensto integration setup and unload."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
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


async def test_setup_creates_entry_device_and_coordinator(
    hass: HomeAssistant,
) -> None:
    """Test successful setup registers the device and coordinator."""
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

    assert entry.state is ConfigEntryState.LOADED

    coordinator = entry.runtime_data
    assert coordinator is not None
    assert coordinator.address == ADDRESS
    assert coordinator.data.room_temperature == 20.5

    device_registry = dr.async_get(hass)
    device = device_registry.async_get_device(
        identifiers={(DOMAIN, ADDRESS)}
    )
    assert device is not None
    linked_entry_id = getattr(device, "config_entry_id", None)
    if linked_entry_id is None:
        linked_entry_id = device.primary_config_entry
    assert linked_entry_id == entry.entry_id
    assert device.name == DEVICE_NAME
    assert device.manufacturer == "Ensto"
    assert device.model == "Bluetooth thermostat"


async def test_setup_persists_connection_state(
    hass: HomeAssistant,
) -> None:
    """Test that a successful update persists the connection state."""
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

    assert entry.data.get("connected") is True
    assert entry.data.get("connection_fail_count") == 0


async def test_setup_retries_when_device_unavailable(
    hass: HomeAssistant,
) -> None:
    """Test that setup retries when the thermostat is not reachable."""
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

    with patch_bluetooth_device(None):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_error_on_missing_address(
    hass: HomeAssistant,
) -> None:
    """Test that setup fails when the address is missing."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=DEVICE_NAME,
        data={},
        unique_id=NORMALIZED_ADDRESS,
    )
    entry.add_to_hass(hass)

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_ERROR


async def test_unload_entry(
    hass: HomeAssistant,
) -> None:
    """Test unloading removes the platforms."""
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
    assert entry.state is ConfigEntryState.LOADED

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.NOT_LOADED

    entity_ids = hass.states.async_entity_ids("sensor") + hass.states.async_entity_ids(
        "binary_sensor"
    )
    assert entity_ids
    for entity_id in entity_ids:
        state = hass.states.get(entity_id)
        assert state is None or state.state == "unavailable"
