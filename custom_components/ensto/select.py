"""Select platform for Ensto thermostats."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import EnstoBluetoothDeviceCoordinator

HEATING_MODES: dict[str, int] = {
    "floor": 1,
    "room": 2,
    "combination": 3,
    "power": 4,
    "force": 5,
}

MODE_BY_VALUE: dict[int, str] = {
    value: key for key, value in HEATING_MODES.items()
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Ensto select entity."""
    coordinator: EnstoBluetoothDeviceCoordinator = entry.runtime_data
    async_add_entities([EnstoHeatingModeSelect(coordinator)])


class EnstoHeatingModeSelect(
    CoordinatorEntity[EnstoBluetoothDeviceCoordinator], SelectEntity
):
    """Select entity for the thermostat heating mode."""

    _attr_has_entity_name = True
    _attr_name = "Heating mode"
    _attr_options = list(HEATING_MODES)

    def __init__(
        self,
        coordinator: EnstoBluetoothDeviceCoordinator,
    ) -> None:
        """Initialize the select entity."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.address}_heating_mode"
        self._attr_device_info = coordinator.device_info

    @property
    def current_option(self) -> str | None:
        """Return the active heating mode of the thermostat."""
        heating_mode = self.coordinator.data.heating_mode
        return MODE_BY_VALUE.get(heating_mode)

    async def async_select_option(self, option: str) -> None:
        """Change the heating mode on the thermostat."""
        await self.coordinator.async_perform_action(
            "set_heating_mode",
            HEATING_MODES[option],
        )
