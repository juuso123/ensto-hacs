"""Climate platform for Ensto thermostats."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.components.climate.const import (
    PRESET_BOOST,
    PRESET_NONE,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfTemperature,
)
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import CONF_EXTERNAL_HUMIDITY_ENTITY, CONF_EXTERNAL_TEMP_ENTITY
from .coordinator import EnstoBluetoothDeviceCoordinator

BOOST_DURATION_FALLBACK_MINUTES = 30
PRESET_VACATION = "vacation"
HEATING_MODE_FLOOR = 1
ACTIVE_MODES = {1: "manual", 2: "calendar", 3: "vacation"}

_SUPPORTS_NATIVE_TEMPERATURE = hasattr(
    ClimateEntity, "native_temperature_unit"
)


def _entity_state_value(
    hass: HomeAssistant, entity_id: str | None
) -> float | None:
    """Return the numeric state of an entity, or None if not usable."""
    if not entity_id:
        return None
    state = hass.states.get(entity_id)
    if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
        return None
    try:
        return float(state.state)
    except ValueError:
        return None


def _entity_state_unit(hass: HomeAssistant, entity_id: str) -> str | None:
    """Return the unit of measurement of an entity, or None."""
    state = hass.states.get(entity_id)
    if state is None:
        return None
    return state.attributes.get("unit_of_measurement")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Ensto climate entity."""
    coordinator: EnstoBluetoothDeviceCoordinator = entry.runtime_data
    async_add_entities([EnstoThermostatClimate(coordinator)])


class EnstoThermostatClimate(CoordinatorEntity, ClimateEntity):
    """Ensto thermostat climate entity.

    Maps the thermostat's own functions to Home Assistant concepts:
    the relay state drives the HVAC action, and the device's boost and
    vacation functions are exposed as presets.
    """

    _attr_has_entity_name = True
    _attr_name = None
    if _SUPPORTS_NATIVE_TEMPERATURE:
        _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    else:
        _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = 0.5
    _attr_hvac_modes = [HVACMode.HEAT]
    _attr_supported_features = ClimateEntityFeature.PRESET_MODE
    _attr_preset_modes = [PRESET_NONE, PRESET_BOOST, PRESET_VACATION]

    def __init__(
        self,
        coordinator: EnstoBluetoothDeviceCoordinator,
    ) -> None:
        """Initialize the climate entity."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.address}_climate"
        self._attr_device_info = coordinator.device_info

    async def async_added_to_hass(self) -> None:
        """Subscribe to external sensor state changes."""
        await super().async_added_to_hass()
        tracked = [
            entity_id
            for key in (
                CONF_EXTERNAL_TEMP_ENTITY,
                CONF_EXTERNAL_HUMIDITY_ENTITY,
            )
            if (entity_id := self._external_entity_id(key))
        ]
        if tracked:
            self.async_on_remove(
                async_track_state_change_event(
                    self.hass, tracked, self._async_external_sensor_changed
                )
            )

    @callback
    def _async_external_sensor_changed(self, event: Event) -> None:
        """Refresh the state when an external sensor changes."""
        self.async_write_ha_state()

    if _SUPPORTS_NATIVE_TEMPERATURE:

        @property
        def native_current_temperature(self) -> float | None:
            """Return the temperature the thermostat regulates by."""
            return self._measured_temperature

        @property
        def native_target_temperature(self) -> float | None:
            """Return the target temperature reported by the thermostat (read-only)."""
            data = self.coordinator.data
            return data.target_temperature if data else None

    else:

        @property
        def current_temperature(self) -> float | None:
            """Return the temperature the thermostat regulates by."""
            return self._measured_temperature

        @property
        def target_temperature(self) -> float | None:
            """Return the target temperature reported by the thermostat (read-only)."""
            data = self.coordinator.data
            return data.target_temperature if data else None

    @property
    def current_humidity(self) -> float | None:
        """Return the humidity from the configured external sensor."""
        return self._external_humidity

    def _external_entity_id(self, key: str) -> str | None:
        """Return the configured external entity from options or data."""
        entry = self.coordinator.config_entry
        return entry.options.get(key) or entry.data.get(key) or None

    @property
    def _native_unit(self) -> str:
        """Return the native temperature unit across HA versions."""
        if _SUPPORTS_NATIVE_TEMPERATURE:
            return self._attr_native_temperature_unit
        return self._attr_temperature_unit

    @property
    def _external_temperature(self) -> float | None:
        """Return the temperature from the configured external sensor."""
        entity_id = self._external_entity_id(CONF_EXTERNAL_TEMP_ENTITY)
        value = _entity_state_value(self.hass, entity_id)
        if value is None:
            return None
        unit = _entity_state_unit(self.hass, entity_id)
        if unit and unit != self._native_unit:
            return TemperatureConverter.convert(value, unit, self._native_unit)
        return value

    @property
    def _external_humidity(self) -> float | None:
        """Return the humidity from the configured external sensor."""
        entity_id = self._external_entity_id(CONF_EXTERNAL_HUMIDITY_ENTITY)
        return _entity_state_value(self.hass, entity_id)

    @property
    def _measured_temperature(self) -> float | None:
        """Return the temperature used as the current temperature."""
        external = self._external_temperature
        if external is not None:
            return external
        data = self.coordinator.data
        if (
            data.heating_mode == HEATING_MODE_FLOOR
            and data.floor_temperature is not None
        ):
            return data.floor_temperature
        return data.room_temperature

    @property
    def min_temp(self) -> float:
        """Return the minimum target temperature allowed by the thermostat."""
        data = self.coordinator.data
        low = data.target_temperature_min if data else None
        high = data.target_temperature_max if data else None
        if low is not None and high is not None and low < high:
            return low
        return super().min_temp

    @property
    def max_temp(self) -> float:
        """Return the maximum target temperature allowed by the thermostat."""
        data = self.coordinator.data
        low = data.target_temperature_min if data else None
        high = data.target_temperature_max if data else None
        if low is not None and high is not None and low < high:
            return high
        return super().max_temp

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Reject temperature changes; the target is set on the thermostat itself."""
        raise HomeAssistantError(
            "The Ensto thermostat does not support setting the target "
            "temperature from Home Assistant. Adjust it on the thermostat."
        )

    @property
    def hvac_mode(self) -> HVACMode:
        """Return the HVAC mode."""
        return HVACMode.HEAT

    @property
    def hvac_action(self) -> HVACAction:
        """Return the current HVAC action from the thermostat relay state."""
        if self.coordinator.data.relay_state:
            return HVACAction.HEATING
        return HVACAction.IDLE

    @property
    def preset_mode(self) -> str:
        """Return the active preset based on the thermostat's own state."""
        data = self.coordinator.data
        if data.boost.enabled:
            return PRESET_BOOST
        if data.vacation.enabled:
            return PRESET_VACATION
        return PRESET_NONE

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the thermostat's own settings as attributes."""
        data = self.coordinator.data
        active_mode = data.active_mode
        return {
            "target_temperature": data.target_temperature,
            "floor_temperature": data.floor_temperature,
            "active_mode": ACTIVE_MODES.get(active_mode, active_mode),
            "boost_remaining_minutes": data.boost.remaining_minutes,
            "boost_setpoint_minutes": data.boost.setpoint_minutes,
            "boost_offset_degrees": data.boost.offset_degrees,
            "vacation_start": data.vacation.start,
            "vacation_end": data.vacation.end,
            "vacation_offset_degrees": data.vacation.offset_degrees,
            "calendar_enabled": data.calendar.enabled,
        }

    def _parse_vacation_dates(
        self,
        require: bool,
    ) -> tuple[datetime, datetime, float | None]:
        """Parse the stored vacation period from the thermostat."""
        data = self.coordinator.data
        start = data.vacation.start
        end = data.vacation.end

        if require and (not start or not end):
            raise HomeAssistantError(
                "The thermostat has no stored vacation period. "
                "Use the ensto.set_vacation service to configure one first."
            )

        try:
            return (
                datetime.fromisoformat(start),
                datetime.fromisoformat(end),
                data.vacation.offset_degrees,
            )
        except (TypeError, ValueError) as err:
            if require:
                raise HomeAssistantError(
                    "The stored vacation period on the thermostat is invalid. "
                    "Use the ensto.set_vacation service to reconfigure it."
                ) from err
            return (
                datetime.fromisoformat("2000-01-01T00:00:00"),
                datetime.fromisoformat("2000-01-01T00:00:00"),
                data.vacation.offset_degrees,
            )

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Activate the thermostat's own boost or vacation function."""
        data = self.coordinator.data

        if preset_mode == PRESET_BOOST:
            offset = data.boost.offset_degrees
            if offset is None:
                offset = self.coordinator.temperature_offset
            minutes = data.boost.setpoint_minutes or (
                BOOST_DURATION_FALLBACK_MINUTES
            )
            await self.coordinator.async_perform_action(
                "set_boost",
                float(offset),
                int(minutes),
            )
        elif preset_mode == PRESET_VACATION:
            start, end, offset = self._parse_vacation_dates(require=True)
            await self.coordinator.async_perform_action(
                "set_vacation",
                start,
                end,
                offset or 0.0,
                True,
            )
        else:
            await self.coordinator.async_perform_action("set_boost_off")
            if data.vacation.enabled:
                start, end, offset = self._parse_vacation_dates(require=False)
                await self.coordinator.async_perform_action(
                    "set_vacation",
                    start,
                    end,
                    offset or 0.0,
                    False,
                )
