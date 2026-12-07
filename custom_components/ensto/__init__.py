
"""Ensto integration."""

import asyncio
import logging
import math
from typing import Any

from bleak import BleakClient, BleakError, BLEDevice
from bleak_retry_connector import establish_connection
from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, CONF_NAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv, device_registry as dr

from . import ensto_helper
from .const import (
    CONF_FLOOR_AREA,
    CONF_HEATING_POWER,
    CONF_RESET_CODE,
    CONF_SENSOR_TYPE,
    CONF_TEMPERATURE_OFFSET,
    DEFAULT_TEMPERATURE_OFFSET,
    DOMAIN,
)
from .coordinator import EnstoBluetoothDeviceCoordinator
from .services import register_device_services

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.CLIMATE,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SWITCH,
    Platform.SELECT,
]

MAX_PAIR_RETRIES = 3
PAIR_RETRY_DELAY = 2
PAIR_TIMEOUT = 30

type EnstoConfigEntry = ConfigEntry[EnstoBluetoothDeviceCoordinator]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(
    hass: HomeAssistant,
    config: dict[str, Any],
) -> bool:
    """Set up the Ensto integration."""
    #Use method from services.py
    await register_device_services(hass)
    return True


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EnstoConfigEntry,
) -> None:
    """Set up an Ensto thermostat."""
    address = entry.data.get(CONF_ADDRESS)

    if not isinstance(address, str) or not address:
        raise ConfigEntryError("Missing Bluetooth address")

    address = address.upper()

    ble_device = bluetooth.async_ble_device_from_address(
        hass,
        address,
        connectable=True,
    )

    if ble_device is None:
        raise ConfigEntryNotReady(
            f"Ensto thermostat {address} is not currently available "
            "as a connectable Bluetooth device"
        )

    device_registry = dr.async_get(hass)
    device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, address)},
        name=ble_device.name or entry.title,
        manufacturer="Ensto",
        model="Bluetooth thermostat",
    )

    reset_code = entry.data.get(CONF_RESET_CODE)

    if not reset_code:
        reset_code = await _pair_device_and_update_reset_code(
            hass,
            entry,
            ble_device,
        )

    temperature_offset = _get_temperature_offset(entry)

    device_config = {
        CONF_NAME: ble_device.name or entry.title,
        CONF_ADDRESS: address,
        CONF_RESET_CODE: reset_code,
        CONF_TEMPERATURE_OFFSET: temperature_offset,
        CONF_HEATING_POWER: entry.options.get(CONF_HEATING_POWER),
        CONF_FLOOR_AREA: entry.options.get(CONF_FLOOR_AREA),
        CONF_SENSOR_TYPE: entry.options.get(CONF_SENSOR_TYPE),
    }

    coordinator = EnstoBluetoothDeviceCoordinator(
        hass,
        entry,
        device_config,
    )

    # Verify communication before creating entities.
    # This will also load and persist initial connection state
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator

    options_snapshot: dict[str, Any] = dict(entry.options)

    async def _async_update_listener(hass: HomeAssistant, entry: EnstoConfigEntry) -> None:
        """Apply option changes to the running coordinator without a reload."""
        nonlocal options_snapshot
        if dict(entry.options) == options_snapshot:
            return  # entry.data changed (coordinator state save), not options
        options_snapshot = dict(entry.options)
        offset = _get_temperature_offset(entry)
        coordinator.temperature_offset = offset
        coordinator.apply_options(entry.options)
        _LOGGER.debug(
            "Options updated: temperature_offset=%s, heating_power=%s, "
            "floor_area=%s, sensor_type=%s",
            offset,
            entry.options.get(CONF_HEATING_POWER),
            entry.options.get(CONF_FLOOR_AREA),
            entry.options.get(CONF_SENSOR_TYPE),
        )

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    await hass.config_entries.async_forward_entry_setups(
        entry,
        PLATFORMS,
    )

    return True


async def async_unload_entry(
    hass: HomeAssistant,
    entry: EnstoConfigEntry,
) -> None:
    """Unload an Ensto config entry."""
    await hass.config_entries.async_unload_platforms(
        entry,
        PLATFORMS,
    )

    return True


def _get_temperature_offset(
    entry: EnstoConfigEntry,
) -> float:
    """Get the configured temperature offset."""
    value = entry.options.get(
        CONF_TEMPERATURE_OFFSET,
        DEFAULT_TEMPERATURE_OFFSET,
    )

    try:
        offset = float(value)
    except (TypeError, ValueError):
        _LOGGER.warning(
            "Invalid temperature offset for %s; using default",
            entry.title,
        )
        return float(DEFAULT_TEMPERATURE_OFFSET)

    if not math.isfinite(offset):
        _LOGGER.warning(
            "Non-finite temperature offset for %s; using default",
            entry.title,
        )
        return float(DEFAULT_TEMPERATURE_OFFSET)

    return offset


async def _pair_device_and_update_reset_code(
    hass: HomeAssistant,
    entry: EnstoConfigEntry,
    ble_device: BLEDevice,
) -> str:
    """Pair with the thermostat using BleakClient context manager."""
    last_error: Exception | None = None
    device_name = ble_device.name or entry.title

    for attempt in range(1, MAX_PAIR_RETRIES + 1):
        try:
            # Step 1: Await the connection
            client = await establish_connection(
                BleakClient,
                ble_device,
                device_name,
                max_attempts=1,
                timeout=PAIR_TIMEOUT,
            )

            # Step 2: Use async with on the connected client
            async with client:
                if not client.is_connected:
                    raise BleakError("Bluetooth connection was not established")

                await client.pair()

                reset_code_bytes = await ensto_helper.read_reset_key(client)

                # Decode reset key (4 bytes)
                reset_code_values = list(reset_code_bytes[:4])
                reset_code = ",".join(str(value) for value in reset_code_values)

                if not reset_code:
                    raise BleakError("Thermostat returned an empty reset code")

                hass.config_entries.async_update_entry(
                    entry,
                    data={
                        **entry.data,
                        CONF_RESET_CODE: reset_code,
                    },
                )

                _LOGGER.info(
                    "Retrieved and saved Ensto reset code for %s",
                    device_name,
                )

                return reset_code

        except asyncio.CancelledError:
            raise

        except Exception as err:
            last_error = err
            _LOGGER.warning(
                "Pairing attempt %d/%d failed for %s: %s",
                attempt,
                MAX_PAIR_RETRIES,
                device_name,
                err,
            )

            if attempt < MAX_PAIR_RETRIES:
                await asyncio.sleep(PAIR_RETRY_DELAY)

    raise ConfigEntryNotReady(
        f"Could not pair with Ensto thermostat {device_name}"
    ) from last_error