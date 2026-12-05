"""System health information for Ensto."""

from typing import Any

from homeassistant.components import system_health
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN


@callback
def async_register(
    hass: HomeAssistant,
    register: system_health.SystemHealthRegistration,
) -> None:
    """Register system health information."""
    register.async_register_info(system_health_info)

async def system_health_info(
    hass: HomeAssistant,
) -> dict[str, Any]:
    """Return information about Ensto devices."""

    entries = hass.config_entries.async_loaded_entries(DOMAIN)

    available = 0
    unavailable = 0
    device_status_list: list[str] = []

    for entry in entries:
        coordinator = entry.runtime_data

        is_available = (
            coordinator is not None
            and coordinator.last_update_success
            and coordinator.data is not None
        )

        if is_available:
            available += 1
            status = "Available"
        else:
            unavailable += 1
            status = "Unavailable"

        device_status_list.append(f"{entry.title}: {status}")

    return {
        "configured_devices": len(entries),
        "available_devices": available,
        "unavailable_devices": unavailable,
        "devices": ", ".join(device_status_list),
    }