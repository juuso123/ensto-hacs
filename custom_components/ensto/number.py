"""Number platform for Ensto."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.number import (
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfArea,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import CoordinatorEntity

try:
    from homeassistant.helpers.entity_platform import (
        AddConfigEntryEntitiesCallback,
    )
except ImportError:
    from homeassistant.helpers.entity_platform import (
        AddEntitiesCallback as AddConfigEntryEntitiesCallback,
    )

from .coordinator import EnstoBluetoothDeviceCoordinator


@dataclass(frozen=True)
class EnstoNumberEntityDescription(NumberEntityDescription):
    """Number entity description with the coordinator action to call."""

    action: str | None = None
    integer: bool = False


FLOOR_LIMIT_MIN = "target_temperature_min"
FLOOR_LIMIT_MAX = "target_temperature_max"

NUMBER_DESCRIPTIONS: tuple[EnstoNumberEntityDescription, ...] = (
    EnstoNumberEntityDescription(
        key=FLOOR_LIMIT_MIN,
        name="Floor limit minimum",
        native_min_value=5.0,
        native_max_value=50.0,
        native_step=0.5,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
        has_entity_name=True,
    ),
    EnstoNumberEntityDescription(
        key=FLOOR_LIMIT_MAX,
        name="Floor limit maximum",
        native_min_value=5.0,
        native_max_value=50.0,
        native_step=0.5,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
        has_entity_name=True,
    ),
    EnstoNumberEntityDescription(
        key="room_calibration",
        name="Room sensor calibration",
        native_min_value=-5.0,
        native_max_value=5.0,
        native_step=0.1,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
        has_entity_name=True,
        action="set_calibration_offset",
    ),
    EnstoNumberEntityDescription(
        key="power_control_cycle",
        name="Power control cycle",
        native_min_value=30,
        native_max_value=180,
        native_step=5,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
        has_entity_name=True,
        action="set_power_control_cycle",
        integer=True,
    ),
    EnstoNumberEntityDescription(
        key="target_percentage",
        name="Force output percentage",
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
        has_entity_name=True,
        action="set_force_percentage",
        integer=True,
    ),
    EnstoNumberEntityDescription(
        key="energy_price",
        name="Energy price",
        native_min_value=0.0,
        native_max_value=655.35,
        native_step=0.01,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
        has_entity_name=True,
        action="set_energy_price",
    ),
    EnstoNumberEntityDescription(
        key="heating_power",
        name="Heating power",
        native_min_value=0,
        native_max_value=9999,
        native_step=1,
        native_unit_of_measurement=UnitOfPower.WATT,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
        has_entity_name=True,
        action="set_heating_power",
        integer=True,
    ),
    EnstoNumberEntityDescription(
        key="floor_area",
        name="Floor area",
        native_min_value=0,
        native_max_value=65535,
        native_step=1,
        native_unit_of_measurement=UnitOfArea.SQUARE_METERS,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
        has_entity_name=True,
        action="set_floor_area",
        integer=True,
    ),
    EnstoNumberEntityDescription(
        key="led_red",
        name="LED red",
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
        has_entity_name=True,
        action="set_led_brightness",
        integer=True,
    ),
    EnstoNumberEntityDescription(
        key="led_green",
        name="LED green",
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
        has_entity_name=True,
        action="set_led_brightness",
        integer=True,
    ),
    EnstoNumberEntityDescription(
        key="led_blue",
        name="LED blue",
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
        has_entity_name=True,
        action="set_led_brightness",
        integer=True,
    ),
)


class EnstoBluetoothThermostatNumber(CoordinatorEntity, NumberEntity):
    """Number entity writing a device-stored setting."""

    entity_description: EnstoNumberEntityDescription

    def __init__(
        self,
        coordinator: EnstoBluetoothDeviceCoordinator,
        description: EnstoNumberEntityDescription,
    ) -> None:
        """Initialize the number entity."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_device_info = coordinator.device_info
        self._attr_unique_id = f"{coordinator.address}_{description.key}"

    @property
    def native_value(self) -> float | None:
        """Return the value stored on the thermostat."""
        data = self.coordinator.data
        if data is None:
            return None
        return getattr(data, self.entity_description.key, None)

    @property
    def available(self) -> bool:
        """Return True when the device reports this setting."""
        return self.coordinator.data is not None and self.native_value is not None

    async def async_set_native_value(self, value: float) -> None:
        """Write the new value to the thermostat."""
        if self.entity_description.action is None:
            raise HomeAssistantError(
                f"No action configured for {self.entity_description.key}"
            )

        if self.entity_description.integer:
            value = int(round(value))

        try:
            await self.coordinator.async_perform_action(
                self.entity_description.action,
                value,
            )
        except ValueError as err:
            raise HomeAssistantError(err) from err


class EnstoFloorLimitNumber(EnstoBluetoothThermostatNumber):
    """Floor limit number that always writes both limits together."""

    def __init__(
        self,
        coordinator: EnstoBluetoothDeviceCoordinator,
        description: EnstoNumberEntityDescription,
        is_high: bool,
    ) -> None:
        """Initialize the floor limit entity."""
        super().__init__(coordinator, description)
        self._is_high = is_high

    async def async_set_native_value(self, value: float) -> None:
        """Write the floor limits, keeping the other limit unchanged."""
        data = self.coordinator.data
        if data is None:
            raise HomeAssistantError("No thermostat data available")

        if self._is_high:
            low = data.target_temperature_min
            high = float(value)
        else:
            low = float(value)
            high = data.target_temperature_max

        if low is None or high is None:
            raise HomeAssistantError("Floor limits unavailable from thermostat")

        try:
            await self.coordinator.async_perform_action(
                "set_floor_limits",
                low,
                high,
            )
        except ValueError as err:
            raise HomeAssistantError(err) from err


class EnstoLedChannelNumber(EnstoBluetoothThermostatNumber):
    """LED brightness number writing a single channel."""

    def __init__(
        self,
        coordinator: EnstoBluetoothDeviceCoordinator,
        description: EnstoNumberEntityDescription,
        channel: str,
    ) -> None:
        """Initialize the LED channel entity."""
        super().__init__(coordinator, description)
        self._channel = channel

    async def async_set_native_value(self, value: float) -> None:
        """Write the channel brightness to the thermostat."""
        try:
            await self.coordinator.async_perform_action(
                "set_led_brightness",
                self._channel,
                int(round(value)),
            )
        except ValueError as err:
            raise HomeAssistantError(err) from err


async def async_setup_entry(
    hass: HomeAssistant,
    entry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Ensto number entities."""
    coordinator = entry.runtime_data

    entities: list[EnstoBluetoothThermostatNumber] = []
    for description in NUMBER_DESCRIPTIONS:
        if description.key in (FLOOR_LIMIT_MIN, FLOOR_LIMIT_MAX):
            entities.append(
                EnstoFloorLimitNumber(
                    coordinator,
                    description,
                    is_high=description.key == FLOOR_LIMIT_MAX,
                )
            )
        elif description.key.startswith("led_"):
            entities.append(
                EnstoLedChannelNumber(
                    coordinator,
                    description,
                    description.key.removeprefix("led_"),
                )
            )
        else:
            entities.append(
                EnstoBluetoothThermostatNumber(coordinator, description)
            )

    async_add_entities(entities)
