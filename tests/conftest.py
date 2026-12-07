"""Fixtures and shared helpers for the Ensto tests."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.ensto.const import ENSTO_MANUFACTURER_ID
from custom_components.ensto.models import (
    EnstoThermostatBoostData,
    EnstoThermostatCalendarData,
    EnstoThermostatData,
    EnstoThermostatVacationData,
)

ADDRESS = "AA:BB:CC:DD:EE:FF"
NORMALIZED_ADDRESS = "aa:bb:cc:dd:ee:ff"
DEVICE_NAME = "Kitchen"
RESET_CODE = "1,2,3,4"

PAIRING_MANUFACTURER_DATA = {ENSTO_MANUFACTURER_ID: b"ELTE6-BT;1;1;"}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable custom integrations in all tests."""
    yield


@pytest.fixture(autouse=True)
def mock_btmgmt_socket():
    """Make the Bluetooth management socket unavailable.

    On CI runners the kernel allows opening the PF_BLUETOOTH management
    socket, but pytest-socket blocks the Python socket wrapper, which
    would fail the bluetooth component setup. Raising the same error as
    an environment without a management socket makes habluetooth fall
    back gracefully in all environments.
    """
    try:
        from btsocket.btmgmt_socket import BluetoothSocketError
    except ImportError:
        yield
        return
    with patch(
        "btsocket.btmgmt_socket.open",
        side_effect=BluetoothSocketError(
            "Unable to open PF_BLUETOOTH socket"
        ),
    ):
        yield


@pytest.fixture(autouse=True)
def reset_rate_limiter():
    """Reset the module-level service rate limiter between tests."""
    from custom_components.ensto import services

    services._last_triggered.clear()
    yield
    services._last_triggered.clear()


def service_info(
    address: str = ADDRESS,
    name: str = DEVICE_NAME,
    rssi: int = -58,
    manufacturer_data: dict[int, bytes] | None = None,
) -> SimpleNamespace:
    """Create a fake BluetoothServiceInfoBleak."""
    if manufacturer_data is None:
        manufacturer_data = PAIRING_MANUFACTURER_DATA
    return SimpleNamespace(
        rssi=rssi,
        device=SimpleNamespace(name=name, address=address),
        advertisement=SimpleNamespace(
            rssi=rssi,
            local_name=name,
            service_uuids=[],
            manufacturer_data=manufacturer_data,
        ),
    )


def thermostat_data(**overrides: Any) -> EnstoThermostatData:
    """Create thermostat data with sensible defaults."""
    kwargs: dict[str, Any] = {
        "updated": datetime(2026, 1, 2, 8, 30),
        "name": DEVICE_NAME,
        "room_temperature": 20.5,
        "floor_temperature": 30.0,
        "target_temperature": 25.0,
        "active_mode": 1,
        "target_temperature_min": 5.0,
        "target_temperature_max": 50.0,
        "power_control_cycle": 60,
        "child_lock": False,
        "room_calibration": 0.0,
        "adaptive_control": True,
        "energy_price": 0.12,
        "energy_currency": 1,
        "dst_enabled": True,
        "led_red": 50,
        "led_green": 50,
        "led_blue": 50,
        "relay_state": True,
        "signal_strength": -58,
        "boost": EnstoThermostatBoostData(
            enabled=True,
            remaining_minutes=15,
            setpoint_minutes=30,
            offset_degrees=1.5,
        ),
        "calendar": EnstoThermostatCalendarData(enabled=True, name="Program 1"),
        "vacation": EnstoThermostatVacationData(
            enabled=True,
            start="2026-01-02T08:30:00",
            end="2026-01-09T08:30:00",
            offset_degrees=1.5,
        ),
        "kwh_current_hour": 0.5,
        "kwh_last_25_hours": 1.5,
        "kwh_last_7_days": 10.0,
        "kwh_last_12_months": 100.0,
    }
    kwargs.update(overrides)
    return EnstoThermostatData(**kwargs)


def mock_ble_device(
    address: str = ADDRESS, name: str = DEVICE_NAME
) -> SimpleNamespace:
    """Create a fake BLEDevice."""
    return SimpleNamespace(
        name=name,
        address=address,
        rssi=-58,
        details={},
        metadata=SimpleNamespace(distance=None),
    )


def patch_bluetooth_device(ble_device: SimpleNamespace | None):
    """Patch BLE device lookups used by the integration."""
    return patch(
        "homeassistant.components.bluetooth.async_ble_device_from_address",
        return_value=ble_device,
    )


def patch_api_get_data(data: EnstoThermostatData):
    """Patch the API data fetch used by the coordinator."""
    return patch(
        "custom_components.ensto.ensto_api.EnstoApi.get_data",
        new_callable=AsyncMock,
        return_value=data,
    )
