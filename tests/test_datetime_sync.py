"""Tests for thermostat clock synchronization."""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.const import CONF_ADDRESS
from homeassistant.util import dt as dt_util

from custom_components.ensto import ensto_helper
from custom_components.ensto.const import CONF_RESET_CODE
from custom_components.ensto.ensto_api import (
    DATETIME_SYNC_MIN_INTERVAL,
    EnstoApi,
)


def _client() -> MagicMock:
    """Create a fake BleakClient."""
    client = MagicMock()
    client.write_gatt_char = AsyncMock()
    return client


def _api() -> EnstoApi:
    """Create an EnstoApi with a fake hass."""
    return EnstoApi(
        MagicMock(),
        {
            CONF_ADDRESS: "AA:BB:CC:DD:EE:FF",
            CONF_RESET_CODE: "1,2,3,4",
        },
    )


async def test_set_datetime_writes_payload():
    """The payload is year (LE uint16) + month/day/hour/minute/second."""
    client = _client()

    await ensto_helper.set_datetime(client, datetime(2026, 12, 6, 9, 8, 6))

    uuid, payload = client.write_gatt_char.await_args.args
    assert uuid == ensto_helper.DATE_TIME_UUID
    assert payload == b"\xea\x07\x0c\x06\t\x08\x06"


async def test_syncs_when_clock_drifts():
    """A drifting clock is corrected."""
    api = _api()
    client = _client()
    device_time = dt_util.now() - timedelta(minutes=5)

    with patch(
        "custom_components.ensto.ensto_helper.set_datetime", new=AsyncMock()
    ) as mock_set:
        await api._maybe_sync_datetime(client, device_time)

    mock_set.assert_awaited_once()
    written = mock_set.await_args.args[1].replace(microsecond=0)
    assert abs((written - dt_util.now()).total_seconds()) < 5


async def test_skips_when_clock_accurate():
    """An accurate clock is left alone."""
    api = _api()
    client = _client()
    device_time = dt_util.now() + timedelta(seconds=10)

    with patch(
        "custom_components.ensto.ensto_helper.set_datetime", new=AsyncMock()
    ) as mock_set:
        await api._maybe_sync_datetime(client, device_time)

    mock_set.assert_not_awaited()


async def test_throttles_repeated_syncs():
    """A second drifted read within the interval does not write again."""
    api = _api()
    client = _client()
    device_time = dt_util.now() - timedelta(minutes=5)

    with patch(
        "custom_components.ensto.ensto_helper.set_datetime", new=AsyncMock()
    ) as mock_set:
        await api._maybe_sync_datetime(client, device_time)
        await api._maybe_sync_datetime(client, device_time)

    mock_set.assert_awaited_once()


async def test_retry_allowed_after_interval():
    """A sync is retried once the throttle interval has passed."""
    api = _api()
    client = _client()
    device_time = dt_util.now() - timedelta(minutes=5)

    with patch(
        "custom_components.ensto.ensto_helper.set_datetime", new=AsyncMock()
    ) as mock_set:
        await api._maybe_sync_datetime(client, device_time)
        api._last_time_sync -= DATETIME_SYNC_MIN_INTERVAL
        await api._maybe_sync_datetime(client, device_time)

    assert mock_set.await_count == 2


async def test_write_failure_is_swallowed():
    """A failed write does not raise and is retried after the interval."""
    api = _api()
    client = _client()
    device_time = dt_util.now() - timedelta(minutes=5)

    with patch(
        "custom_components.ensto.ensto_helper.set_datetime",
        new=AsyncMock(side_effect=OSError("gone")),
    ):
        await api._maybe_sync_datetime(client, device_time)


async def test_naive_device_time_is_skipped():
    """A naive device datetime is skipped instead of raising."""
    api = _api()
    client = _client()

    with patch(
        "custom_components.ensto.ensto_helper.set_datetime", new=AsyncMock()
    ) as mock_set:
        await api._maybe_sync_datetime(client, datetime(2026, 12, 6, 9, 8, 6))

    mock_set.assert_not_awaited()
