"""Ensto services."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.ratelimit import KeyedRateLimit
from homeassistant.util import dt as dt_util
import voluptuous as vol

from .const import (
    ATTR_DATE_FROM,
    ATTR_DATE_TO,
    ATTR_ENABLED,
    ATTR_OFFSET_TEMPERATURE,
    DOMAIN,
    SERVICE_BOOST,
    SERVICE_INFORMATION,
    SERVICE_SET_VACATION,
)
from .coordinator import EnstoBluetoothDeviceCoordinator
from .ensto_api import EnstoError

_LOGGER = logging.getLogger(__name__)

# =============================================================================
# RATE LIMITING USING HA'S KeyedRateLimit
# =============================================================================
# Rate limit: 1 call per 5 seconds per device
_RATE_LIMIT_SECONDS = 5.0

# Will be initialized per hass instance
_rate_limiter: KeyedRateLimit | None = None

def _get_rate_limiter(hass: HomeAssistant) -> KeyedRateLimit:
    """Get or create the rate limiter instance."""
    global _rate_limiter
    if _rate_limiter is None:
        _rate_limiter = KeyedRateLimit(hass)
    return _rate_limiter

async def _check_rate_limit(
    hass: HomeAssistant,
    device_id: str,
) -> None:
    """Check rate limit and raise error if exceeded.

    Uses HA's KeyedRateLimit to track per-device calls.
    """
    rate_limiter = _get_rate_limiter(hass)
    now = dt_util.utcnow()

    # Check if we're currently rate limited
    if rate_limiter.async_has_timer(device_id):
        last_triggered = rate_limiter._last_triggered.get(device_id, 0)
        wait_time = (_RATE_LIMIT_SECONDS - (now - last_triggered))
        raise HomeAssistantError(
            f"Rate limit exceeded for {device_id}. "
            f"Please wait {wait_time:.1f} seconds before calling again."
        )

    # Mark as triggered (will be called after action completes)
    rate_limiter.async_triggered(device_id, now)

# Preserve the existing list-based device_id format.
DEVICE_ID_SCHEMA = vol.All(
    cv.ensure_list,
    [cv.string],
    vol.Length(min=1, max=1),
)

# Schema for boost service
BOOST_SCHEMA = vol.Schema(
    {
        vol.Required("device_id"): DEVICE_ID_SCHEMA,
        vol.Required("boost_enabled"): cv.boolean,
        vol.Optional("temperature_offset_degrees"): vol.Coerce(float),
        vol.Optional("setpoint_minutes"): vol.Coerce(int),
    }
)

# Schema for information service
INFORMATION_SCHEMA = vol.Schema(
    {
        vol.Required("device_id"): DEVICE_ID_SCHEMA,
    }
)

# Schema for vacation service
VACATION_SCHEMA = vol.Schema(
    {
        vol.Required("device_id"): DEVICE_ID_SCHEMA,
        vol.Required(ATTR_DATE_FROM): cv.datetime,
        vol.Required(ATTR_DATE_TO): cv.datetime,
        vol.Optional(
            ATTR_OFFSET_TEMPERATURE, default=0.0
        ): vol.All(vol.Coerce(float), vol.Range(min=-50.0, max=50.0)),
        vol.Optional(ATTR_ENABLED, default=True): cv.boolean,
    }
)

def _get_coordinator(
    hass: HomeAssistant,
    device_id: str,
) -> tuple[EnstoBluetoothDeviceCoordinator, ConfigEntry]:
    """Get the loaded Ensto coordinator and config entry for a device."""
    device_registry = dr.async_get(hass)
    device = device_registry.async_get(device_id)
    entry_id = getattr(device, "config_entry_id", None) if device else None
    if entry_id is None and device is not None:
        entry_id = device.primary_config_entry
    if not entry_id:
        raise HomeAssistantError(f"Device {device_id} not found")

    config_entry = hass.config_entries.async_get_entry(entry_id)
    if config_entry is None or config_entry.domain != DOMAIN:
        raise HomeAssistantError(
            f"Device {device_id} has no Ensto config entry"
        )
    if config_entry.state is not ConfigEntryState.LOADED:
        raise HomeAssistantError(f"Device {device_id} is not loaded")

    coordinator = config_entry.runtime_data
    return coordinator, config_entry

async def register_device_services(
    hass: HomeAssistant,
) -> None:
    """Register Ensto services."""

    async def async_handle_set_boost(call: ServiceCall) -> None:
        """Handle the boost service."""
        await handle_set_boost(hass, call)

    async def async_handle_get_information(
        call: ServiceCall,
    ) -> ServiceResponse:
        """Handle the information service."""
        return await handle_get_information(hass, call)

    async def async_handle_set_vacation(call: ServiceCall) -> None:
        """Handle the vacation service."""
        await handle_set_vacation(hass, call)

    hass.services.async_register(
        DOMAIN,
        SERVICE_BOOST,
        async_handle_set_boost,
        schema=BOOST_SCHEMA,
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_INFORMATION,
        async_handle_get_information,
        schema=INFORMATION_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_VACATION,
        async_handle_set_vacation,
        schema=VACATION_SCHEMA,
    )

    _LOGGER.debug(
        "Registered Ensto services: %s, %s, %s",
        SERVICE_BOOST,
        SERVICE_INFORMATION,
        SERVICE_SET_VACATION,
    )

async def handle_set_boost(
    hass: HomeAssistant,
    call: ServiceCall,
) -> None:
    """Enable or disable thermostat boost."""
    device_id = call.data["device_id"][0]

    #Use Home Assistant's built-in rate limiting
    await _check_rate_limit(hass, device_id)

    try:
        coordinator, entry = _get_coordinator(hass, device_id)
    except Exception as err:
        raise HomeAssistantError(
            f"Device {device_id} not found or not loaded: {err}"
        )

    if not coordinator or not coordinator.connected:
        raise HomeAssistantError(
            f"Device {device_id} is not connected"
        )

    boost_enabled: bool = call.data["boost_enabled"]

    try:
        if boost_enabled:
            temperature_offset = call.data.get(
                "temperature_offset_degrees",
                coordinator.temperature_offset,
            )
            setpoint_minutes = call.data.get("setpoint_minutes")
            if setpoint_minutes is None:
                raise ServiceValidationError(
                    "setpoint_minutes is required when enabling boost"
                )

            if not 0 <= setpoint_minutes <= 120:
                raise ServiceValidationError(
                    "setpoint_minutes must be between 0 and 120"
                )

            await coordinator.async_perform_action(
                "set_boost",
                temperature_offset,
                setpoint_minutes,
            )
        else:
            await coordinator.async_perform_action("set_boost_off")

    except EnstoError as err:
        raise HomeAssistantError(
            f"Could not change boost mode for "
            f"{coordinator.device_name}: {err}"
        ) from err

    _LOGGER.info(
        "Boost %s for %s",
        "enabled" if boost_enabled else "disabled",
        coordinator.device_name,
    )

async def handle_get_information(
    hass: HomeAssistant,
    call: ServiceCall,
) -> ServiceResponse:
    """Return detailed thermostat information."""
    device_id = call.data["device_id"][0]

    #Use Home Assistant's built-in rate limiting
    await _check_rate_limit(hass, device_id)

    try:
        coordinator, _ = _get_coordinator(hass, device_id)
    except Exception as err:
        raise HomeAssistantError(
            f"Device {device_id} not found or not loaded: {err}"
        )

    try:
        return await coordinator.async_perform_action(
            "get_all_information",
        )
    except EnstoError as err:
        raise HomeAssistantError(
            f"Could not retrieve information from "
            f"{coordinator.device_name}: {err}"
        ) from err

async def handle_set_vacation(
    hass: HomeAssistant,
    call: ServiceCall,
) -> None:
    """Handle vacation service calls."""
    device_id = call.data["device_id"][0]

    #Use Home Assistant's built-in rate limiting
    await _check_rate_limit(hass, device_id)

    try:
        coordinator, _ = _get_coordinator(hass, device_id)
    except Exception as err:
        raise HomeAssistantError(
            f"Device {device_id} not found or not loaded: {err}"
        )

    date_from = call.data[ATTR_DATE_FROM]
    date_to = call.data[ATTR_DATE_TO]
    offset_temperature = call.data.get(ATTR_OFFSET_TEMPERATURE, 0.0)
    enabled = call.data.get(ATTR_ENABLED, True)

    try:
        return await coordinator.async_perform_action(
            "set_vacation",
            date_from,
            date_to,
            offset_temperature,
            enabled,
        )
    except EnstoError as err:
        raise HomeAssistantError(
            f"Failed to set vacation for "
            f"{coordinator.device_name}: {err}"
        ) from err

    _LOGGER.info(
        "Vacation %s for %s: %s to %s, offset=%s°C",
        "enabled" if enabled else "disabled",
        coordinator.device_name,
        date_from,
        date_to,
        offset_temperature,
    )