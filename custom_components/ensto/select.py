"""Select platform for Ensto."""

from __future__ import annotations

from collections.abc import Callable

from homeassistant.components.select import (
    SelectEntity,
    SelectEntityDescription,
)
from homeassistant.const import EntityCategory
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

from .const import (
    ENERGY_CURRENCY_CODES,
    ENERGY_CURRENCY_NAMES,
    FLOOR_SENSOR_TYPE_NAMES,
)
from .coordinator import EnstoBluetoothDeviceCoordinator


class EnstoBluetoothThermostatSelect(CoordinatorEntity, SelectEntity):
    """Select entity writing a device-stored enumerated setting."""

    def __init__(
        self,
        coordinator: EnstoBluetoothDeviceCoordinator,
        key: str,
        name: str,
        options: list[str],
        action: str,
        option_from_value: Callable[[object], str | None] | None = None,
    ) -> None:
        """Initialize the select entity."""
        super().__init__(coordinator)
        self._attr_options = options
        self._attr_current_option = None
        self.entity_description = SelectEntityDescription(
            key=key,
            name=name,
            entity_category=EntityCategory.CONFIG,
            has_entity_name=True,
        )
        self._action = action
        self._option_from_value = option_from_value
        self._attr_device_info = coordinator.device_info
        self._attr_unique_id = f"{coordinator.address}_{key}"

    @property
    def current_option(self) -> str | None:
        """Return the value stored on the thermostat."""
        data = self.coordinator.data
        if data is None:
            return None
        value = getattr(data, self.entity_description.key, None)
        if value is None:
            return None
        if self._option_from_value is not None:
            return self._option_from_value(value)
        if value not in self.options:
            return None
        return value

    @property
    def available(self) -> bool:
        """Return True when the device reports a known value."""
        return self.coordinator.data is not None and (
            self.current_option is not None
        )

    async def async_select_option(self, option: str) -> None:
        """Write the selected value to the thermostat."""
        try:
            await self.coordinator.async_perform_action(self._action, option)
        except ValueError as err:
            raise HomeAssistantError(err) from err


async def async_setup_entry(
    hass: HomeAssistant,
    entry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Ensto select entities."""
    coordinator = entry.runtime_data

    currency_by_code = {
        code: name for name, code in ENERGY_CURRENCY_CODES.items()
    }

    async_add_entities(
        [
            EnstoBluetoothThermostatSelect(
                coordinator,
                key="sensor_type_name",
                name="Floor sensor type",
                options=list(FLOOR_SENSOR_TYPE_NAMES),
                action="set_floor_sensor_type",
            ),
            EnstoBluetoothThermostatSelect(
                coordinator,
                key="energy_currency",
                name="Energy currency",
                options=list(ENERGY_CURRENCY_NAMES),
                action="set_energy_currency",
                option_from_value=currency_by_code.get,
            ),
        ]
    )
