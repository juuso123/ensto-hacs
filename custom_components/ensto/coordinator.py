
"""Ensto Bluetooth coordinator."""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta
import logging
from statistics import mean
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CONNECTED,
    CONF_CONNECTION_FAIL_COUNT,
    CONF_FLOOR_AREA,
    CONF_HEATING_POWER,
    CONF_LAST_SUCCESS,
    CONF_SENSOR_TYPE,
    CONF_TEMPERATURE_OFFSET,
    DOMAIN,
)
from .ensto_api import EnstoApi, EnstoError
from .models import EnstoThermostatData

_LOGGER = logging.getLogger(__name__)

UPDATE_INTERVAL = timedelta(seconds=30)
RSSI_SAMPLES = 5
CONNECTION_HISTORY_SIZE = 20

# Keep this list aligned with the action methods exposed by EnstoApi
# and used by services.py.
ALLOWED_ACTIONS = frozenset(
    {
        "set_boost",
        "set_boost_off",
        "get_all_information",
        "set_vacation",
        "set_heating_mode",
        "set_floor_limits",
        "set_calibration_offset",
        "set_power_control_cycle",
        "set_child_lock",
        "set_adaptive_control",
        "set_force_percentage",
        "set_energy_price",
        "set_heating_power",
        "set_floor_area",
        "set_floor_sensor_type",
        "set_led_brightness",
        "set_energy_currency",
        "set_daylight_saving",
    }
)

# Actions that change device state and need a refresh afterwards.
REFRESHING_ACTIONS = frozenset(
    {
        "set_boost",
        "set_boost_off",
        "set_heating_mode",
        "set_vacation",
        "set_floor_limits",
        "set_calibration_offset",
        "set_power_control_cycle",
        "set_child_lock",
        "set_adaptive_control",
        "set_force_percentage",
        "set_energy_price",
        "set_heating_power",
        "set_floor_area",
        "set_floor_sensor_type",
        "set_led_brightness",
        "set_energy_currency",
        "set_daylight_saving",
    }
)

# =============================================================================
# STATE PERSISTENCE KEYS (stored in config_entry.data, see const.py)
# =============================================================================

class EnstoBluetoothDeviceCoordinator(
    DataUpdateCoordinator[EnstoThermostatData]
):
    """Coordinator for an Ensto Bluetooth thermostat."""

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ConfigEntry,
        config: dict[str, Any],
    ) -> None:
        """Initialize the coordinator."""
        self._address: str = config[CONF_ADDRESS]
        self._device_name: str = config[CONF_NAME]
        self._api = EnstoApi(hass, config)

        # Compatibility aliases. Remove after checking all callers.
        self.config = config
        self.api = self._api

        self._hass = hass
        self._config_entry = config_entry

        self._temperature_offset = float(
            config.get(CONF_TEMPERATURE_OFFSET, 0.0)
        )

         # Initialize from persisted state or defaults
        self._connected = self._load_state(CONF_CONNECTED, False)
        self._last_success: datetime | None = None
        self._last_attempt: dt_util.utcnow() | None = None
        self._connection_fail_count = self._load_state(CONF_CONNECTION_FAIL_COUNT, 0)
        self._discard_stale_last_success()

        # Transient state (not persisted across restarts)
        self._rssi_history: deque[float] = deque(maxlen=RSSI_SAMPLES)
        self._connection_history: deque[dict[str, Any]] = deque(
            maxlen=CONNECTION_HISTORY_SIZE
        )

        self._device_info: dict[str, Any] = {
            "identifiers": {(DOMAIN, self._address)},
            "name": self._device_name,
            "manufacturer": "Ensto",
            "model": "Bluetooth thermostat",
        }

        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=self._device_name,
            update_interval=UPDATE_INTERVAL,
        )


# =========================================================================
    # STATE PERSISTENCE METHODS
    # =========================================================================

    def _load_state(self, key: str, default: Any) -> Any:
        """Load a state value from config entry data."""
        value = self._config_entry.data.get(key)
        return value if value is not None else default

    def _discard_stale_last_success(self) -> None:
        """Drop the obsolete last_success key written by earlier versions."""
        if self._hass is None or self._config_entry is None:
            return
        if CONF_LAST_SUCCESS not in self._config_entry.data:
            return
        self._hass.config_entries.async_update_entry(
            self._config_entry,
            data={
                key: value
                for key, value in self._config_entry.data.items()
                if key != CONF_LAST_SUCCESS
            },
        )

    def _save_state(self, key: str, value: Any) -> None:
        """Save a state value to config entry data."""
        if self._hass is None or self._config_entry is None:
            return

        try:
            # Create a copy of data to avoid modifying during iteration
            new_data = dict(self._config_entry.data)

            # Handle datetime serialization
            if isinstance(value, datetime):
                new_data[key] = value.isoformat()
            else:
                new_data[key] = value

            # Only update if value changed
            if new_data.get(key) != self._config_entry.data.get(key):
                self._hass.config_entries.async_update_entry(
                    self._config_entry,
                    data=new_data,
                )
                _LOGGER.debug("Saved state %s = %s", key, value)
        except Exception:
            _LOGGER.warning("Failed to save state %s", key, exc_info=True)

    def _save_all_state(self) -> None:
        """Save persistent state to the config entry.

        Only connection transitions change these values, so successful
        updates do not rewrite the config entry on every poll.
        """
        self._save_state(CONF_CONNECTED, self._connected)
        self._save_state(CONF_CONNECTION_FAIL_COUNT, self._connection_fail_count)


    async def _async_update_data(self) -> EnstoThermostatData:
        """Fetch thermostat data, track connection status, and persist state."""
        self._last_attempt = dt_util.utcnow()

        try:
            data = await self._api.get_data()

            if data is None:
                raise EnstoError("No data received from thermostat")

            rssi = data.signal_strength
            if rssi is not None:
                self._rssi_history.append(float(rssi))
                data.signal_strength = round(mean(self._rssi_history))

            # Update connection state
            self._connected = True
            self._connection_fail_count = 0
            self._last_success = dt_util.utcnow()
            self._record_connection_result(True)

            # Persist state
            self._save_all_state()

            return data

        except EnstoError as err:
            self._record_update_failure()
            raise UpdateFailed(
                f"Failed to update {self._device_name}: {err}"
            ) from err

        except Exception:
            # Preserve unexpected exceptions so Home Assistant can log
            # the traceback, while still updating our diagnostics.
            self._record_update_failure()
            raise

    def _record_update_failure(self) -> None:
        """Record a failed update and persist state."""
        self._connected = False
        self._connection_fail_count += 1
        self._record_connection_result(False)
        # Persist immediately on failure
        self._save_all_state()

    def _record_connection_result(self, success: bool) -> None:
        """Record a connection attempt."""
        self._connection_history.append(
            {
                "timestamp": dt_util.utcnow().isoformat(),
                "success": success,
            }
        )

    async def async_perform_action(
        self,
        action_name: str,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        """Perform an explicitly allowed API action."""
        if action_name not in ALLOWED_ACTIONS:
            raise ValueError(
                f"API action is not allowed: {action_name}"
            )

        method = getattr(self._api, action_name, None)

        if method is None or not callable(method):
            raise ValueError(
                f"API action is not available: {action_name}"
            )

        result = await method(*args, **kwargs)

        if action_name in REFRESHING_ACTIONS:
            await self.async_request_refresh()

        return result

    async def async_get_diagnostics(self) -> dict[str, Any]:
        """Return diagnostic information including persisted state."""
        rssi_samples = list(self._rssi_history)

        # Load persisted state if available
        last_success = self._last_success
        connected = self._connected
        fail_count = self._connection_fail_count

        return {
            "device_name": self._device_name,
            "address": self._address,
            "connected": connected,
            "last_update_success": self.last_update_success,
            "last_success": (
                last_success.isoformat()
                if last_success
                else None
            ),
            "last_attempt": (
                self._last_attempt.isoformat()
                if self._last_attempt
                else None
            ),
            "fail_count": fail_count,
            "connection_history": list(self._connection_history),
            "rssi_samples": rssi_samples,
            "rssi_average": (
                round(mean(rssi_samples), 1)
                if rssi_samples
                else None
            ),
            "rssi_minimum": (
                min(rssi_samples)
                if rssi_samples
                else None
            ),
            "rssi_maximum": (
                max(rssi_samples)
                if rssi_samples
                else None
            ),
            # Add persistence metadata
            "state_persisted": True,
            "persistence_keys": [
                CONF_CONNECTED,
                CONF_CONNECTION_FAIL_COUNT,
            ],
        }
    
    @property
    def device_info(self) -> dict[str, Any]:
        """Return device information."""
        return self._device_info

    @property
    def connected(self) -> bool:
        """Return the latest successful connection status."""
        return self._connected and self.last_update_success is True

    @property
    def address(self) -> str:
        """Return the BLE address."""
        return self._address

    @property
    def device_name(self) -> str:
        """Return the device name."""
        return self._device_name

    @property
    def connection_fail_count(self) -> int:
        """Return consecutive connection failures."""
        return self._connection_fail_count

    @property
    def last_success_age_seconds(self) -> float | None:
        """Return seconds since the last successful update."""
        if self._last_success is None:
            return None

        return round(
            (
                dt_util.utcnow() - self._last_success
            ).total_seconds(),
            1,
        )

    @property
    def temperature_offset(self) -> float:
        """Return the configured temperature offset."""
        return self._temperature_offset

    @temperature_offset.setter
    def temperature_offset(self, value: float) -> None:
        """Set the configured temperature offset."""
        self._temperature_offset = float(value)

    def apply_options(self, options: dict[str, Any]) -> None:
        """Apply option overrides for device metadata and energy calculation."""
        self._api.heating_power = options.get(CONF_HEATING_POWER)
        self._api.floor_area = options.get(CONF_FLOOR_AREA)
        self._api.sensor_type_name = options.get(CONF_SENSOR_TYPE)