"""Data update coordinator for the Ensto integration."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import EnstoApiClient
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)


class EnstoDataCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator that polls Ensto devices."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.entry = entry
        self.client = EnstoApiClient(entry.data)

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch data from Ensto devices."""
        try:
            return await self.client.async_get_data()
        except Exception as err:
            raise UpdateFailed(f"Error communicating with device: {err}") from err
