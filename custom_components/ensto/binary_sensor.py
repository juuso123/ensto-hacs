"""Binary Sensor platform for Ensto."""

import logging

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import EnstoBluetoothDeviceCoordinator
from .ensto_sensors import (
    EnstoBluetoothThermostatAlarmBinarySensor,
    EnstoBluetoothThermostatBinarySensor,
    EnstoBluetoothThermostatBoostSensor,
    EnstoBluetoothThermostatCalendarSensor,
    EnstoBluetoothThermostatVacationSensor,
    EnstoSensor,
)

_LOGGER = logging.getLogger(__name__)
BINARY_SENSOR_DESCRIPTIONS: dict[EnstoSensor, BinarySensorEntityDescription] = {
EnstoSensor.RELAY_STATE: BinarySensorEntityDescription(
        key=EnstoSensor.RELAY_STATE,
        device_class=BinarySensorDeviceClass.HEAT,
        has_entity_name=True,
        name="Relay state",
    ),
EnstoSensor.BOOST: BinarySensorEntityDescription(
        key=EnstoSensor.BOOST,
        device_class=BinarySensorDeviceClass.HEAT,
        entity_category=EntityCategory.DIAGNOSTIC,
        has_entity_name=True,
        name="Boost",
    ),
EnstoSensor.CALENDAR: BinarySensorEntityDescription(
        key=EnstoSensor.CALENDAR,
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        has_entity_name=True,
        name="Calendar",
    ),
EnstoSensor.VACATION: BinarySensorEntityDescription(
        key=EnstoSensor.VACATION,
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        has_entity_name=True,
        name="Vacation",
    ),
EnstoSensor.ALARM: BinarySensorEntityDescription(
        key=EnstoSensor.ALARM,
        device_class=BinarySensorDeviceClass.PROBLEM,
        has_entity_name=True,
        name="Alarm",
    ),
}

async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Ensto sensors."""
    coordinator: EnstoBluetoothDeviceCoordinator | None = entry.runtime_data
    if not coordinator:
        _LOGGER.error("No coordinator found for entry_id %s", entry.entry_id)
        return

    sensors = []
    for description in BINARY_SENSOR_DESCRIPTIONS.values():
        if description.key == EnstoSensor.CALENDAR:
            sensors.append(EnstoBluetoothThermostatCalendarSensor(coordinator, description))
        elif description.key == EnstoSensor.BOOST:
            sensors.append(EnstoBluetoothThermostatBoostSensor(coordinator, description))
        elif description.key == EnstoSensor.VACATION:
            sensors.append(EnstoBluetoothThermostatVacationSensor(coordinator, description))
        elif description.key == EnstoSensor.ALARM:
            sensors.append(EnstoBluetoothThermostatAlarmBinarySensor(coordinator, description))
        else:
            sensors.append(EnstoBluetoothThermostatBinarySensor(coordinator, description))

    async_add_entities(sensors, True)
    _LOGGER.debug("Ensto binary sensors setup complete for %s", entry.entry_id)


