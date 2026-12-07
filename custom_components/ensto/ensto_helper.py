
"""Ensto BLE protocol helper."""

import asyncio
from binascii import crc_hqx
import calendar
from datetime import datetime, timedelta
import logging
from math import isfinite
import random
import struct
from typing import Any
import unicodedata

from bleak import BleakClient, BleakError
from dateutil import tz
from dateutil.relativedelta import relativedelta

from .const import FLOOR_SENSOR_TYPES

_LOGGER = logging.getLogger(__name__)

# GATT characteristic UUIDs
DEVICE_NAME_UUID = "00002a00-0000-1000-8000-00805f9b34fb"
DATA_UUID = "66ad3e6b-3135-4ada-bb2b-8b22916b21d4"
POWER_UUID = "ecc794d2-c790-4abd-88a5-79abf9417908"
REAL_TIME_POWER_UUID = "c1686f28-fa1b-4791-9eca-35523fb3597e"
CALENDAR_MODE_UUID = "636d45fd-d7be-491f-966c-380f8631b2c6"
VACATION_TIME_UUID = "6584e9c6-4784-41aa-ac09-c899191048ae"
CALENDAR_UUID = "20db94b9-bd18-4f84-bf16-de1163adfd8c"
FLOOR_AREA_UUID = "5c897ab6-354c-443d-9f36-f3f7263868dd"
HEATING_POWER_UUID = "53b7bf87-6cf0-4790-839a-e72d3afbec44"
SENSOR_TYPE_UUID = "f561ce1f-61fb-4fa2-8bef-5fecc949b55b"
ADAPTIVE_CONTROL_UUID = "c2dc85e9-47bf-4968-9562-d2e1980ed4e4"
TEMPERATURE_LIMITS_UUID = "89b4c78f-6d5e-4cfa-8e81-4eca9738bbfd"
DATE_TIME_UUID = "b43f918a-b084-45c8-9b60-df648c4a4a1e"
DAYLIGHT_SAVING_UUID = "e4f66642-ed89-4c73-be57-2158c225bbde"
HEATING_MODE_UUID = "4eb1d6a2-19e0-4809-ba55-4a94e7d9b763"
CALIBRATION_UUID = "1eca4351-b264-4db6-9c59-af4341d6ce69"
POWER_CONTROL_CYCLE_UUID = "2cdb1af8-3f3d-4504-b56e-69a2532bc0b8"
CHILD_LOCK_UUID = "6e3064e2-d9a5-4ca0-9d14-017c59627330"
LED_BRIGHTNESS_UUID = "0bee30ff-ed95-4747-bf1b-01a60f5ff4fc"
ENERGY_UNIT_UUID = "ccf1fe7b-d928-45b1-abba-7a915f2f0c64"
ALARM_CODE_UUID = "644b0534-cdc5-4538-8ba5-1408df8849d4"
MASTER_CONTROL_UUID = "cbcc825b-5841-4852-a4f7-e33f539d4f72"
FORCE_CONTROL_UUID = "7bd74f74-ffae-452e-bb61-b59b2faf96c9"

# Characteristics used for writes
FACTORY_RESET_ID_UUID = "f366dddb-ebe2-43ee-83c0-472ded74c8fa"
BOOST_UUID = "ca3c0685-b708-4cd4-a049-5badd10469e7"
CALENDAR_CONTROL_UUID = "8219bc38-a505-4452-8b6c-165e75cff5db"

NUMBER_OF_SECONDS_IN_A_DAY = 60 * 60 * 24

# GATT read defaults
GATT_READ_RETRIES = 5
GATT_READ_TIMEOUT = 5.0
GATT_MAX_PACKETS = 128

# MTU size handling
# Default MTU for BLE is 23 bytes, but Ensto supports up to 250
# The actual MTU is negotiated during connection
DEFAULT_MTU = 23
MAX_MTU = 250
MIN_MTU = 23

def decode_reset_key(data: bytes | bytearray) -> list[int]:
    """Decode the reset key bytes to a list of integers."""
    if len(data) < 4:
        raise ValueError(f"Reset key too short: {len(data)} bytes")
    # Extract the 4-byte factory reset ID (bytes 0-3)
    return list(data[:4])

def calculate_crc(data: bytes | bytearray) -> int:
    """Calculate the Ensto packet CRC."""
    return crc_hqx(data, 0xFFFF) & 0x3FFF


def validate_gatt_length(
    data: bytes | bytearray,
    expected_length: int,
    characteristic: str,
) -> None:
    """Validate the minimum GATT response length."""
    if len(data) < expected_length:
        raise ValueError(
            f"Invalid response from {characteristic}: "
            f"expected at least {expected_length} bytes, "
            f"received {len(data)}"
        )


def _validate_date(
    year: int,
    month: int,
    day: int,
    characteristic: str,
) -> datetime:
    """Create a datetime and provide characteristic context on failure."""
    try:
        return datetime(year, month, day)
    except ValueError as err:
        raise ValueError(
            f"Invalid date in {characteristic}: "
            f"{year:04d}-{month:02d}-{day:02d}"
        ) from err


def _validate_time(hour: int, minute: int, characteristic: str) -> None:
    """Validate an hour and minute received from a characteristic."""
    if not 0 <= hour <= 23:
        raise ValueError(
            f"Invalid hour in {characteristic}: {hour}"
        )

    if not 0 <= minute <= 59:
        raise ValueError(
            f"Invalid minute in {characteristic}: {minute}"
        )


def parse_heating_power(data: bytes | bytearray) -> int:
    """Decode the signed heating power value."""
    validate_gatt_length(data, 2, HEATING_POWER_UUID)
    power, = struct.unpack("<h", data[:2])

    if power < 0:
        raise ValueError(f"Invalid negative heating power: {power}")

    return power


def _calculate_consumption(power: int, ratio: int) -> float:
    """Calculate energy consumption in kWh from heating duty cycle."""
    if not 0 <= ratio <= 100:
        raise ValueError(f"Invalid heating ratio: {ratio}")

    consumption = ratio / 100 * power / 1000

    if not isfinite(consumption):
        raise ValueError("Invalid energy consumption calculation")

    return round(consumption, 3)


async def read_gatt(
    client: BleakClient,
    uuid: str,
    max_retries: int = GATT_READ_RETRIES,
    timeout: float = GATT_READ_TIMEOUT,
    max_packets: int = GATT_MAX_PACKETS,
    base_delay: float = 0.1,
    max_delay: float = 2.0,
) -> bytearray:
    """Read fragmented GATT data with exponential backoff, CRC, timeout protection, and MTU awareness.

    The CRC and final-packet interpretation are specific to the
    Ensto protocol and should be verified against captured BLE packets.

    MTU negotiation is handled automatically by bleak, but we respect
    the negotiated MTU size for optimal packet sizing.

    Args:
        client: Connected BleakClient instance
        uuid: Characteristic UUID to read
        max_retries: Maximum number of retry attempts per packet
        timeout: Timeout for each individual read operation
        max_packets: Maximum number of packets to read (prevents infinite loops)
        base_delay: Initial delay between retries (seconds)
        max_delay: Maximum delay between retries (seconds)

    Returns:
        Complete data buffer as bytearray

    Raises:
        ValueError: Invalid parameters or empty response
        TimeoutError: Failed to read after max_retries or max_packets
        asyncio.CancelledError: Operation was cancelled
    """
    if max_retries < 1:
        raise ValueError("max_retries must be at least 1")

    if max_packets < 1:
        raise ValueError("max_packets must be at least 1")

    if timeout <= 0:
        raise ValueError("timeout must be positive")

    # Get the negotiated MTU size for optimal performance
    mtu_size = await get_mtu_size(client)

    # Calculate effective data length per packet
    # Ensto protocol: split protocol for characteristics > 20 bytes
    # Data packet length = MTU - 3 (header + 2 bytes overhead)
    effective_data_length = max(mtu_size - 3, MIN_MTU - 3)

    _LOGGER.debug(
        "Reading GATT %s with MTU=%d, effective_data_length=%d, base_delay=%.1fs, max_delay=%.1fs",
        uuid,
        mtu_size,
        effective_data_length,
        base_delay,
        max_delay,
    )

    data_buffer = bytearray()
    crc_previous: int | None = None
    consecutive_failures = 0

    for packet_number in range(max_packets):
        # Calculate delay with exponential backoff and jitter
        if consecutive_failures > 0:
            # Exponential backoff: base_delay * 2^(attempt-1)
            delay = min(base_delay * (2 ** (consecutive_failures - 1)), max_delay)
            # Add jitter (0-25% of delay) to prevent thundering herd
            jitter = delay * 0.25 * random.random()
            total_delay = delay + jitter

            _LOGGER.debug(
                "Retry %d/%d for %s, waiting %.2fs (delay=%.2fs, jitter=%.2fs)",
                consecutive_failures,
                max_retries,
                uuid,
                total_delay,
                delay,
                jitter,
            )
            await asyncio.sleep(total_delay)

        try:
            data = await asyncio.wait_for(
                client.read_gatt_char(uuid),
                timeout=timeout,
            )

            # Reset failure counter on success
            consecutive_failures = 0

        except asyncio.CancelledError:
            raise

        except TimeoutError as err:
            consecutive_failures += 1

            _LOGGER.warning(
                "Timeout reading GATT %s (attempt %d/%d, consecutive_failures=%d)",
                uuid,
                consecutive_failures,
                max_retries,
                consecutive_failures,
            )

            if consecutive_failures >= max_retries:
                raise TimeoutError(
                    f"Failed reading GATT {uuid} after {max_retries} attempts"
                ) from err

            continue  # Will apply backoff at start of next iteration

        except (BleakError, OSError) as err:
            consecutive_failures += 1

            _LOGGER.warning(
                "Error reading GATT %s (attempt %d/%d): %s",
                uuid,
                consecutive_failures,
                max_retries,
                err,
            )

            if consecutive_failures >= max_retries:
                raise TimeoutError(
                    f"Failed reading GATT {uuid} after {max_retries} attempts: {err}"
                ) from err

            continue  # Will apply backoff at start of next iteration

        # Validate response
        if not data:
            raise ValueError(f"Empty GATT response from {uuid}")

        # Process packet
        header = data[0]
        payload = data[1:]
        crc_current = calculate_crc(data)
        is_final = bool(header & 0x40)

        # Deduplication logic
        if crc_previous is None:
            data_buffer.extend(payload)
        elif crc_current != crc_previous:
            if not (
                is_final
                and payload
                and data_buffer.endswith(payload)
            ):
                data_buffer.extend(payload)
        else:
            _LOGGER.debug("Duplicate GATT packet skipped: %s", uuid)

        crc_previous = crc_current

        if is_final:
            _LOGGER.debug(
                "GATT read completed: %s (%d bytes, %d packets, %d retries)",
                uuid,
                len(data_buffer),
                packet_number + 1,
                consecutive_failures,
            )
            return data_buffer

    raise TimeoutError(
        f"GATT packet limit exceeded for {uuid} ({max_packets} packets, {consecutive_failures} consecutive failures)"
    )

async def get_mtu_size(client: BleakClient) -> int:
    """Get the negotiated MTU size from the BLE client."""
    try:
        if not client.is_connected:
            _LOGGER.warning("BLE client is not connected")
            return MIN_MTU

        mtu = client.mtu_size
        _LOGGER.debug("Negotiated MTU size: %d", mtu)
        return mtu
    except AttributeError:
        # Fallback to default if mtu_size is not available
        _LOGGER.debug("MTU size not available, using default: %d", DEFAULT_MTU)
        return DEFAULT_MTU

async def write_gatt_char(
    client: BleakClient,
    uuid: str,
    value: bytes | bytearray,
) -> None:
    """Write a GATT characteristic with response."""
    await client.write_gatt_char(uuid, value, response=True)


async def write_reset_char(
    client: BleakClient,
    reset_key: bytes,
) -> None:
    """Write the factory reset characteristic."""
    await write_gatt_char(client, FACTORY_RESET_ID_UUID, reset_key)
    await asyncio.sleep(1)  # Give device time to reject
    if not client.is_connected:
        raise BleakError("Invalid reset code - device disconnected")


async def read_reset_key(client: BleakClient) -> bytearray:
    """Read the factory reset key."""
    return await client.read_gatt_char(FACTORY_RESET_ID_UUID)


async def write_boost(
    client: BleakClient,
    value: bytes | bytearray,
) -> None:
    """Write the boost characteristic."""
    await write_gatt_char(client, BOOST_UUID, value)


async def get_heating_mode(client: BleakClient) -> dict[str, Any]:
    """Read heating mode."""
    byte_sequence = await client.read_gatt_char(HEATING_MODE_UUID)
    validate_gatt_length(byte_sequence, 1, HEATING_MODE_UUID)

    heating_mode_dict = {
        1: "Floor",
        2: "Room",
        3: "Combination",
        4: "Power",
        5: "Force",
    }

    heating_mode = byte_sequence[0]
    heating_mode_name = heating_mode_dict.get(
        heating_mode,
        f"Unknown ({heating_mode})",
    )

    result = {
        "heatingMode": heating_mode,
        "heatingModeName": heating_mode_name,
    }

    _LOGGER.debug("Heating mode: %s", result)
    return result


def parse_floor_area(data: bytes | bytearray) -> int:
    """Decode the floor area to heat in square meters."""
    validate_gatt_length(data, 2, FLOOR_AREA_UUID)
    (area,) = struct.unpack("<H", data[:2])
    return area


async def get_sensor_dict(client: BleakClient) -> dict[str, Any]:
    """Read external sensor type."""
    byte_sequence = await client.read_gatt_char(SENSOR_TYPE_UUID)
    validate_gatt_length(byte_sequence, 1, SENSOR_TYPE_UUID)

    sensor_type_dict = {
        1: "6,8kOhm",
        2: "10kOhm",
        3: "12kOhm",
        4: "15kOhm",
        5: "20kOhm",
        6: "33kOhm",
        7: "47kOhm",
    }

    sensor_type = byte_sequence[0]
    sensor_type_name = sensor_type_dict.get(
        sensor_type,
        f"Unknown ({sensor_type})",
    )

    result = {
        "sensorType": sensor_type,
        "sensorTypeName": sensor_type_name,
    }

    if len(byte_sequence) >= 13:
        (b_value,) = struct.unpack("<H", byte_sequence[3:5])
        (resistance_at_25c,) = struct.unpack("<H", byte_sequence[9:11])
        (floor_offset_raw,) = struct.unpack("<h", byte_sequence[11:13])
        result.update(
            {
                "sensorBValue": b_value,
                "sensorResistanceAt25C": resistance_at_25c,
                "floorSensorOffset": floor_offset_raw / 10,
            }
        )

    _LOGGER.debug("Sensor type: %s", result)
    return result


async def get_calibration_dict(client: BleakClient) -> dict[str, Any]:
    """Read the room temperature calibration value."""
    byte_sequence = await client.read_gatt_char(CALIBRATION_UUID)
    validate_gatt_length(byte_sequence, 2, CALIBRATION_UUID)

    calibration_raw, = struct.unpack("<h", byte_sequence[0:2])
    if not -50 <= calibration_raw <= 50:
        raise ValueError(f"Invalid calibration value: {calibration_raw}")

    result = {"roomCalibration": calibration_raw / 10}

    _LOGGER.debug("Calibration: %s", result)
    return result


async def get_boost_dict(client: BleakClient) -> dict[str, Any]:
    """Read boost characteristic."""
    byte_sequence = await client.read_gatt_char(BOOST_UUID)
    validate_gatt_length(byte_sequence, 8, BOOST_UUID)

    boost_enabled = byte_sequence[0]
    if boost_enabled not in (0, 1):
        raise ValueError(f"Invalid boost enabled value: {boost_enabled}")

    boost_offset = struct.unpack("<h", byte_sequence[1:3])[0] / 100
    boost_percent = byte_sequence[3]
    boost_setpoint = struct.unpack("<H", byte_sequence[4:6])[0]
    boost_time = struct.unpack("<H", byte_sequence[6:8])[0]

    result = {
        "boostEnabled": bool(boost_enabled),
        "boostOffsetDegrees": boost_offset,
        "boostSetpointMinutes": boost_setpoint,
        "boostPercentage": boost_percent,
        "boostTimeMinutes": boost_time,
    }

    _LOGGER.debug("Boost: %s", result)
    return result


async def _read_floor_sensor_offset(client: BleakClient) -> float:
    """Read the application-stored floor sensor offset (best effort).

    The floor sensor offset lives in the sensor type characteristic and is
    only used by client applications, not by the thermostat itself. The
    manufacturer app applies it to the displayed floor temperature.
    """
    try:
        sensor_dict = await get_sensor_dict(client)
    except (BleakError, OSError, KeyError, ValueError) as err:
        _LOGGER.debug("Floor sensor offset unavailable: %s", err)
        return 0.0

    offset = sensor_dict.get("floorSensorOffset")
    return offset if offset else 0.0


async def get_real_time_dict(client: BleakClient) -> dict[str, Any]:
    """Read real-time thermostat data."""
    byte_sequence = await client.read_gatt_char(DATA_UUID)
    validate_gatt_length(byte_sequence, 20, DATA_UUID)

    _LOGGER.debug(
        "Real-time data raw (%s): %s",
        client.address,
        bytes(byte_sequence).hex(" "),
    )

    # Target temperature: BYTE[0-1], uint16, range 50-500 → 5.0-50.0°C
    target_temp_raw, = struct.unpack("<H", byte_sequence[1:3])
    target_temperature = target_temp_raw * (50.0 / 500)

    # Room temperature: BYTE[3-4], int16, range -50-350 → -5.0-35.0°C
    room_temp_raw, = struct.unpack("<h", byte_sequence[4:6])
    room_temperature = room_temp_raw * (35.0 / 350)

    # Floor temperature: BYTE[5-6], int16, range -50-500 → -5.0-50.0°C
    floor_temp_raw, = struct.unpack("<h", byte_sequence[6:8])
    floor_temperature = floor_temp_raw * (50.0 / 500)
    floor_temperature += await _read_floor_sensor_offset(client)

    # Relay state: BYTE[7], 0=off, 1=on
    active_relay_state = byte_sequence[8]
    if active_relay_state not in (0, 1):
        raise ValueError(f"Invalid relay state: {active_relay_state}")

    # Active mode: BYTE[12], 1=manual, 2=calendar, 3=vacation
    active_mode = byte_sequence[13]

    # Active heating mode: BYTE[13], 1=Floor, 2=Room, 3=Combination, 4=Power, 5=Force
    active_heating_mode = byte_sequence[14]

    # Boost mode: BYTE[14], 0=disable, 1=enable
    boost_mode_enabled = byte_sequence[15]
    if boost_mode_enabled not in (0, 1):
        raise ValueError(f"Invalid boost state: {boost_mode_enabled}")

    # Boost setpoint: BYTE[15-16], uint16, minutes
    boost_setpoint_minutes = struct.unpack("<H", byte_sequence[16:18])[0]

    # Boost remaining: BYTE[17-18], uint16, minutes
    boost_remaining_minutes = struct.unpack("<H", byte_sequence[18:20])[0]

    # Target setting %: BYTE[2], uint8, range 0-100 (payload index 3, after
    # the split-format header byte)
    target_percentage: int | None = byte_sequence[3]
    if target_percentage > 100:
        target_percentage = None

    # Potentiometer absolute %: BYTE[19], uint8, range 0-100 (payload index
    # 20). Only parsed when the device reports it.
    potentiometer_percentage: int | None = None
    if len(byte_sequence) > 20:
        potentiometer_percentage = byte_sequence[20]
        if potentiometer_percentage > 100:
            potentiometer_percentage = None

    result = {
        "roomTemperature": round(room_temperature, 2),
        "targetTemperature": round(target_temperature, 2),
        "floorTemperature": round(floor_temperature, 2),
        "targetPercentage": target_percentage,
        "potentiometerPercentage": potentiometer_percentage,
        "heat": bool(active_relay_state),
        "activeMode": active_mode,
        "heatingMode": active_heating_mode,
        "boostEnabled": bool(boost_mode_enabled),
        "boostSetpointMinutes": boost_setpoint_minutes,
        "boostRemainingMinutes": boost_remaining_minutes,
    }

    _LOGGER.debug("Real-time data: %s", result)
    return result


async def get_monitoring_dict(client: BleakClient) -> dict[str, Any]:
    """Read historical heating consumption data."""
    heating_bytes = await client.read_gatt_char(HEATING_POWER_UUID)
    power = parse_heating_power(heating_bytes)

    byte_sequence = await read_gatt(client, POWER_UUID)

    # The current parser accesses data_pairs[43].
    minimum_length = 3 + 44
    validate_gatt_length(
        byte_sequence,
        minimum_length,
        POWER_UUID,
    )

    header_bytes = byte_sequence[0:3]
    data_pairs = byte_sequence[3:]

    header = _validate_date(
        2000 + header_bytes[2],
        header_bytes[1],
        header_bytes[0],
        POWER_UUID,
    )

    monitoring_dict: dict[str, Any] = {
        "onOffRatio7Days": [],
    }

    # Daily history.
    for i in range(0, 16, 2):
        delta_day = data_pairs[i]
        ratio = data_pairs[i + 1]

        timestamp = header - relativedelta(days=delta_day)
        consumption = (
            ratio / 100
            * power / 1000
            * NUMBER_OF_SECONDS_IN_A_DAY
            / 3600
        )

        monitoring_dict["onOffRatio7Days"].append(
            {
                "timestamp": timestamp.isoformat(),
                "ratio": ratio,
                "consumption": round(consumption, 3),
            }
        )

    # Monthly history.
    header2_year = 2000 + data_pairs[17]
    header2_month = data_pairs[16]

    if not 1 <= header2_month <= 12:
        raise ValueError(
            f"Invalid monitoring month: {header2_month}"
        )

    header2 = datetime(
        header2_year,
        header2_month,
        calendar.monthrange(header2_year, header2_month)[1],
    )

    monthly_records = []

    for i in range(18, 44, 2):
        delta_month = data_pairs[i]
        ratio = data_pairs[i + 1]

        timestamp = header2 - relativedelta(months=delta_month)
        days = calendar.monthrange(
            timestamp.year,
            timestamp.month,
        )[1]

        consumption = (
            ratio / 100
            * power / 1000
            * NUMBER_OF_SECONDS_IN_A_DAY
            * days
            / 3600
        )

        monthly_records.append(
            {
                "timestamp": timestamp.isoformat(),
                "ratio": ratio,
                "consumption": round(consumption, 3),
            }
        )

    monitoring_dict["onOffRatio12Months"] = monthly_records

    return monitoring_dict


async def get_realtime_power_dict(client: BleakClient) -> list[dict[str, Any]]:
    """Read real-time hourly heating consumption."""
    heating_bytes = await client.read_gatt_char(HEATING_POWER_UUID)
    power = parse_heating_power(heating_bytes)

    byte_sequence = await read_gatt(client, REAL_TIME_POWER_UUID)

    validate_gatt_length(
        byte_sequence,
        4,
        REAL_TIME_POWER_UUID,
    )

    header_bytes = byte_sequence[0:4]
    data_pairs = byte_sequence[4:]

    if len(data_pairs) % 2:
        raise ValueError(
            "Incomplete real-time power data"
        )

    header = _validate_date(
        2000 + header_bytes[3],
        header_bytes[2],
        header_bytes[1],
        REAL_TIME_POWER_UUID,
    ).replace(hour=header_bytes[0])

    if not 0 <= header_bytes[0] <= 23:
        raise ValueError(
            f"Invalid hour in {REAL_TIME_POWER_UUID}: "
            f"{header_bytes[0]}"
        )

    records = []

    for i in range(0, len(data_pairs), 2):
        delta_hour = data_pairs[i]
        ratio = data_pairs[i + 1]

        timestamp = header - timedelta(hours=delta_hour)
        consumption = _calculate_consumption(power, ratio)

        records.append(
            {
                "timestamp": timestamp.isoformat(),
                "delta_hour": delta_hour,
                "ratio": ratio,
                "consumption": consumption,
            }
        )

    return records


async def get_calendar_day_dict(
    client: BleakClient,
    header: datetime,
) -> dict[str, Any]:
    """Read the weekly calendar program."""
    calendar_days = []
    current_weekday = header.weekday()

    for day in range(1, 8):
        weekday = day - 1
        delta_day = weekday - current_weekday

        await write_gatt_char(
            client,
            CALENDAR_CONTROL_UUID,
            bytes([day]),
        )

        byte_sequence = await read_gatt(client, CALENDAR_UUID)
        validate_gatt_length(byte_sequence, 1, CALENDAR_UUID)

        data_pairs = byte_sequence[1:]

        # Each calendar program uses an eight-byte record.
        if len(data_pairs) % 8:
            raise ValueError(
                f"Incomplete calendar program data for day {day}: "
                f"{len(data_pairs)} bytes"
            )

        programs = []

        for i in range(0, len(data_pairs), 8):
            hours_from = data_pairs[i]
            minutes_from = data_pairs[i + 1]
            hours_to = data_pairs[i + 2]
            minutes_to = data_pairs[i + 3]

            # Preserve the original Ensto all-day schedule handling.
            if hours_to == 0 and hours_from == 0:
                hours_to = 23
                minutes_to = 59

            _validate_time(
                hours_from,
                minutes_from,
                CALENDAR_UUID,
            )
            _validate_time(
                hours_to,
                minutes_to,
                CALENDAR_UUID,
            )

            timestamp_from = header.replace(
                minute=minutes_from,
                hour=hours_from,
                second=0,
                microsecond=0,
            ) + timedelta(days=delta_day)

            timestamp_to = header.replace(
                minute=minutes_to,
                hour=hours_to,
                second=0,
                microsecond=0,
            ) + timedelta(days=delta_day)

            temperature, = struct.unpack(
                "<h",
                data_pairs[i + 4:i + 6],
            )
            temperature_offset = temperature / 100

            percent = round(
                data_pairs[i + 6] / 255 * 100,
                2,
            )

            enabled = data_pairs[i + 7]

            programs.append(
                {
                    "timestamp_from": timestamp_from.isoformat(),
                    "timestamp_to": timestamp_to.isoformat(),
                    "offsetTemperature": temperature_offset,
                    "offsetPercent": percent,
                    "enabled": bool(enabled),
                }
            )

        calendar_days.append(
            {
                "day": calendar.day_name[weekday],
                "programs": programs,
            }
        )

    # Read the calendar name.
    await write_gatt_char(
        client,
        CALENDAR_CONTROL_UUID,
        bytes([8]),
    )

    byte_sequence = await read_gatt(client, CALENDAR_UUID)
    validate_gatt_length(byte_sequence, 1, CALENDAR_UUID)

    name = ""

    if byte_sequence[0] == 8:
        name = get_normalized(byte_sequence[1:])

    return {
        "name": name,
        "days": calendar_days,
    }


async def get_calendar_name(client: BleakClient) -> str:
    """Read calendar name."""
    await write_gatt_char(
        client,
        CALENDAR_CONTROL_UUID,
        bytes([8]),
    )

    byte_sequence = await read_gatt(client, CALENDAR_UUID)
    validate_gatt_length(byte_sequence, 1, CALENDAR_UUID)

    if byte_sequence[0] != 8:
        return ""

    return get_normalized(byte_sequence[1:])


async def get_vacation_dict(
    client: BleakClient,
) -> dict[str, Any]:
    """Read vacation settings."""
    byte_sequence = await client.read_gatt_char(VACATION_TIME_UUID)

    validate_gatt_length(
        byte_sequence,
        15,
        VACATION_TIME_UUID,
    )

    timestamp_from = datetime(
        2000 + byte_sequence[0],
        byte_sequence[1],
        byte_sequence[2],
        byte_sequence[3],
        byte_sequence[4],
    )

    timestamp_to = datetime(
        2000 + byte_sequence[5],
        byte_sequence[6],
        byte_sequence[7],
        byte_sequence[8],
        byte_sequence[9],
    )

    temperature, = struct.unpack(
        "<h",
        byte_sequence[10:12],
    )

    enabled = byte_sequence[14]

    if enabled not in (0, 1):
        raise ValueError(
            f"Invalid vacation enabled value: {enabled}"
        )

    result = {
        "dateFrom": timestamp_from.isoformat(),
        "dateTo": timestamp_to.isoformat(),
        "offsetTemperature": temperature / 100,
        "enabled": bool(enabled),
    }

    _LOGGER.debug("Vacation: %s", result)
    return result


async def get_temperature_limits(client: BleakClient) -> dict[str, Any]:
    """Read the allowed target temperature limits."""
    limits_bytes = await client.read_gatt_char(TEMPERATURE_LIMITS_UUID)
    validate_gatt_length(limits_bytes, 4, TEMPERATURE_LIMITS_UUID)

    (low,) = struct.unpack("<h", limits_bytes[0:2])
    (high,) = struct.unpack("<h", limits_bytes[2:4])

    result = {"low": low / 100, "high": high / 100}

    _LOGGER.debug("Temperature limits: %s", result)
    return result


async def get_information_dict(
    client: BleakClient,
    device_name: str,
    date_time: datetime,
) -> dict[str, Any]:
    """Read device information."""
    floor_bytes = await client.read_gatt_char(FLOOR_AREA_UUID)
    validate_gatt_length(floor_bytes, 2, FLOOR_AREA_UUID)
    area, = struct.unpack("<h", floor_bytes[:2])

    heating_bytes = await client.read_gatt_char(HEATING_POWER_UUID)
    power = parse_heating_power(heating_bytes)

    sensor_json_dict = await get_sensor_dict(client)

    adaptive_bytes = await client.read_gatt_char(ADAPTIVE_CONTROL_UUID)
    validate_gatt_length(adaptive_bytes, 1, ADAPTIVE_CONTROL_UUID)
    adaptive = adaptive_bytes[0]

    temperature_limits = await get_temperature_limits(client)

    heating_mode_json_dict = await get_heating_mode(client)

    return {
        "name": device_name,
        "floorArea": area,
        "heatingPower": power,
        "sensor": sensor_json_dict,
        "adaptive": adaptive,
        "temperatureLimits": temperature_limits,
        "datetime": date_time.isoformat(),
        "heatingMode": heating_mode_json_dict,
    }


async def get_datetime(client: BleakClient) -> datetime:
    """Read thermostat date and time."""
    date_time_bytes = await client.read_gatt_char(DATE_TIME_UUID)
    validate_gatt_length(date_time_bytes, 7, DATE_TIME_UUID)

    year = int.from_bytes(
        date_time_bytes[:2],
        byteorder="little",
    )

    daylight_saving_bytes = await client.read_gatt_char(
        DAYLIGHT_SAVING_UUID
    )
    validate_gatt_length(
        daylight_saving_bytes,
        2,
        DAYLIGHT_SAVING_UUID,
    )

    offset = int.from_bytes(
        daylight_saving_bytes[-2:],
        byteorder="little",
    )

    timezone = tz.tzoffset("Europe/Helsinki", offset * 60)

    try:
        return datetime(
            year,
            date_time_bytes[2],
            date_time_bytes[3],
            date_time_bytes[4],
            date_time_bytes[5],
            date_time_bytes[6],
            tzinfo=timezone,
        )
    except ValueError as err:
        raise ValueError(
            "Invalid thermostat date/time response"
        ) from err


async def set_datetime(client: BleakClient, date_time: datetime) -> None:
    """Write the thermostat wall clock.

    Payload layout (spec 2.2.2): year as little-endian uint16 followed by
    month, day, hour, minute and second bytes.
    """
    payload = date_time.year.to_bytes(2, byteorder="little") + bytes(
        (
            date_time.month,
            date_time.day,
            date_time.hour,
            date_time.minute,
            date_time.second,
        )
    )
    await write_gatt_char(client, DATE_TIME_UUID, payload)


def get_normalized(data: bytes | bytearray | str) -> str:
    """Convert BLE data to a normalized, unaccented ASCII string.

    Names are UTF-8 when set by the app but devices may store latin-1,
    so latin-1 is used as a fallback instead of dropping the bytes.
    Accented characters are transliterated to their base letter
    (ä -> a, ö -> o, å -> a) so entity IDs and diagnostics stay ASCII.
    """
    if isinstance(data, str):
        raw_data = data.encode("utf-8", errors="ignore")
    elif isinstance(data, (bytes, bytearray)):
        raw_data = bytes(data)
    else:
        raise TypeError(
            f"Expected bytes, bytearray or str, got {type(data)}"
        )

    null_index = raw_data.find(b"\x00")
    if null_index != -1:
        raw_data = raw_data[:null_index]

    try:
        raw_string = raw_data.decode("utf-8")
    except UnicodeDecodeError:
        raw_string = raw_data.decode("latin-1")

    decomposed = unicodedata.normalize("NFD", raw_string)
    unaccented = "".join(
        character
        for character in decomposed
        if not unicodedata.combining(character)
    )

    return unicodedata.normalize("NFC", unaccented).strip("\x00 \t\r\n")


async def get_calendar_mode(client: BleakClient) -> int:
    """Read calendar mode."""
    calendar_mode_bytes = await client.read_gatt_char(
        CALENDAR_MODE_UUID
    )
    validate_gatt_length(
        calendar_mode_bytes,
        1,
        CALENDAR_MODE_UUID,
    )

    return calendar_mode_bytes[0]


ALARM_FLAGS = {
    0x01: "sensor_fault",
    0x02: "low_limit",
    0x04: "high_limit",
    0x08: "invalid_vacation",
    0x10: "invalid_calendar",
    0x20: "floor_sensor_missing",
    0x40: "floor_sensor_broken",
    0x80: "room_sensor_missing",
}


async def get_daylight_saving_dict(client: BleakClient) -> dict[str, Any]:
    """Read the day-light saving configuration."""
    dst_bytes = await client.read_gatt_char(DAYLIGHT_SAVING_UUID)
    validate_gatt_length(dst_bytes, 8, DAYLIGHT_SAVING_UUID)

    (winter_to_summer,) = struct.unpack("<h", dst_bytes[2:4])
    (summer_to_winter,) = struct.unpack("<h", dst_bytes[4:6])
    (timezone_offset,) = struct.unpack("<h", dst_bytes[6:8])

    result = {
        "enabled": bool(dst_bytes[0]),
        "winterToSummerOffsetHours": winter_to_summer,
        "summerToWinterOffsetHours": summer_to_winter,
        "timezoneOffsetMinutes": timezone_offset,
    }

    _LOGGER.debug("Daylight saving: %s", result)
    return result


async def get_power_control_cycle(client: BleakClient) -> int:
    """Read the power control cycle in minutes (30-180)."""
    cycle_bytes = await client.read_gatt_char(POWER_CONTROL_CYCLE_UUID)
    validate_gatt_length(cycle_bytes, 1, POWER_CONTROL_CYCLE_UUID)

    return cycle_bytes[0]


async def get_child_lock_dict(client: BleakClient) -> dict[str, Any]:
    """Read the child lock state (application memory register)."""
    lock_bytes = await client.read_gatt_char(CHILD_LOCK_UUID)
    validate_gatt_length(lock_bytes, 3, CHILD_LOCK_UUID)

    (lock_value,) = struct.unpack("<H", lock_bytes[1:3])

    result = {
        "enabled": bool(lock_bytes[0]),
        "lockValue": lock_value,
    }

    _LOGGER.debug("Child lock: %s", result)
    return result


async def get_led_brightness_dict(client: BleakClient) -> dict[str, Any]:
    """Read the LED brightness values (0-100 per channel)."""
    led_bytes = await client.read_gatt_char(LED_BRIGHTNESS_UUID)
    validate_gatt_length(led_bytes, 3, LED_BRIGHTNESS_UUID)

    result = {
        "red": led_bytes[0],
        "green": led_bytes[1],
        "blue": led_bytes[2],
    }

    _LOGGER.debug("LED brightness: %s", result)
    return result


async def get_energy_unit_dict(client: BleakClient) -> dict[str, Any]:
    """Read the application-stored energy unit and price."""
    unit_bytes = await client.read_gatt_char(ENERGY_UNIT_UUID)
    validate_gatt_length(unit_bytes, 4, ENERGY_UNIT_UUID)

    (price,) = struct.unpack("<H", unit_bytes[2:4])

    result = {
        "currency": unit_bytes[0],
        "price": price / 100,
    }

    _LOGGER.debug("Energy unit: %s", result)
    return result


async def get_alarm_code_dict(client: BleakClient) -> dict[str, Any]:
    """Read the active alarm code bitmask and decoded alarm names."""
    alarm_bytes = await client.read_gatt_char(ALARM_CODE_UUID)
    validate_gatt_length(alarm_bytes, 1, ALARM_CODE_UUID)

    code = alarm_bytes[0]

    result = {
        "code": code,
        "alarms": [
            name
            for flag, name in ALARM_FLAGS.items()
            if code & flag
        ],
    }

    _LOGGER.debug("Alarm code: %s", result)
    return result


async def get_master_control_dict(client: BleakClient) -> dict[str, Any]:
    """Read the master/slave operation state."""
    master_bytes = await client.read_gatt_char(MASTER_CONTROL_UUID)
    validate_gatt_length(master_bytes, 2, MASTER_CONTROL_UUID)

    result = {
        "state": master_bytes[0],
        "slaveCount": master_bytes[1],
    }

    _LOGGER.debug("Master control: %s", result)
    return result


async def get_settings_dict(client: BleakClient) -> dict[str, Any]:
    """Read additional device settings, best-effort per characteristic."""

    async def _optional(reader, key):
        try:
            return await reader(client)
        except Exception as err:
            _LOGGER.warning("Optional read failed (%s): %s", key, err)
            return None

    return {
        "daylightSaving": await _optional(
            get_daylight_saving_dict, "daylightSaving"
        ),
        "powerControlCycle": await _optional(
            get_power_control_cycle, "powerControlCycle"
        ),
        "childLock": await _optional(get_child_lock_dict, "childLock"),
        "ledBrightness": await _optional(
            get_led_brightness_dict, "ledBrightness"
        ),
        "energyUnit": await _optional(get_energy_unit_dict, "energyUnit"),
        "alarmCode": await _optional(get_alarm_code_dict, "alarmCode"),
        "masterControl": await _optional(
            get_master_control_dict, "masterControl"
        ),
    }


async def get_device_name(client: BleakClient) -> str:
    """Read device name from GATT characteristic.

    Args:
        client: Connected BleakClient instance (managed by caller via async with)

    Returns:
        Normalized device name string

    Note:
        This function assumes the client is already connected and authenticated.
        Connection management should be handled by the caller using async with.
    """
    device_name_bytes = await client.read_gatt_char(
        DEVICE_NAME_UUID
    )
    return get_normalized(device_name_bytes)

async def get_json_dict(client: BleakClient) -> dict[str, Any]:
    """Read and gather all thermostat information."""
    device_name = await get_device_name(client)
    date_time = await get_datetime(client)

    real_time_json_dict = await get_real_time_dict(client)
    monitoring_json_dict = await get_monitoring_dict(client)
    real_time_power_json_dict = await get_realtime_power_dict(client)
    calibration_json_dict = await get_calibration_dict(client)

    calendar_mode = await get_calendar_mode(client)
    calendar_json_dict = await get_calendar_day_dict(
        client,
        date_time,
    )

    vacation_json_dict = await get_vacation_dict(client)

    information_json_dict = await get_information_dict(
        client,
        device_name,
        date_time,
    )

    settings_json_dict = await get_settings_dict(client)

    try:
        boost_json_dict = await get_boost_dict(client)
    except (BleakError, OSError, ValueError) as err:
        _LOGGER.warning("Boost read failed: %s", err)
        boost_json_dict = None

    result = {
        "information": information_json_dict,
        "realtime": real_time_json_dict,
        "settings": settings_json_dict,
        "boost": boost_json_dict,
        "vacation": vacation_json_dict,
        "calendar": {
            "mode": calendar_mode,
            "days": calendar_json_dict,
        },
        "power": real_time_power_json_dict,
        "calibration": calibration_json_dict,
    }

    result.update(monitoring_json_dict)

    return result


def create_boost_byte_array(
    boost_enabled: bool,
    boost_offset_degrees: float,
    boost_offset_percentage: int,
    boost_time_set_point: int,
    boost_time_minutes: int,
) -> bytearray:
    """Create the Ensto boost characteristic payload."""
    offset = round(boost_offset_degrees * 100)

    if not -32768 <= offset <= 32767:
        raise ValueError(
            "Boost offset is outside the supported range"
        )

    if not 0 <= boost_offset_percentage <= 255:
        raise ValueError(
            "Boost percentage must be between 0 and 255"
        )

    if not 0 <= boost_time_set_point <= 65535:
        raise ValueError(
            "Boost setpoint is outside the supported range"
        )

    if not 0 <= boost_time_minutes <= 65535:
        raise ValueError(
            "Boost duration is outside the supported range"
        )

    return bytearray(
        struct.pack(
            "<BhBHH",
            int(boost_enabled),
            offset,
            boost_offset_percentage,
            boost_time_set_point,
            boost_time_minutes,
        )
    )


async def set_boost(
    client: BleakClient,
    reset_code: bytes,
    boost_enabled: bool,
    boost_offset_degrees: float,
    boost_time_set_point: int,
) -> bool:
    """Set boost configuration."""
    boost_offset_percentage = 0
    boost_time_minutes = 0

    publish_msg = create_boost_byte_array(
        boost_enabled,
        boost_offset_degrees,
        boost_offset_percentage,
        boost_time_set_point,
        boost_time_minutes,
    )

    # Pairing: write the factory reset ID before writing boost.
    await write_reset_char(client, reset_code)
    await write_boost(client, publish_msg)

    _LOGGER.info(
        "Wrote boost configuration to device %s",
        client.address,
    )

    return True
async def set_vacation(
    client: BleakClient,
    reset_code: bytes,
    date_from: datetime,
    date_to: datetime,
    offset_temperature: float,
    enabled: bool,
) -> bool:
    """Set vacation settings on the device.

    Args:
        client: Connected BLE client
        reset_code: Factory reset code for pairing
        date_from: Vacation start datetime
        date_to: Vacation end datetime
        offset_temperature: Temperature offset in degrees (-50.0 to +50.0)
        enabled: Whether vacation mode is enabled
    """
    # Validate temperature offset range
    offset_raw = round(offset_temperature * 100)
    if not -5000 <= offset_raw <= 5000:
        raise ValueError(
            f"Vacation temperature offset {offset_temperature}°C is out of range "
            "(-50.0 to +50.0°C)"
        )

    # Validate dates
    if date_to <= date_from:
        raise ValueError("End date must be after start date")

    # Pack date_from (bytes 0-4): year-2000, month, day, hour, minute
    from_bytes = bytearray([
        date_from.year - 2000,
        date_from.month,
        date_from.day,
        date_from.hour,
        date_from.minute,
    ])

    # Pack date_to (bytes 5-9)
    to_bytes = bytearray([
        date_to.year - 2000,
        date_to.month,
        date_to.day,
        date_to.hour,
        date_to.minute,
    ])

    # Pack temperature offset (bytes 10-11): int16 little-endian
    offset_bytes = struct.pack("<h", offset_raw)

    # Bytes 12-13: Reserved (padding)
    padding_bytes = b"\x00\x00"

    # Byte 14: enabled flag (0 or 1)
    enabled_byte = b"\x01" if enabled else b"\x00"

    # Build full 15-byte payload
    payload = (
        from_bytes
        + to_bytes
        + offset_bytes
        + padding_bytes
        + enabled_byte
    )

    if len(payload) != 15:
        raise ValueError(
            f"Vacation payload must be 15 bytes, got {len(payload)}"
        )

    # Pairing: write factory reset ID before vacation data
    await write_reset_char(client, reset_code)
    await write_gatt_char(client, VACATION_TIME_UUID, payload)

    _LOGGER.info(
        "Set vacation on %s: %s to %s, offset=%s°C, enabled=%s",
        client.address,
        date_from.isoformat(),
        date_to.isoformat(),
        offset_temperature,
        enabled,
    )

    return True


async def set_heating_mode(
    client: BleakClient,
    reset_code: bytes,
    heating_mode: int,
) -> bool:
    """Set the heating mode on the device.

    Args:
        client: Connected BLE client
        reset_code: Factory reset code for pairing
        heating_mode: 1=Floor, 2=Room, 3=Combination, 4=Power, 5=Force

    The device silently switches to power mode on invalid values, so the
    mode is validated before writing.
    """
    if heating_mode not in (1, 2, 3, 4, 5):
        raise ValueError(
            f"Invalid heating mode: {heating_mode} "
            "(expected 1=Floor, 2=Room, 3=Combination, 4=Power, 5=Force)"
        )

    # Pairing: write factory reset ID before heating mode data
    await write_reset_char(client, reset_code)
    await write_gatt_char(client, HEATING_MODE_UUID, bytes([heating_mode]))

    _LOGGER.info(
        "Set heating mode to %s on %s",
        heating_mode,
        client.address,
    )

    return True


async def set_floor_limits(
    client: BleakClient,
    reset_code: bytes,
    low: float,
    high: float,
) -> bool:
    """Write the floor temperature limits (combination mode).

    Values are stored as hundredths of a degree. The thermostat ignores
    invalid parameters, so the spec constraints are enforced here: both
    limits must stay within 5-50 °C and the high limit must be at least
    8 degrees above the low limit.
    """
    if not 5 <= low <= 50 or not 5 <= high <= 50:
        raise ValueError(
            f"Floor limits out of range (5-50 °C): low={low}, high={high}"
        )

    if high - low < 8:
        raise ValueError(
            f"High floor limit must be at least 8 °C above the low limit: "
            f"low={low}, high={high}"
        )

    payload = struct.pack(
        "<HH",
        round(low * 100),
        round(high * 100),
    )

    await write_reset_char(client, reset_code)
    await write_gatt_char(client, TEMPERATURE_LIMITS_UUID, payload)

    _LOGGER.info(
        "Set floor limits on %s: low=%s °C, high=%s °C",
        client.address,
        low,
        high,
    )

    return True


async def set_calibration_offset(
    client: BleakClient,
    reset_code: bytes,
    offset: float,
) -> bool:
    """Write the room temperature calibration offset (-5 to +5 °C)."""
    if not -5 <= offset <= 5:
        raise ValueError(f"Calibration offset out of range (-5 to +5 °C): {offset}")

    payload = struct.pack("<h", round(offset * 10))

    await write_reset_char(client, reset_code)
    await write_gatt_char(client, CALIBRATION_UUID, payload)

    _LOGGER.info(
        "Set room calibration offset to %s °C on %s",
        offset,
        client.address,
    )

    return True


async def set_power_control_cycle(
    client: BleakClient,
    reset_code: bytes,
    minutes: int,
) -> bool:
    """Write the power control cycle (30-180 minutes)."""
    if not 30 <= minutes <= 180:
        raise ValueError(f"Power control cycle out of range (30-180 min): {minutes}")

    await write_reset_char(client, reset_code)
    await write_gatt_char(
        client,
        POWER_CONTROL_CYCLE_UUID,
        bytes([int(minutes)]),
    )

    _LOGGER.info(
        "Set power control cycle to %s minutes on %s",
        minutes,
        client.address,
    )

    return True


async def set_child_lock(
    client: BleakClient,
    reset_code: bytes,
    enabled: bool,
    lock_value: int = 0,
) -> bool:
    """Write the child lock register (application memory register)."""
    if not 0 <= lock_value <= 9999:
        raise ValueError(f"Invalid child lock value: {lock_value}")

    payload = bytes([1 if enabled else 0]) + struct.pack("<H", lock_value)

    await write_reset_char(client, reset_code)
    await write_gatt_char(client, CHILD_LOCK_UUID, payload)

    _LOGGER.info(
        "Set child lock to %s on %s",
        enabled,
        client.address,
    )

    return True


async def set_adaptive_control(
    client: BleakClient,
    reset_code: bytes,
    enabled: bool,
) -> bool:
    """Enable or disable adaptive temperature control."""
    await write_reset_char(client, reset_code)
    await write_gatt_char(
        client,
        ADAPTIVE_CONTROL_UUID,
        bytes([1 if enabled else 0]),
    )

    _LOGGER.info(
        "Set adaptive control to %s on %s",
        enabled,
        client.address,
    )

    return True


async def set_force_percentage(
    client: BleakClient,
    reset_code: bytes,
    percentage: int,
) -> bool:
    """Write the force control potentiometer setpoint (0-100 %).

    The spec: writing this characteristic brings the device into force
    control mode where no other modes are used.
    """
    if not 0 <= percentage <= 100:
        raise ValueError(f"Force percentage out of range (0-100): {percentage}")

    await write_reset_char(client, reset_code)
    await write_gatt_char(
        client,
        FORCE_CONTROL_UUID,
        bytes([int(percentage)]),
    )

    _LOGGER.info(
        "Set force control percentage to %s %% on %s",
        percentage,
        client.address,
    )

    return True


async def set_energy_unit(
    client: BleakClient,
    reset_code: bytes,
    currency: int,
    price: float,
) -> bool:
    """Write the application-stored energy unit and price.

    The price is stored in hundredths (1.2 -> 120). The currency is the
    numeric code already stored on the device and is preserved when only
    changing the price.
    """
    if not 0 <= currency <= 255:
        raise ValueError(f"Invalid energy currency code: {currency}")

    if not 0 <= price * 100 <= 0xFFFF:
        raise ValueError(f"Energy price out of range: {price}")

    payload = struct.pack(
        "<BBH",
        int(currency),
        0,
        round(price * 100),
    )

    await write_reset_char(client, reset_code)
    await write_gatt_char(client, ENERGY_UNIT_UUID, payload)

    _LOGGER.info(
        "Set energy unit on %s: currency=%s, price=%s",
        client.address,
        currency,
        price,
    )

    return True


async def set_heating_power(
    client: BleakClient,
    reset_code: bytes,
    watts: int,
) -> bool:
    """Write the application-stored heating power (0-9999 W)."""
    if not 0 <= watts <= 9999:
        raise ValueError(f"Heating power out of range (0-9999 W): {watts}")

    await write_reset_char(client, reset_code)
    await write_gatt_char(
        client,
        HEATING_POWER_UUID,
        struct.pack("<H", int(watts)),
    )

    _LOGGER.info(
        "Set heating power to %s W on %s",
        watts,
        client.address,
    )

    return True


async def set_floor_area_value(
    client: BleakClient,
    reset_code: bytes,
    area: int,
) -> bool:
    """Write the application-stored floor area to heat."""
    if not 0 <= area <= 0xFFFF:
        raise ValueError(f"Floor area out of range: {area}")

    await write_reset_char(client, reset_code)
    await write_gatt_char(
        client,
        FLOOR_AREA_UUID,
        struct.pack("<H", int(area)),
    )

    _LOGGER.info(
        "Set floor area to %s m2 on %s",
        area,
        client.address,
    )

    return True


async def set_floor_sensor_type(
    client: BleakClient,
    reset_code: bytes,
    sensor_type: int,
) -> bool:
    """Write the floor sensor type, keeping the stored sensor parameters.

    The sensor configuration is a 13-byte record; only BYTE[0] (the sensor
    type) is replaced and the application-stored parameters are written
    back unchanged.
    """
    if sensor_type not in FLOOR_SENSOR_TYPES:
        raise ValueError(f"Invalid floor sensor type: {sensor_type}")

    current = await client.read_gatt_char(SENSOR_TYPE_UUID)
    validate_gatt_length(current, 13, SENSOR_TYPE_UUID)

    payload = bytes([sensor_type]) + bytes(current[1:13])

    await write_reset_char(client, reset_code)
    await write_gatt_char(client, SENSOR_TYPE_UUID, payload)

    _LOGGER.info(
        "Set floor sensor type to %s on %s",
        FLOOR_SENSOR_TYPES[sensor_type],
        client.address,
    )

    return True


LED_CHANNELS = ("red", "green", "blue")


async def set_led_channel(
    client: BleakClient,
    reset_code: bytes,
    channel: str,
    value: int,
) -> bool:
    """Write one LED brightness channel (0-100), preserving the others."""
    if channel not in LED_CHANNELS:
        raise ValueError(f"Invalid LED channel: {channel}")

    if not 0 <= value <= 100:
        raise ValueError(f"LED brightness out of range (0-100): {value}")

    current = await client.read_gatt_char(LED_BRIGHTNESS_UUID)
    validate_gatt_length(current, 3, LED_BRIGHTNESS_UUID)

    payload = bytearray(current[:3])
    payload[LED_CHANNELS.index(channel)] = int(value)

    await write_reset_char(client, reset_code)
    await write_gatt_char(client, LED_BRIGHTNESS_UUID, bytes(payload))

    _LOGGER.info(
        "Set LED %s brightness to %s on %s",
        channel,
        value,
        client.address,
    )

    return True


async def set_energy_currency(
    client: BleakClient,
    reset_code: bytes,
    currency: int,
) -> bool:
    """Write the energy currency code, preserving the stored price."""
    if not 0 <= currency <= 255:
        raise ValueError(f"Invalid energy currency code: {currency}")

    current = await client.read_gatt_char(ENERGY_UNIT_UUID)
    validate_gatt_length(current, 4, ENERGY_UNIT_UUID)

    payload = bytes([int(currency)]) + bytes(current[1:4])

    await write_reset_char(client, reset_code)
    await write_gatt_char(client, ENERGY_UNIT_UUID, payload)

    _LOGGER.info(
        "Set energy currency to %s on %s",
        currency,
        client.address,
    )

    return True


async def set_daylight_saving_enabled(
    client: BleakClient,
    reset_code: bytes,
    enabled: bool,
) -> bool:
    """Enable or disable the day-light saving logic, keeping the offsets."""
    current = await client.read_gatt_char(DAYLIGHT_SAVING_UUID)
    validate_gatt_length(current, 8, DAYLIGHT_SAVING_UUID)

    payload = bytes([1 if enabled else 0]) + bytes(current[1:8])

    await write_reset_char(client, reset_code)
    await write_gatt_char(client, DAYLIGHT_SAVING_UUID, payload)

    _LOGGER.info(
        "Set day-light saving to %s on %s",
        enabled,
        client.address,
    )

    return True
