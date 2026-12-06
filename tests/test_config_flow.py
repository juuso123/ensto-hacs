"""Tests for the Ensto config flow."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry
import voluptuous as vol

from custom_components.ensto.const import (
    CONF_HEATING_MODE,
    CONF_RESET_CODE,
    CONF_TEMPERATURE_OFFSET,
    DEFAULT_TEMPERATURE_OFFSET,
    DOMAIN,
    ENSTO_MANUFACTURER_ID,
)
from custom_components.ensto.ensto_api import EnstoError

from .conftest import (
    ADDRESS,
    NORMALIZED_ADDRESS,
    RESET_CODE,
    mock_ble_device,
    patch_api_get_data,
    patch_bluetooth_device,
    thermostat_data,
)

DEVICE_NAME = "Living room"
PAIRING_MANUFACTURER_DATA = {ENSTO_MANUFACTURER_ID: b"ELTE6-BT;1;1;"}


def _service_info(
    address: str = ADDRESS,
    name: str = DEVICE_NAME,
    rssi: int = -58,
    manufacturer_data: dict[int, bytes] | None = None,
) -> SimpleNamespace:
    """Create a fake BluetoothServiceInfoBleak."""
    if manufacturer_data is None:
        manufacturer_data = PAIRING_MANUFACTURER_DATA
    return SimpleNamespace(
        rssi=rssi,
        device=SimpleNamespace(name=name, address=address),
        advertisement=SimpleNamespace(
            rssi=rssi,
            local_name=name,
            service_uuids=[],
            manufacturer_data=manufacturer_data,
        ),
    )


def _patch_discovery(service_infos: list[SimpleNamespace]) -> Any:
    """Patch the bluetooth discovery used by the config flow."""
    return patch(
        "custom_components.ensto.config_flow.async_discovered_service_info",
        return_value=iter(service_infos),
    )


async def _start_user_flow(
    hass: HomeAssistant, service_infos: list[SimpleNamespace]
) -> dict[str, Any]:
    """Start a user config flow with the given discovered devices."""
    with _patch_discovery(service_infos):
        return await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )


async def test_user_flow_shows_discovered_devices(hass: HomeAssistant) -> None:
    """Test that the flow shows a form with discovered thermostats."""
    result = await _start_user_flow(hass, [_service_info()])

    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "user"
    schema_key = vol.Required(CONF_ADDRESS)
    assert schema_key in result["data_schema"].schema
    devices = result["data_schema"].schema[schema_key].container
    assert list(devices) == [ADDRESS]
    assert DEVICE_NAME in devices[ADDRESS]


async def test_user_flow_no_devices_aborts(hass: HomeAssistant) -> None:
    """Test that the flow aborts when no thermostats are found."""
    result = await _start_user_flow(hass, [])

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "no_devices_found"


async def test_user_flow_skips_non_ensto_devices(hass: HomeAssistant) -> None:
    """Test that devices without Ensto manufacturer data are ignored."""
    result = await _start_user_flow(
        hass,
        [_service_info(manufacturer_data={65535: b"SOMETHING"})],
    )

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "no_devices_found"


async def test_user_flow_skips_device_not_pairing(hass: HomeAssistant) -> None:
    """Test that devices not in pairing mode are ignored."""
    result = await _start_user_flow(
        hass,
        [
            _service_info(
                manufacturer_data={ENSTO_MANUFACTURER_ID: b"ELTE6-BT;0;1;"}
            )
        ],
    )

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "no_devices_found"


async def test_user_flow_creates_entry(hass: HomeAssistant) -> None:
    """Test that selecting a thermostat creates a config entry."""
    result = await _start_user_flow(hass, [_service_info()])

    with patch(
        "custom_components.ensto.async_setup_entry", return_value=True
    ) as mock_setup_entry:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ADDRESS: ADDRESS}
        )
        await hass.async_block_till_done()

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["title"] == f"{DEVICE_NAME} ({ADDRESS})"
    assert result["data"] == {CONF_ADDRESS: ADDRESS}

    assert len(mock_setup_entry.mock_calls) == 1

    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.unique_id == NORMALIZED_ADDRESS
    assert entry.data == {CONF_ADDRESS: ADDRESS}


async def test_user_flow_stores_external_sensor_entities(
    hass: HomeAssistant,
) -> None:
    """Test that external sensor entities are stored in the entry data."""
    result = await _start_user_flow(hass, [_service_info()])

    with patch(
        "custom_components.ensto.async_setup_entry", return_value=True
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_ADDRESS: ADDRESS,
                "external_temperature_entity": "sensor.external_temp",
                "external_humidity_entity": "sensor.external_hum",
            },
        )
        await hass.async_block_till_done()

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"] == {
        CONF_ADDRESS: ADDRESS,
        "external_temperature_entity": "sensor.external_temp",
        "external_humidity_entity": "sensor.external_hum",
    }


async def test_user_flow_already_configured_aborts(hass: HomeAssistant) -> None:
    """Test that an already configured thermostat is not offered again."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=NORMALIZED_ADDRESS,
        data={CONF_ADDRESS: ADDRESS},
    )
    entry.add_to_hass(hass)

    result = await _start_user_flow(hass, [_service_info()])

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "no_devices_found"


async def test_options_flow_sets_temperature_offset(
    hass: HomeAssistant,
) -> None:
    """Test that the options flow stores the temperature offset."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=NORMALIZED_ADDRESS,
        data={CONF_ADDRESS: ADDRESS},
        options={},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "init"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={CONF_TEMPERATURE_OFFSET: 5}
    )
    await hass.async_block_till_done()

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options == {CONF_TEMPERATURE_OFFSET: 5.0}


async def test_options_flow_sets_external_sensor_entities(
    hass: HomeAssistant,
) -> None:
    """Test that the options flow stores the external sensor entities."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=NORMALIZED_ADDRESS,
        data={CONF_ADDRESS: ADDRESS},
        options={},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == FlowResultType.FORM

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={
            CONF_TEMPERATURE_OFFSET: 2,
            "external_temperature_entity": "sensor.external_temp",
            "external_humidity_entity": "sensor.external_hum",
        },
    )
    await hass.async_block_till_done()

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options == {
        CONF_TEMPERATURE_OFFSET: 2.0,
        "external_temperature_entity": "sensor.external_temp",
        "external_humidity_entity": "sensor.external_hum",
    }


async def test_options_flow_defaults_to_default_offset(
    hass: HomeAssistant,
) -> None:
    """Test that the options form is prefilled with the default offset."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=NORMALIZED_ADDRESS,
        data={CONF_ADDRESS: ADDRESS},
        options={},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    schema = result["data_schema"].schema
    key = next(
        k for k in schema if getattr(k, "schema", None) == CONF_TEMPERATURE_OFFSET
    )
    default = key.default() if callable(key.default) else key.default
    assert default == DEFAULT_TEMPERATURE_OFFSET


async def _setup_loaded_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Set up a loaded Ensto entry with mocked device data."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=NORMALIZED_ADDRESS,
        data={CONF_ADDRESS: ADDRESS, CONF_RESET_CODE: RESET_CODE},
        options={},
    )
    entry.add_to_hass(hass)
    with (
        patch_bluetooth_device(mock_ble_device()),
        patch_api_get_data(thermostat_data(heating_mode=1)),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


def _heating_mode_key(result: dict[str, Any]) -> Any:
    """Find the heating mode marker in an options flow schema."""
    return next(
        key
        for key in result["data_schema"].schema
        if getattr(key, "schema", None) == CONF_HEATING_MODE
    )


async def test_options_flow_suggests_current_heating_mode(
    hass: HomeAssistant,
) -> None:
    """Test the options form suggests the mode active on the thermostat."""
    entry = await _setup_loaded_entry(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == FlowResultType.FORM

    key = _heating_mode_key(result)
    assert key.description["suggested_value"] == "floor"


async def test_options_flow_sets_heating_mode(hass: HomeAssistant) -> None:
    """Test choosing a new heating mode writes it to the thermostat."""
    entry = await _setup_loaded_entry(hass)
    coordinator = entry.runtime_data
    coordinator.async_perform_action = AsyncMock()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={CONF_HEATING_MODE: "room"},
    )
    await hass.async_block_till_done()

    assert result["type"] == FlowResultType.CREATE_ENTRY
    coordinator.async_perform_action.assert_awaited_once_with(
        "set_heating_mode", 2
    )
    assert CONF_HEATING_MODE not in entry.options


async def test_options_flow_skips_write_for_current_mode(
    hass: HomeAssistant,
) -> None:
    """Test no write happens when the selected mode is already active."""
    entry = await _setup_loaded_entry(hass)
    coordinator = entry.runtime_data
    coordinator.async_perform_action = AsyncMock()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={CONF_HEATING_MODE: "floor"},
    )
    await hass.async_block_till_done()

    assert result["type"] == FlowResultType.CREATE_ENTRY
    coordinator.async_perform_action.assert_not_awaited()


async def test_options_flow_heating_mode_write_error(
    hass: HomeAssistant,
) -> None:
    """Test a failed write shows an error and saves nothing."""
    entry = await _setup_loaded_entry(hass)
    coordinator = entry.runtime_data
    coordinator.async_perform_action = AsyncMock(side_effect=EnstoError("boom"))

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={CONF_HEATING_MODE: "room"},
    )
    await hass.async_block_till_done()

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_set_heating_mode"}
