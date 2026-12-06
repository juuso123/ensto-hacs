"""Config flow for Ensto integration."""
from __future__ import annotations

from collections.abc import Iterable
import logging
from typing import Any

from homeassistant.components.bluetooth import async_discovered_service_info
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import callback
from homeassistant.data_entry_flow import AbortFlow
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import selector
from homeassistant.helpers.device_registry import format_mac
import voluptuous as vol

from .const import (
    CONF_EXTERNAL_HUMIDITY_ENTITY,
    CONF_EXTERNAL_TEMP_ENTITY,
    CONF_HEATING_MODE,
    CONF_TEMPERATURE_OFFSET,
    DEFAULT_TEMPERATURE_OFFSET,
    DOMAIN,
    ENSTO_MANUFACTURER_ID,
    HEATING_MODES,
    MODE_BY_VALUE,
)
from .ensto_api import EnstoError
from .models import DiscoveryInfo

_LOGGER = logging.getLogger(__name__)


class EnstoConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle config flows for Ensto."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the config flow."""
        self._discovered_advs: dict[str, DiscoveryInfo] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlowHandler:
        """Get the options flow for this handler."""
        return OptionsFlowHandler()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle user initialized flow."""
        errors: dict[str, str] = {}
        if user_input is not None:
            address = user_input[CONF_ADDRESS]

            if address not in self._discovered_advs:
                errors["base"] = "not_found"
            else:
                info = self._discovered_advs[address]

                # Validate unique_id format
                unique_id = format_mac(info.address)
                if not unique_id or len(unique_id) == 0:
                    errors["base"] = "invalid_device_id"
                else:
                    await self.async_set_unique_id(
                        unique_id, raise_on_progress=False
                    )
                    self._abort_if_unique_id_configured()

                    data = {CONF_ADDRESS: info.address}
                    for key in (
                        CONF_EXTERNAL_TEMP_ENTITY,
                        CONF_EXTERNAL_HUMIDITY_ENTITY,
                    ):
                        if value := user_input.get(key):
                            data[key] = value

                    return self.async_create_entry(
                        title=f"{info.name} ({info.address})",
                        data=data,
                    )

        # Show scanning screen first
        if not self._discovered_advs:
            return await self.async_step_scan()

        device_list = {
            address: f"{info.name} ({address}, RSSI {info.rssi})"
            for address, info  in self._discovered_advs.items()
        }
        
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ADDRESS): vol.In(device_list),
                    vol.Optional(
                        CONF_EXTERNAL_TEMP_ENTITY
                    ): selector.EntitySelector(
                        selector.EntitySelectorConfig(domain="sensor")
                    ),
                    vol.Optional(
                        CONF_EXTERNAL_HUMIDITY_ENTITY
                    ): selector.EntitySelector(
                        selector.EntitySelectorConfig(domain="sensor")
                    ),
                }
            ),
            errors=errors,
        )

    async def async_step_scan(self, user_input=None):
        """Show device scanning progress."""
        _LOGGER.debug("Start discovering devices")
        await self._async_discover_devices()
        return await self.async_step_user()

    async def _discover_bluetooth_devices(self)-> Iterable[DiscoveryInfo]:
        """Scan for Bluetooth devices and discover their advertisements."""
        _LOGGER.debug("Start discovery of bluetooth devices")
        devices: list[DiscoveryInfo] = []

        _LOGGER.debug("Starting read values")
        try:
            for info in async_discovered_service_info(self.hass):
                device = info.device
                adv = info.advertisement
                devices.append(
                    DiscoveryInfo(
                        rssi=info.rssi or adv.rssi or -999,
                        name=device.name or adv.local_name or "Unknown",
                        address=device.address,
                        service_uuids=adv.service_uuids or [],
                        manufacturer_data=adv.manufacturer_data or {},
                    )
                )
            return devices
        except Exception:
            _LOGGER.debug("Failed reading discovered_devices_and_advertisement_data, falling back", exc_info=True)
        
        return devices

    async def _async_discover_devices(self) -> None:
        """Discover Ensto devices."""
        current_addresses = {
            format_mac(addr) for addr in self._async_current_ids()
        }
        for discovery_info in await self._discover_bluetooth_devices():
            address = discovery_info.address
            
            if (
                format_mac(address) in current_addresses
                or address in self._discovered_advs
            ):
                continue

            # Check manufacturer data
            md = discovery_info.manufacturer_data.get(ENSTO_MANUFACTURER_ID)
            if md is None:
                continue
            _LOGGER.debug("Ensto device %s discovered",address)
            if len(md) < 10:
                continue
            
            # Parse model number from manufacturer data
            try:
                # Format: "ModelNumber;PAIRINGFLAG;MASTERFLAG;"
                data_str = md.decode('ascii')
                model_number = data_str.split(';')[0]
                if model_number not in ("ELTE6-BT", "ECO16-BT"):
                    _LOGGER.debug("Skipping non-thermostat Ensto device: %s", model_number)
                    continue
            except (UnicodeDecodeError, IndexError):
                continue

            # Add filter for when in pairing mode
            try:
                pairing = int(md[9:10].decode())
            except (UnicodeDecodeError, IndexError, ValueError):
                continue
            _LOGGER.debug("Pairing = %i",pairing)
            if pairing != 1:
                continue
            _LOGGER.debug("Ensto device %s discovered",address)
            self._discovered_advs[address] = discovery_info

        if not self._discovered_advs:
            _LOGGER.warning("No Ensto devices found")
            raise AbortFlow("no_devices_found")

class OptionsFlowHandler(OptionsFlow):
    """Handle the options flow for the component."""

    def _current_heating_mode(self) -> str | None:
        """Return the heating mode currently active on the thermostat."""
        coordinator = getattr(self.config_entry, "runtime_data", None)
        if coordinator is None or coordinator.data is None:
            return None
        return MODE_BY_VALUE.get(coordinator.data.heating_mode)

    def _options_schema(self) -> vol.Schema:
        """Build the options form schema."""
        return vol.Schema(
            {
                vol.Optional(
                    CONF_TEMPERATURE_OFFSET,
                    default=self.config_entry.options.get(
                        CONF_TEMPERATURE_OFFSET, DEFAULT_TEMPERATURE_OFFSET
                    ),
                ): vol.All(vol.Coerce(float), vol.Range(min=-10, max=10)),
                vol.Optional(
                    CONF_HEATING_MODE,
                    description={"suggested_value": self._current_heating_mode()},
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            selector.SelectOptionDict(value=value, label=value.capitalize())
                            for value in HEATING_MODES
                        ]
                    )
                ),
                vol.Optional(
                    CONF_EXTERNAL_TEMP_ENTITY,
                    description={
                        "suggested_value": self.config_entry.options.get(
                            CONF_EXTERNAL_TEMP_ENTITY,
                            self.config_entry.data.get(
                                CONF_EXTERNAL_TEMP_ENTITY
                            ),
                        )
                    },
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
                vol.Optional(
                    CONF_EXTERNAL_HUMIDITY_ENTITY,
                    description={
                        "suggested_value": self.config_entry.options.get(
                            CONF_EXTERNAL_HUMIDITY_ENTITY,
                            self.config_entry.data.get(
                                CONF_EXTERNAL_HUMIDITY_ENTITY
                            ),
                        )
                    },
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
            }
        )

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show options form."""
        errors: dict[str, str] = {}

        if user_input is not None:
            new_mode = user_input.pop(CONF_HEATING_MODE, None)
            if new_mode is not None and new_mode != self._current_heating_mode():
                coordinator = getattr(self.config_entry, "runtime_data", None)
                if coordinator is None:
                    errors["base"] = "cannot_set_heating_mode"
                else:
                    try:
                        await coordinator.async_perform_action(
                            "set_heating_mode",
                            HEATING_MODES[new_mode],
                        )
                    except (EnstoError, HomeAssistantError) as err:
                        _LOGGER.warning(
                            "Could not set heating mode for %s: %s",
                            self.config_entry.title,
                            err,
                        )
                        errors["base"] = "cannot_set_heating_mode"
            if not errors:
                # The flow manager applies this to config_entry.options itself.
                return self.async_create_entry(title="", data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=self._options_schema(),
            errors=errors,
        )