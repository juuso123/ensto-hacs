"""API client placeholder for Ensto devices."""

from __future__ import annotations

import logging
from typing import Any

_LOGGER = logging.getLogger(__name__)


class EnstoApiClient:
    """Client for communicating with Ensto devices.

    This is a placeholder implementation. Device communication is not
    implemented yet.
    """

    def __init__(self, data: dict[str, Any]) -> None:
        """Initialize the client."""
        self._data = data

    async def async_get_data(self) -> dict[str, Any]:
        """Fetch data from the device."""
        _LOGGER.debug("Fetching data from Ensto device: %s", self._data.get("host"))
        return {}

    async def async_set_temperature(self, target: float) -> None:
        """Set the target temperature."""
        _LOGGER.debug("Setting target temperature to %s (not implemented)", target)
