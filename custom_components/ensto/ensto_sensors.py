"""Ensto Thermostat Sensors."""
from datetime import datetime, timedelta
from enum import StrEnum
import logging

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ACTIVE_MODE_BY_VALUE, MODE_BY_VALUE, OUTPUT_REGULATION_MODES
from .coordinator import EnstoBluetoothDeviceCoordinator
from .models import (
    EnstoThermostatBoostData,
    EnstoThermostatCalendarData,
    EnstoThermostatData,
    EnstoThermostatVacationData,
)

_LOGGER = logging.getLogger(__name__)

class EnstoSensor(StrEnum):
    """Ensto sensor."""
    ROOM_TEMPERATURE = "room_temperature"
    FLOOR_TEMPERATURE = "floor_temperature"
    TARGET_TEMPERATURE = "target_temperature"
    TARGET_PERCENTAGE = "target_percentage"
    POTENTIOMETER_PERCENTAGE = "potentiometer_percentage"
    SIGNAL_STRENGTH = "signal_strength"
    RELAY_STATE = "relay_state"
    BOOST = "boost"
    WATT_HOURS_TODAY = "watt_hours_today"
    KILO_WATT_HOURS_LAST_25_HOURS = "kwh_last_25_hours"
    KILO_WATT_HOURS_CURRENT_HOUR = "kwh_current_hour"
    KILO_WATT_HOURS_LAST_7_DAYS = "kwh_last_7_days"
    KILO_WATT_HOURS_LAST_12_MONTHS = "kwh_last_12_months"
    CALENDAR = "calendar"
    VACATION = "vacation"
    HEATING_MODE = "heating_mode"
    ACTIVE_MODE = "active_mode"
    ALARM = "alarm"
    BOOST_REMAINING_MINUTES = "boost_remaining_minutes"
    HEATING_POWER = "heating_power"
    FLOOR_AREA = "floor_area"
    SENSOR_TYPE_NAME = "sensor_type_name"
    FLOOR_SENSOR_OFFSET = "floor_sensor_offset"
    TEMPERATURE_LIMIT_MIN = "target_temperature_min"
    TEMPERATURE_LIMIT_MAX = "target_temperature_max"

class EnstoEntityMixin:
    """Shared logic for Ensto thermostat entities."""

    @property
    def available(self) -> bool:
        """Return True if coordinator has data and the sensor value exists."""
        if self.coordinator.data is None:
            return False
        value = getattr(self.coordinator.data, self.entity_description.key, None)
        if value is None:
            return False
        if hasattr(value, "enabled"):
            return value.enabled is not None
        return True

class EnstoBluetoothThermostatSensor(EnstoEntityMixin, CoordinatorEntity, SensorEntity):
    """Representation of a Ensto Bluetooth Thermostat Sensor."""

    def __init__(self, coordinator: EnstoBluetoothDeviceCoordinator, description: SensorEntityDescription):
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_name = description.name
        self._attr_device_info = coordinator.device_info
        self._attr_unique_id = f"{coordinator.address}_{description.key}"

    @property
    def state(self):
        """Return the state of the sensor."""
        data: EnstoThermostatData = self.coordinator.data
        if data is None:
            return None

        return getattr(data, self.entity_description.key, None)


class EnstoBluetoothThermostatHeatingModeSensor(EnstoBluetoothThermostatSensor):
    """Read-only sensor reporting the heating mode set on the thermostat."""

    @property
    def state(self):
        """Return the heating mode name from the thermostat."""
        data: EnstoThermostatData = self.coordinator.data
        if data is None:
            return None

        return MODE_BY_VALUE.get(data.heating_mode)


class EnstoBluetoothThermostatActiveModeSensor(EnstoBluetoothThermostatSensor):
    """Read-only sensor reporting the thermostat's active mode."""

    @property
    def state(self):
        """Return the active mode name from the thermostat."""
        data: EnstoThermostatData = self.coordinator.data
        if data is None:
            return None

        return ACTIVE_MODE_BY_VALUE.get(data.active_mode)


class EnstoBluetoothThermostatOutputPercentageSensor(EnstoBluetoothThermostatSensor):
    """Output percentage sensor, only meaningful in power/force modes."""

    @property
    def available(self) -> bool:
        """Return True only when the thermostat regulates by percentage."""
        data: EnstoThermostatData = self.coordinator.data
        if data is None or data.heating_mode not in OUTPUT_REGULATION_MODES:
            return False

        return getattr(data, self.entity_description.key, None) is not None


class EnstoBluetoothThermostatBoostRemainingSensor(EnstoBluetoothThermostatSensor):
    """Sensor reporting the remaining boost time in minutes."""

    @property
    def state(self):
        """Return the remaining boost minutes."""
        data: EnstoThermostatData = self.coordinator.data
        if data is None or data.boost is None:
            return None

        return data.boost.remaining_minutes

    @property
    def available(self) -> bool:
        """Return True while boost is active and the remaining time is readable."""
        data: EnstoThermostatData = self.coordinator.data
        return (
            data is not None
            and data.boost is not None
            and data.boost.enabled is True
            and data.boost.remaining_minutes is not None
        )

    # =========================================================================
    # ENERGY SENSOR ENHANCEMENTS
    # =========================================================================
    @property
    def last_reset(self) -> datetime | None:
        """Return the time when the energy counter was last reset."""
        data: EnstoThermostatData = self.coordinator.data
        if data is None or data.updated is None:
            return None

        if self.entity_description.key == EnstoSensor.KILO_WATT_HOURS_CURRENT_HOUR:
            return data.updated.replace(minute=0, second=0, microsecond=0)
        elif self.entity_description.key == EnstoSensor.KILO_WATT_HOURS_LAST_25_HOURS:
            return data.updated - timedelta(hours=25)
        elif self.entity_description.key == EnstoSensor.KILO_WATT_HOURS_LAST_7_DAYS:
            return data.updated - timedelta(days=7)
        elif self.entity_description.key == EnstoSensor.KILO_WATT_HOURS_LAST_12_MONTHS:
            return data.updated - timedelta(days=365)
        return None

    @property
    def extra_state_attributes(self) -> dict:
        """Return additional attributes for energy sensors."""
        data: EnstoThermostatData = self.coordinator.data
        if data is None or data.updated is None:
            return {}

        attrs = {}
        if self.entity_description.key in (
            EnstoSensor.KILO_WATT_HOURS_CURRENT_HOUR,
            EnstoSensor.KILO_WATT_HOURS_LAST_25_HOURS,
            EnstoSensor.KILO_WATT_HOURS_LAST_7_DAYS,
            EnstoSensor.KILO_WATT_HOURS_LAST_12_MONTHS,
        ):
            attrs["period"] = self._get_period_name()
            if self.last_reset:
                attrs["period_start"] = self.last_reset.isoformat()
            attrs["last_updated"] = data.updated.isoformat()
        return attrs

    def _get_period_name(self) -> str:
        """Return the period name for energy sensors."""
        if self.entity_description.key == EnstoSensor.KILO_WATT_HOURS_CURRENT_HOUR:
            return "current_hour"
        elif self.entity_description.key == EnstoSensor.KILO_WATT_HOURS_LAST_25_HOURS:
            return "last_25_hours"
        elif self.entity_description.key == EnstoSensor.KILO_WATT_HOURS_LAST_7_DAYS:
            return "last_7_days"
        elif self.entity_description.key == EnstoSensor.KILO_WATT_HOURS_LAST_12_MONTHS:
            return "last_12_months"
        return "unknown"

# =============================================================================
# BINARY SENSORS - FIXED IMPLEMENTATION
# =============================================================================

class EnstoBaseBinarySensor(EnstoEntityMixin, CoordinatorEntity, BinarySensorEntity):
    """Base class for Ensto binary sensors with proper state handling."""

    @property
    def is_on(self) -> bool | None:
        """Return true if the binary sensor is on/active."""
        data: EnstoThermostatData = self.coordinator.data
        if data is None:
            return None
        value = getattr(data, self.entity_description.key, None)
        return bool(value) if value is not None else None

    @property
    def native_value(self) -> bool | None:
        """Return the native boolean value for internal use."""
        return self.is_on

class EnstoBluetoothThermostatBinarySensor(EnstoBaseBinarySensor):
    """Representation of a Ensto Bluetooth Thermostat Binary Sensor."""

    def __init__(self, coordinator: EnstoBluetoothDeviceCoordinator, description: SensorEntityDescription):
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_name = description.name
        self._attr_device_info = coordinator.device_info
        self._attr_unique_id = f"{coordinator.address}_binary_{description.key}"

class EnstoBluetoothThermostatCalendarSensor(EnstoBaseBinarySensor):
    """Representation of a Ensto Bluetooth Thermostat Calendar Sensor."""

    _attr_icon = "mdi:calendar-clock"

    def __init__(self, coordinator: EnstoBluetoothDeviceCoordinator, description: SensorEntityDescription):
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_name = description.name
        self._attr_device_info = coordinator.device_info
        self._attr_unique_id = f"{coordinator.address}_calendar_{description.key}"
        self._custom_attributes: dict = {}

    @property
    def is_on(self) -> bool | None:
        """Return true if calendar is enabled."""
        data: EnstoThermostatData = self.coordinator.data
        if data is None:
            return None
        calendar: EnstoThermostatCalendarData = getattr(
            data, EnstoSensor.CALENDAR, None
        ) or EnstoThermostatCalendarData()
        self._custom_attributes = {"name": calendar.name or "Unknown"}
        return bool(calendar.enabled)

    @property
    def extra_state_attributes(self) -> dict:
        """Return the state attributes of the sensor."""
        return self._custom_attributes

class EnstoBluetoothThermostatBoostSensor(EnstoBaseBinarySensor):
    """Representation of a Ensto Bluetooth Boost Sensor."""

    _attr_icon = "mdi:flash"

    def __init__(self, coordinator: EnstoBluetoothDeviceCoordinator, description: SensorEntityDescription):
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_name = description.name
        self._attr_device_info = coordinator.device_info
        self._attr_unique_id = f"{coordinator.address}_boost_{description.key}"
        self._custom_attributes: dict = {}

    @property
    def is_on(self) -> bool | None:
        """Return true if boost is enabled."""
        data: EnstoThermostatData = self.coordinator.data
        if data is None:
            return None
        boost: EnstoThermostatBoostData = getattr(
            data, self.entity_description.key, None
        ) or EnstoThermostatBoostData()
        self._custom_attributes = {
            "remaining_minutes": boost.remaining_minutes,
            "setpoint_minutes": boost.setpoint_minutes,
            "offset_degrees": boost.offset_degrees,
        }
        return bool(boost.enabled)

    @property
    def extra_state_attributes(self) -> dict:
        """Return the state attributes of the sensor."""
        return self._custom_attributes

class EnstoBluetoothThermostatVacationSensor(EnstoBaseBinarySensor):
    """Representation of a Ensto Bluetooth Thermostat Vacation Sensor."""

    _attr_icon = "mdi:calendar-star"

    def __init__(self, coordinator: EnstoBluetoothDeviceCoordinator, description: SensorEntityDescription):
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_name = description.name
        self._attr_device_info = coordinator.device_info
        self._attr_unique_id = f"{coordinator.address}_vacation_{description.key}"
        self._custom_attributes: dict = {}

    @property
    def is_on(self) -> bool | None:
        """Return true if vacation is enabled."""
        data: EnstoThermostatData = self.coordinator.data
        if data is None:
            return None
        vacation: EnstoThermostatVacationData = getattr(
            data, EnstoSensor.VACATION, None
        ) or EnstoThermostatVacationData()
        self._custom_attributes = {
            "start": vacation.start,
            "end": vacation.end,
            "offset_degrees": vacation.offset_degrees,
        }
        return bool(vacation.enabled)

    @property
    def extra_state_attributes(self) -> dict:
        """Return additional vacation attributes."""
        return self._custom_attributes

class EnstoBluetoothThermostatAlarmBinarySensor(EnstoBaseBinarySensor):
    """Binary sensor reporting active thermostat alarms."""

    def __init__(self, coordinator: EnstoBluetoothDeviceCoordinator, description: SensorEntityDescription):
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_name = description.name
        self._attr_device_info = coordinator.device_info
        self._attr_unique_id = f"{coordinator.address}_alarm_{description.key}"

    @property
    def is_on(self) -> bool | None:
        """Return true if any alarm is active."""
        data: EnstoThermostatData = self.coordinator.data
        if data is None or data.alarm is None:
            return None
        return bool(data.alarm.get("code"))

    @property
    def available(self) -> bool:
        """Return True when the alarm state is readable."""
        data: EnstoThermostatData = self.coordinator.data
        return data is not None and data.alarm is not None

    @property
    def extra_state_attributes(self) -> dict:
        """Return the raw alarm code and decoded alarm names."""
        data: EnstoThermostatData = self.coordinator.data
        if data is None or data.alarm is None:
            return {}
        return {
            "code": data.alarm.get("code"),
            "alarms": data.alarm.get("alarms", []),
        }
