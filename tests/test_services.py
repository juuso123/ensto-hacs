"""Tests for the Ensto services."""

from __future__ import annotations

from datetime import datetime
from unittest.mock import AsyncMock

from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ensto.const import (
    CONF_RESET_CODE,
    DOMAIN,
    SERVICE_BOOST,
    SERVICE_INFORMATION,
    SERVICE_SET_VACATION,
)
from custom_components.ensto.ensto_api import EnstoError
from custom_components.ensto.services import register_device_services

from .conftest import (
    ADDRESS,
    DEVICE_NAME,
    NORMALIZED_ADDRESS,
    RESET_CODE,
    mock_ble_device,
    patch_api_get_data,
    patch_bluetooth_device,
    thermostat_data,
)


@pytest.fixture
def perform_action_mock() -> AsyncMock:
    """Create an AsyncMock for the coordinator action dispatcher."""
    return AsyncMock(return_value={"ok": True})


async def _setup_loaded_device(
    hass: HomeAssistant,
    perform_action: AsyncMock,
    connected: bool = True,
) -> str:
    """Register services and a loaded device; return the registry device id."""
    await register_device_services(hass)

    entry = MockConfigEntry(
        domain=DOMAIN,
        title=DEVICE_NAME,
        data={
            CONF_ADDRESS: ADDRESS,
            CONF_RESET_CODE: RESET_CODE,
        },
        unique_id=NORMALIZED_ADDRESS,
    )
    entry.add_to_hass(hass)

    with (
        patch_bluetooth_device(mock_ble_device()),
        patch_api_get_data(thermostat_data()),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    coordinator = entry.runtime_data
    coordinator.async_perform_action = perform_action
    if connected:
        coordinator._connected = True
    else:
        coordinator._connected = False

    device_registry = dr.async_get(hass)
    device = device_registry.async_get_device(
        identifiers={(DOMAIN, ADDRESS)}
    )
    assert device is not None
    return device.id


async def test_set_boost_enabled(
    hass: HomeAssistant,
    perform_action_mock: AsyncMock,
) -> None:
    """Test the set_boost service enables boost with given values."""
    device_id = await _setup_loaded_device(hass, perform_action_mock)

    await hass.services.async_call(
        DOMAIN,
        SERVICE_BOOST,
        {
            "device_id": [device_id],
            "boost_enabled": True,
            "temperature_offset_degrees": 3.0,
            "setpoint_minutes": 60,
        },
        blocking=True,
    )

    perform_action_mock.assert_called_once_with("set_boost", 3.0, 60)


async def test_set_boost_disabled(
    hass: HomeAssistant,
    perform_action_mock: AsyncMock,
) -> None:
    """Test the set_boost service disables boost."""
    device_id = await _setup_loaded_device(hass, perform_action_mock)

    await hass.services.async_call(
        DOMAIN,
        SERVICE_BOOST,
        {"device_id": [device_id], "boost_enabled": False},
        blocking=True,
    )

    perform_action_mock.assert_called_once_with("set_boost_off")


async def test_set_boost_requires_setpoint(
    hass: HomeAssistant,
    perform_action_mock: AsyncMock,
) -> None:
    """Test that enabling boost without a setpoint fails."""
    device_id = await _setup_loaded_device(hass, perform_action_mock)

    with pytest.raises(ServiceValidationError, match="setpoint_minutes"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_BOOST,
            {"device_id": [device_id], "boost_enabled": True},
            blocking=True,
        )


async def test_set_boost_setpoint_out_of_range(
    hass: HomeAssistant,
    perform_action_mock: AsyncMock,
) -> None:
    """Test that an out-of-range setpoint fails."""
    device_id = await _setup_loaded_device(hass, perform_action_mock)

    with pytest.raises(ServiceValidationError, match="between 0 and 120"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_BOOST,
            {
                "device_id": [device_id],
                "boost_enabled": True,
                "setpoint_minutes": 200,
            },
            blocking=True,
        )


async def test_set_boost_device_not_connected(
    hass: HomeAssistant,
    perform_action_mock: AsyncMock,
) -> None:
    """Test that boost fails when the device is not connected."""
    device_id = await _setup_loaded_device(
        hass, perform_action_mock, connected=False
    )

    with pytest.raises(HomeAssistantError, match="not connected"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_BOOST,
            {
                "device_id": [device_id],
                "boost_enabled": True,
                "setpoint_minutes": 60,
            },
            blocking=True,
        )


async def test_set_boost_ensto_error_wrapped(
    hass: HomeAssistant,
    perform_action_mock: AsyncMock,
) -> None:
    """Test that API errors are surfaced as HomeAssistantError."""
    device_id = await _setup_loaded_device(hass, perform_action_mock)
    perform_action_mock.side_effect = EnstoError("connection lost")

    with pytest.raises(HomeAssistantError, match="Could not change boost mode"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_BOOST,
            {
                "device_id": [device_id],
                "boost_enabled": True,
                "setpoint_minutes": 60,
            },
            blocking=True,
        )


async def test_get_information(
    hass: HomeAssistant,
    perform_action_mock: AsyncMock,
) -> None:
    """Test the get_information service returns a response."""
    device_id = await _setup_loaded_device(hass, perform_action_mock)

    response = await hass.services.async_call(
        DOMAIN,
        SERVICE_INFORMATION,
        {"device_id": [device_id]},
        blocking=True,
        return_response=True,
    )

    perform_action_mock.assert_called_once_with("get_all_information")
    assert response == {"ok": True}


async def test_set_vacation(
    hass: HomeAssistant,
    perform_action_mock: AsyncMock,
) -> None:
    """Test the set_vacation service passes dates and offset."""
    device_id = await _setup_loaded_device(hass, perform_action_mock)
    date_from = datetime(2026, 1, 2, 8, 30)
    date_to = datetime(2026, 1, 9, 8, 30)

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_VACATION,
        {
            "device_id": [device_id],
            "date_from": date_from.isoformat(),
            "date_to": date_to.isoformat(),
            "offset_temperature": 1.5,
            "enabled": True,
        },
        blocking=True,
    )

    perform_action_mock.assert_called_once_with(
        "set_vacation", date_from, date_to, 1.5, True
    )


async def test_services_are_registered(
    hass: HomeAssistant,
) -> None:
    """Test that all Ensto services are registered."""
    await register_device_services(hass)

    for service_name in (
        SERVICE_BOOST,
        SERVICE_INFORMATION,
        SERVICE_SET_VACATION,
    ):
        assert hass.services.has_service(DOMAIN, service_name)


async def test_rate_limit_blocks_immediate_second_call(
    hass: HomeAssistant,
    perform_action_mock: AsyncMock,
) -> None:
    """Test a second call to the same device within the window is rejected."""
    device_id = await _setup_loaded_device(hass, perform_action_mock)

    await hass.services.async_call(
        DOMAIN,
        SERVICE_BOOST,
        {
            "device_id": [device_id],
            "boost_enabled": False,
        },
        blocking=True,
    )

    with pytest.raises(HomeAssistantError, match="Rate limit exceeded"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_BOOST,
            {
                "device_id": [device_id],
                "boost_enabled": False,
            },
            blocking=True,
        )

    perform_action_mock.assert_called_once_with("set_boost_off")


async def test_rate_limit_not_consumed_by_invalid_boost(
    hass: HomeAssistant,
    perform_action_mock: AsyncMock,
) -> None:
    """Test a rejected boost call does not consume the rate limit slot."""
    device_id = await _setup_loaded_device(hass, perform_action_mock)

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_BOOST,
            {
                "device_id": [device_id],
                "boost_enabled": True,
            },
            blocking=True,
        )

    await hass.services.async_call(
        DOMAIN,
        SERVICE_BOOST,
        {
            "device_id": [device_id],
            "boost_enabled": True,
            "setpoint_minutes": 30,
        },
        blocking=True,
    )

    perform_action_mock.assert_awaited_once_with("set_boost", 2.0, 30)


async def test_rate_limit_not_consumed_by_failed_lookup(
    hass: HomeAssistant,
    perform_action_mock: AsyncMock,
) -> None:
    """Test a call for an unknown device does not consume the rate limit slot."""
    device_id = await _setup_loaded_device(hass, perform_action_mock)

    with pytest.raises(HomeAssistantError, match="not found"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_BOOST,
            {
                "device_id": ["unknown-device-id"],
                "boost_enabled": False,
            },
            blocking=True,
        )

    await hass.services.async_call(
        DOMAIN,
        SERVICE_BOOST,
        {
            "device_id": [device_id],
            "boost_enabled": False,
        },
        blocking=True,
    )

    perform_action_mock.assert_called_once_with("set_boost_off")


async def test_rate_limit_not_consumed_by_disconnected_device(
    hass: HomeAssistant,
    perform_action_mock: AsyncMock,
) -> None:
    """Test a call while disconnected does not consume the rate limit slot."""
    device_id = await _setup_loaded_device(
        hass, perform_action_mock, connected=False
    )

    with pytest.raises(HomeAssistantError, match="not connected"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_BOOST,
            {
                "device_id": [device_id],
                "boost_enabled": False,
            },
            blocking=True,
        )

    from custom_components.ensto import services

    services._last_triggered.clear()

    coordinator = None
    for entry in hass.config_entries.async_entries(DOMAIN):
        coordinator = entry.runtime_data
    coordinator._connected = True

    await hass.services.async_call(
        DOMAIN,
        SERVICE_BOOST,
        {
            "device_id": [device_id],
            "boost_enabled": False,
        },
        blocking=True,
    )

    perform_action_mock.assert_called_once_with("set_boost_off")
