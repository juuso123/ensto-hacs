"""Sensor platform for Ensto."""

from homeassistant.components.sensor import (
    SensorEntityDescription,
)
from homeassistant.components.sensor.const import (
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfEnergy,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant

try:
    from homeassistant.helpers.entity_platform import (
        AddConfigEntryEntitiesCallback,
    )
except ImportError:
    from homeassistant.helpers.entity_platform import (
        AddEntitiesCallback as AddConfigEntryEntitiesCallback,
    )

from .const import HEATING_MODES
from .coordinator import EnstoBluetoothDeviceCoordinator
from .ensto_sensors import (
    EnstoBluetoothThermostatHeatingModeSensor,
    EnstoBluetoothThermostatSensor,
    EnstoSensor,
)

SENSOR_DESCRIPTIONS: dict[EnstoSensor, SensorEntityDescription] = {
    EnstoSensor.ROOM_TEMPERATURE: SensorEntityDescription(
        key=EnstoSensor.ROOM_TEMPERATURE,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        has_entity_name=True,
        name="Room temperature",
    ),
    EnstoSensor.FLOOR_TEMPERATURE: SensorEntityDescription(
        key=EnstoSensor.FLOOR_TEMPERATURE,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        has_entity_name=True,
        name="Floor temperature",
    ),
    EnstoSensor.TARGET_TEMPERATURE: SensorEntityDescription(
        key=EnstoSensor.TARGET_TEMPERATURE,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        has_entity_name=True,
        name="Target temperature",
    ),
    EnstoSensor.TARGET_PERCENTAGE: SensorEntityDescription(
        key=EnstoSensor.TARGET_PERCENTAGE,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        has_entity_name=True,
        name="Target percentage",
    ),
    EnstoSensor.POTENTIOMETER_PERCENTAGE: SensorEntityDescription(
        key=EnstoSensor.POTENTIOMETER_PERCENTAGE,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        has_entity_name=True,
        name="Potentiometer percentage",
    ),
    EnstoSensor.SIGNAL_STRENGTH: SensorEntityDescription(
        key=EnstoSensor.SIGNAL_STRENGTH,
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.MEASUREMENT,
        has_entity_name=True,
        name="Signal strength",
    ),
    EnstoSensor.KILO_WATT_HOURS_LAST_25_HOURS: SensorEntityDescription(
        key=EnstoSensor.KILO_WATT_HOURS_LAST_25_HOURS,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
        has_entity_name=True,
        name="Energy last 25 hours",
    ),
    EnstoSensor.KILO_WATT_HOURS_LAST_7_DAYS: SensorEntityDescription(
        key=EnstoSensor.KILO_WATT_HOURS_LAST_7_DAYS,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
        has_entity_name=True,
        name="Energy last 7 days",
    ),
    EnstoSensor.KILO_WATT_HOURS_LAST_12_MONTHS: SensorEntityDescription(
        key=EnstoSensor.KILO_WATT_HOURS_LAST_12_MONTHS,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=1,
        has_entity_name=True,
        name="Energy last 12 months",
    ),
    EnstoSensor.KILO_WATT_HOURS_CURRENT_HOUR: SensorEntityDescription(
        key=EnstoSensor.KILO_WATT_HOURS_CURRENT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        has_entity_name=True,
        name="Energy current hour",
    ),
    EnstoSensor.HEATING_MODE: SensorEntityDescription(
        key=EnstoSensor.HEATING_MODE,
        device_class=SensorDeviceClass.ENUM,
        options=list(HEATING_MODES),
        has_entity_name=True,
        name="Heating mode",
    ),
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[EnstoBluetoothDeviceCoordinator],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Ensto sensors."""
    coordinator = entry.runtime_data

    entities = []
    for description in SENSOR_DESCRIPTIONS.values():
        if description.key == EnstoSensor.HEATING_MODE:
            entities.append(
                EnstoBluetoothThermostatHeatingModeSensor(coordinator, description)
            )
        else:
            entities.append(EnstoBluetoothThermostatSensor(coordinator, description))

    async_add_entities(entities)