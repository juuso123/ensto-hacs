"""Switch platform for Ensto."""

from __future__ import annotations

from homeassistant.components.switch import (
    SwitchEntity,
    SwitchEntityDescription,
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

from .coordinator import EnstoBluetoothDeviceCoordinator

SWITCH_DESCRIPTIONS: tuple[SwitchEntityDescription, ...] = (
    SwitchEntityDescription(
        key="child_lock",
        name="Child lock",
        entity_category=EntityCategory.CONFIG,
        has_entity_name=True,
    ),
    SwitchEntityDescription(
        key="adaptive_control",
        name="Adaptive control",
        entity_category=EntityCategory.CONFIG,
        has_entity_name=True,
    ),
    SwitchEntityDescription(
        key="dst_enabled",
        name="Day-light saving",
        entity_category=EntityCategory.CONFIG,
        has_entity_name=True,
    ),
)

ACTION_BY_KEY = {
    "child_lock": "set_child_lock",
    "adaptive_control": "set_adaptive_control",
    "dst_enabled": "set_daylight_saving",
}


class EnstoBluetoothThermostatSwitch(CoordinatorEntity, SwitchEntity):
    """Switch entity writing a device-stored on/off setting."""

    def __init__(
        self,
        coordinator: EnstoBluetoothDeviceCoordinator,
        description: SwitchEntityDescription,
    ) -> None:
        """Initialize the switch entity."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_device_info = coordinator.device_info
        self._attr_unique_id = f"{coordinator.address}_{description.key}"

    @property
    def is_on(self) -> bool | None:
        """Return the state stored on the thermostat."""
        data = self.coordinator.data
        if data is None:
            return None
        return getattr(data, self.entity_description.key, None)

    @property
    def available(self) -> bool:
        """Return True when the device reports this setting."""
        return self.coordinator.data is not None and self.is_on is not None

    async def _async_set_state(self, enabled: bool) -> None:
        """Write the new state to the thermostat."""
        action = ACTION_BY_KEY[self.entity_description.key]
        try:
            await self.coordinator.async_perform_action(action, enabled)
        except ValueError as err:
            raise HomeAssistantError(err) from err

    async def async_turn_on(self, **kwargs) -> None:
        """Turn the setting on."""
        await self._async_set_state(True)

    async def async_turn_off(self, **kwargs) -> None:
        """Turn the setting off."""
        await self._async_set_state(False)


async def async_setup_entry(
    hass: HomeAssistant,
    entry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Ensto switch entities."""
    coordinator = entry.runtime_data

    async_add_entities(
        EnstoBluetoothThermostatSwitch(coordinator, description)
        for description in SWITCH_DESCRIPTIONS
    )
