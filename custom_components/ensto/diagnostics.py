"""Diagnostics support for the Ensto integration."""
from __future__ import annotations

import asyncio
from dataclasses import asdict, is_dataclass
import logging
from typing import Any

from homeassistant.components import bluetooth

try:
    from homeassistant.components.bluetooth import (
        BluetoothReachabilityIntent,
    )
except ImportError:
    BluetoothReachabilityIntent = None
from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant

from .const import CONF_RESET_CODE, DOMAIN
from .coordinator import EnstoBluetoothDeviceCoordinator

_LOGGER = logging.getLogger(__name__)

TO_REDACT = {
    CONF_RESET_CODE,
    CONF_ADDRESS,
    "reset_code",
    "address",
}


def _serialize_data(data: Any) -> Any:
    """Convert device data into a diagnostics-friendly structure."""
    if data is None:
        return None

    if is_dataclass(data):
        return asdict(data)

    if hasattr(data, "to_dict"):
        return data.to_dict()

    if isinstance(data, dict):
        return data

    return str(data)


def _redact_address_from_text(text: str, address: str | None) -> str:
    """Remove a Bluetooth address if it appears in human-readable text."""
    if address:
        return text.replace(address, "[redacted]").replace(
            address.upper(), "[redacted]"
        )
    return text


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for an Ensto config entry."""
    _LOGGER.debug("Getting Ensto diagnostics for %s", entry.title)

    diagnostics: dict[str, Any] = {
        "entry": {
            "title": entry.title,
            "state": entry.state.value,
            "version": entry.version,
            "minor_version": entry.minor_version,
        },
        "domain": DOMAIN,
    }

    coordinator: EnstoBluetoothDeviceCoordinator | None = entry.runtime_data

    # Bluetooth reachability is useful even if setup did not create a coordinator.
    address = (
        coordinator.address
        if coordinator is not None
        else entry.data.get(CONF_ADDRESS)
    )

    if address:
        try:
            reachability = (
                bluetooth.async_address_reachability_diagnostics(
                    hass,
                    address,
                    BluetoothReachabilityIntent.CONNECTION,
                )
            )
            diagnostics["bluetooth"] = {
                "reachability": _redact_address_from_text(
                    reachability, address
                ),
            }
        except asyncio.CancelledError:
            raise
        except Exception:
            _LOGGER.exception(
                "Failed to retrieve Ensto Bluetooth reachability diagnostics"
            )
            diagnostics["bluetooth"] = {
                "reachability_error": (
                    "Unable to retrieve Bluetooth reachability diagnostics."
                )
            }

    if coordinator is None:
        diagnostics["warning"] = "No coordinator found."
        return async_redact_data(diagnostics, TO_REDACT)

    # Coordinator and connection diagnostics.
    try:
        coordinator_diag = await coordinator.async_get_diagnostics()
        diagnostics["coordinator"] = coordinator_diag

        diagnostics["connection_trends"] = [
            {
                "timestamp": item["timestamp"],
                "status": "Connected" if item["success"] else "Failed",
            }
            for item in coordinator_diag.get("connection_history", [])
        ]

        diagnostics["signal_strength"] = {
            "samples": coordinator_diag.get("rssi_samples", []),
            "average": coordinator_diag.get("rssi_average"),
            "minimum": coordinator_diag.get("rssi_minimum"),
            "maximum": coordinator_diag.get("rssi_maximum"),
        }

    except asyncio.CancelledError:
        raise
    except Exception:
        _LOGGER.exception("Failed to get Ensto coordinator diagnostics")
        diagnostics["coordinator_error"] = (
            "Unable to retrieve coordinator diagnostics."
        )

    # Current thermostat data.
    try:
        diagnostics["device_data"] = _serialize_data(coordinator.data)
    except asyncio.CancelledError:
        raise
    except Exception:
        _LOGGER.exception("Failed to include Ensto device data")
        diagnostics["device_data_error"] = (
            "Unable to retrieve thermostat data."
        )

    # Current availability.
    diagnostics["availability"] = {
        "available": (
            coordinator.last_update_success and coordinator.data is not None
        ),
        "last_update_success": coordinator.last_update_success,
        "consecutive_failures": coordinator.connection_fail_count,
    }

    return async_redact_data(diagnostics, TO_REDACT)
