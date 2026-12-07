
"""Bluetooth API for Ensto thermostats."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
import logging
from typing import Any, TypeVar

from bleak import BleakClient, BleakError
from bleak_retry_connector import establish_connection
from homeassistant.components import bluetooth
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from . import ensto_helper
from .const import (
    CONF_FLOOR_AREA,
    CONF_HEATING_POWER,
    CONF_RESET_CODE,
    CONF_SENSOR_TYPE,
    ENERGY_CURRENCY_CODES,
    FLOOR_SENSOR_TYPES,
)
from .models import (
    EnstoThermostatBoostData,
    EnstoThermostatCalendarData,
    EnstoThermostatData,
    EnstoThermostatVacationData,
)

_LOGGER = logging.getLogger(__name__)

T = TypeVar("T")

MAX_RETRIES = 3
RETRY_DELAY = 2
GATT_TIMEOUT = 10
CONNECTION_TIMEOUT = 30

# The device clock must be set on first connection (spec 2.2.2) and drifts
# over time. Sync when off by more than this, at most once per interval.
DATETIME_SYNC_THRESHOLD = timedelta(seconds=60)
DATETIME_SYNC_MIN_INTERVAL = timedelta(hours=1)


class EnstoError(Exception):
    """Base exception for Ensto errors."""


class EnstoConnectionError(EnstoError):
    """Bluetooth connection failed."""


class EnstoCommunicationError(EnstoError):
    """Communication with the thermostat failed."""


class EnstoApi:
    """Communicate with an Ensto thermostat over Bluetooth."""

    def __init__(
        self,
        hass: HomeAssistant,
        config: dict[str, Any],
    ) -> None:
        """Initialize the API."""
        self._hass = hass
        self._address = config[CONF_ADDRESS].upper()

        reset_code = config[CONF_RESET_CODE]
        try:
            self._reset_code = bytes(
                int(value.strip())
                for value in reset_code.split(",")
            )
        except (ValueError, AttributeError) as err:
            raise ValueError("Invalid Ensto reset code") from err

        if not self._reset_code:
            raise ValueError("Ensto reset code is empty")

        self._heating_power_override: int | None = config.get(
            CONF_HEATING_POWER
        )
        self._floor_area_override: int | None = config.get(CONF_FLOOR_AREA)
        self._sensor_type_override: str | None = config.get(CONF_SENSOR_TYPE)

        self._last_time_sync: datetime | None = None



    async def _with_connection(
        self,
        operation: Callable[[BleakClient], Awaitable[T]],
    ) -> T:
        """Connect, perform an operation and disconnect using BleakClient context manager."""
        ble_device = bluetooth.async_ble_device_from_address(
            self._hass,
            self._address,
            connectable=True,
        )

        if ble_device is None:
            raise EnstoConnectionError(
                f"No connectable Bluetooth device found: {self._address}"
            )

        last_error: Exception | None = None

        for attempt in range(1, MAX_RETRIES + 1):
            try:
                # Step 1: Await the connection (establish_connection returns a coroutine)
                client = await asyncio.wait_for(
                    establish_connection(
                        BleakClient,
                        ble_device,
                        ble_device.address,
                        use_services_cache=False,
                    ),
                    timeout=CONNECTION_TIMEOUT,
                )

                # Step 2: Use async with on the connected client
                async with client:
                    _LOGGER.debug(
                        "Connected to %s (attempt %d)",
                        self._address,
                        attempt,
                    )

                    # Write reset code first
                    await asyncio.wait_for(
                        ensto_helper.write_reset_char(
                            client,
                            self._reset_code,
                        ),
                        timeout=GATT_TIMEOUT,
                    )

                    # Perform the operation
                    return await asyncio.wait_for(
                        operation(client),
                        timeout=GATT_TIMEOUT,
                    )

            except asyncio.CancelledError:
                _LOGGER.debug(
                    "Connection attempt %d cancelled for %s",
                    attempt,
                    self._address,
                )
                raise

            except TimeoutError as err:
                last_error = err
                _LOGGER.warning(
                    "Connection timeout for %s (attempt %d/%d)",
                    self._address,
                    attempt,
                    MAX_RETRIES,
                )

            except (BleakError, OSError) as err:
                last_error = err
                _LOGGER.warning(
                    "Bluetooth operation failed for %s "
                    "(attempt %d/%d): %s",
                    self._address,
                    attempt,
                    MAX_RETRIES,
                    err,
                )

            except Exception as err:
                last_error = err
                _LOGGER.exception(
                    "Unexpected Ensto communication error on attempt %d/%d",
                    attempt,
                    MAX_RETRIES,
                )

            if attempt < MAX_RETRIES:
                await asyncio.sleep(RETRY_DELAY)

        raise EnstoCommunicationError(
            f"Communication failed after {MAX_RETRIES} attempts: "
            f"{last_error}"
        ) from last_error


    async def _get_rssi(self) -> int | None:
        """Get the current RSSI value from the latest advertisement."""
        service_info = bluetooth.async_last_service_info(
            self._hass,
            self._address,
        )

        if service_info is None:
            return None

        return service_info.rssi

    async def _optional_read(
        self,
        operation: Awaitable[T],
        description: str,
        default: T,
    ) -> T:
        """Read optional data without hiding cancellation."""
        try:
            return await asyncio.wait_for(
                operation,
                timeout=GATT_TIMEOUT,
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            _LOGGER.warning(
                "Optional Ensto read failed: %s",
                description,
                exc_info=True,
            )
            return default

    @staticmethod
    def _sum_consumption(
        records: list[dict[str, Any]],
    ) -> float | None:
        """Sum consumption values."""
        if not records:
            return None

        try:
            return round(
                sum(
                    float(record["consumption"])
                    for record in records
                    if record.get("consumption") is not None
                ),
                4,
            )
        except (TypeError, ValueError, KeyError):
            _LOGGER.warning("Invalid Ensto consumption data")
            return None


    async def _get_bluetooth_data(
        self,
        client: BleakClient,
        rssi: int | None,
    ) -> EnstoThermostatData:
        """Read ALL thermostat characteristics in a single connection with optimal batching.

        Strategy:
        1. Read critical real-time data first (must succeed)
        2. Read all independent characteristics in parallel (single asyncio.gather)
        3. Read calendar data separately (requires sequential writes)
        4. Read monitoring data separately (large payloads)

        This minimizes connection overhead and round-trip time while respecting
        BLE limitations and characteristic dependencies.
        """
        # =========================================================================
        # PHASE 1: Critical read - must succeed for basic operation
        # =========================================================================
        try:
            real_time = await asyncio.wait_for(
                ensto_helper.get_real_time_dict(client),
                timeout=GATT_TIMEOUT,
            )
        except asyncio.CancelledError:
            raise
        except Exception as err:
            raise EnstoCommunicationError(
                "Could not read essential real-time thermostat data"
            ) from err

        # =========================================================================
        # PHASE 2: Parallel reads for ALL independent characteristics
        # These can all be read simultaneously as they don't depend on each other
        # and don't require writes to control characteristics
        # =========================================================================
        async def _read_all_independent() -> dict[str, Any]:
            """Read all independent characteristics in a single parallel batch."""
            tasks = {
                # Device info
                "device_name": self._optional_read(
                    ensto_helper.get_device_name(client),
                    "device name",
                    "Unknown",
                ),
                # Boost info
                "boost": self._optional_read(
                    ensto_helper.get_boost_dict(client),
                    "boost",
                    {},
                ),
                # Vacation info
                "vacation": self._optional_read(
                    ensto_helper.get_vacation_dict(client),
                    "vacation",
                    {},
                ),
                # Calendar mode (simple read, no write required)
                "calendar_mode": self._optional_read(
                    ensto_helper.get_calendar_mode(client),
                    "calendar mode",
                    None,
                ),
                # Heating power (needed for energy calculations)
                "heating_power": self._optional_read(
                    client.read_gatt_char(ensto_helper.HEATING_POWER_UUID),
                    "heating power",
                    b"",
                ),
                # Target temperature limits (drive climate min/max)
                "temperature_limits": self._optional_read(
                    ensto_helper.get_temperature_limits(client),
                    "temperature limits",
                    {},
                ),
                # Active alarm codes
                "alarm_code": self._optional_read(
                    ensto_helper.get_alarm_code_dict(client),
                    "alarm code",
                    None,
                ),
                # Floor area to heat
                "floor_area": self._optional_read(
                    client.read_gatt_char(ensto_helper.FLOOR_AREA_UUID),
                    "floor area",
                    b"",
                ),
                # Floor sensor type and application-stored offset
                "sensor_info": self._optional_read(
                    ensto_helper.get_sensor_dict(client),
                    "sensor info",
                    None,
                ),
                # Power control cycle (config entity)
                "power_control_cycle": self._optional_read(
                    ensto_helper.get_power_control_cycle(client),
                    "power control cycle",
                    None,
                ),
                # Child lock register (config entity)
                "child_lock": self._optional_read(
                    ensto_helper.get_child_lock_dict(client),
                    "child lock",
                    None,
                ),
                # Room temperature calibration (config entity)
                "calibration": self._optional_read(
                    ensto_helper.get_calibration_dict(client),
                    "calibration",
                    None,
                ),
                # Adaptive temperature control (config entity)
                "adaptive": self._optional_read(
                    client.read_gatt_char(ensto_helper.ADAPTIVE_CONTROL_UUID),
                    "adaptive control",
                    b"",
                ),
                # Application-stored energy unit and price (config entity)
                "energy_unit": self._optional_read(
                    ensto_helper.get_energy_unit_dict(client),
                    "energy unit",
                    None,
                ),
                # LED brightness (config entity)
                "led_brightness": self._optional_read(
                    ensto_helper.get_led_brightness_dict(client),
                    "LED brightness",
                    None,
                ),
                # Day-light saving enable flag (config entity)
                "daylight_saving": self._optional_read(
                    client.read_gatt_char(ensto_helper.DAYLIGHT_SAVING_UUID),
                    "day-light saving",
                    b"",
                ),
            }

            results = await asyncio.gather(
                *tasks.values(),
                return_exceptions=True,
            )

            return dict(zip(tasks.keys(), results))

        # =========================================================================
        # PHASE 3: Calendar data (requires sequential writes to CALENDAR_CONTROL_UUID)
        # Must be done separately to avoid conflicts with other reads
        # =========================================================================
        async def _read_calendar_data() -> tuple[str, Any]:
            """Read calendar name and day data."""
            try:
                # Get current datetime for calendar header
                date_time = await ensto_helper.get_datetime(client)

                await self._maybe_sync_datetime(client, date_time)

                # Read calendar name (requires write to control char)
                calendar_name_task = self._optional_read(
                    ensto_helper.get_calendar_name(client),
                    "calendar name",
                    None,
                )

                # Read calendar day data (requires multiple writes)
                calendar_days_task = self._optional_read(
                    ensto_helper.get_calendar_day_dict(client, date_time),
                    "calendar days",
                    {"name": "", "days": []},
                )

                calendar_name, calendar_days = await asyncio.gather(
                    calendar_name_task,
                    calendar_days_task,
                    return_exceptions=True,
                )

                return calendar_name, calendar_days
            except Exception as err:
                _LOGGER.warning("Calendar read failed: %s", err, exc_info=True)
                return None, {"name": "", "days": []}

        # =========================================================================
        # PHASE 4: Energy/monitoring data (large payloads, split protocol)
        # These use the split protocol and might take longer
        # =========================================================================
        async def _read_energy_data() -> tuple[dict, list]:
            """Read monitoring and real-time power data."""
            monitoring_task = self._optional_read(
                ensto_helper.get_monitoring_dict(
                    client,
                    heating_power=self._heating_power_override,
                ),
                "energy monitoring",
                {},
            )
            realtime_power_task = self._optional_read(
                ensto_helper.get_realtime_power_dict(
                    client,
                    heating_power=self._heating_power_override,
                ),
                "real-time power",
                [],
            )

            return await asyncio.gather(
                monitoring_task,
                realtime_power_task,
                return_exceptions=True,
            )

        # =========================================================================
        # EXECUTE ALL PHASES
        # =========================================================================
        # Phase 2: Independent reads (parallel)
        independent_results = await _read_all_independent()

        # Phase 3: Calendar data (sequential writes)
        calendar_name, calendar_days = await _read_calendar_data()

        # Phase 4: Energy data (parallel)
        monitoring, realtime_power = await _read_energy_data()

        # =========================================================================
        # PROCESS RESULTS AND HANDLE ERRORS
        # =========================================================================
        def _safe_get(results: dict[str, Any], key: str, default: Any = None) -> Any:
            """Safely get a value from results, handling exceptions."""
            value = results.get(key)
            if isinstance(value, Exception):
                _LOGGER.warning("Error reading %s: %s", key, value, exc_info=True)
                return default
            return value if value is not None else default

        # Extract independent results
        device_name = _safe_get(independent_results, "device_name", "Unknown")
        boost = _safe_get(independent_results, "boost", {})
        vacation = _safe_get(independent_results, "vacation", {})
        calendar_mode = _safe_get(independent_results, "calendar_mode", None)
        temperature_limits = _safe_get(
            independent_results, "temperature_limits", {}
        )
        alarm_json = _safe_get(independent_results, "alarm_code", None)
        heating_power_raw = _safe_get(independent_results, "heating_power", b"")
        floor_area_raw = _safe_get(independent_results, "floor_area", b"")
        sensor_info = _safe_get(independent_results, "sensor_info", None)
        if not isinstance(sensor_info, dict):
            sensor_info = None
        power_control_cycle = _safe_get(
            independent_results, "power_control_cycle", None
        )
        child_lock = _safe_get(independent_results, "child_lock", None)
        calibration = _safe_get(independent_results, "calibration", None)
        adaptive_raw = _safe_get(independent_results, "adaptive", b"")
        energy_unit = _safe_get(independent_results, "energy_unit", None)
        led_brightness = _safe_get(
            independent_results, "led_brightness", None
        )
        daylight_raw = _safe_get(independent_results, "daylight_saving", b"")

        # Process boost data
        boost_data = EnstoThermostatBoostData(
            enabled=boost.get("boostEnabled"),
            remaining_minutes=boost.get("boostTimeMinutes"),
            setpoint_minutes=boost.get("boostSetpointMinutes"),
            offset_degrees=boost.get("boostOffsetDegrees"),
        )

        # Process vacation data
        vacation_data = EnstoThermostatVacationData(
            enabled=bool(vacation.get("enabled")) if "enabled" in vacation else None,
            start=vacation.get("dateFrom"),
            end=vacation.get("dateTo"),
            offset_degrees=vacation.get("offsetTemperature"),
        )

        # Process calendar data
        calendar_data = EnstoThermostatCalendarData(
            name=calendar_name,
            enabled=bool(calendar_mode) if calendar_mode is not None else None,
        )

        # Handle calendar days if available
        if isinstance(calendar_days, dict) and "days" in calendar_days:
            # Calendar days are already processed, we just need the name
            pass

        # =========================================================================
        # EXTRACT CURRENT HOUR ENERGY
        # =========================================================================
        current_hour = None
        if isinstance(realtime_power, list):
            current_hour = next(
                (item["consumption"] for item in realtime_power if item.get("delta_hour") == 0),
                None,
            )

        # =========================================================================
        # BUILD AND RETURN FINAL DATA
        # =========================================================================
        return EnstoThermostatData(
            updated=dt_util.utcnow(),
            name=device_name,
            room_temperature=real_time.get("roomTemperature"),
            floor_temperature=real_time.get("floorTemperature"),
            target_temperature=real_time.get("targetTemperature"),
            target_percentage=real_time.get("targetPercentage"),
            potentiometer_percentage=real_time.get("potentiometerPercentage"),
            heating_mode=real_time.get("heatingMode"),
            active_mode=real_time.get("activeMode"),
            heating_power=(
                self._heating_power_override
                if self._heating_power_override is not None
                else (
                    ensto_helper.parse_heating_power(heating_power_raw)
                    if heating_power_raw
                    else None
                )
            ),
            alarm=alarm_json if isinstance(alarm_json, dict) else None,
            floor_area=(
                self._floor_area_override
                if self._floor_area_override is not None
                else (
                    ensto_helper.parse_floor_area(floor_area_raw)
                    if floor_area_raw
                    else None
                )
            ),
            sensor_type_name=(
                self._sensor_type_override
                if self._sensor_type_override is not None
                else (sensor_info.get("sensorTypeName") if sensor_info else None)
            ),
            floor_sensor_offset=(
                sensor_info.get("floorSensorOffset") if sensor_info else None
            ),
            target_temperature_min=temperature_limits.get("low"),
            target_temperature_max=temperature_limits.get("high"),
            power_control_cycle=(
                int(power_control_cycle)
                if power_control_cycle is not None
                else None
            ),
            child_lock=(
                child_lock.get("enabled") if child_lock else None
            ),
            room_calibration=(
                calibration.get("roomCalibration") if calibration else None
            ),
            adaptive_control=(
                bool(adaptive_raw[0])
                if adaptive_raw
                else None
            ),
            energy_price=(
                energy_unit.get("price") if energy_unit else None
            ),
            energy_currency=(
                energy_unit.get("currency") if energy_unit else None
            ),
            dst_enabled=(
                bool(daylight_raw[0]) if daylight_raw else None
            ),
            led_red=(
                led_brightness.get("red") if led_brightness else None
            ),
            led_green=(
                led_brightness.get("green") if led_brightness else None
            ),
            led_blue=(
                led_brightness.get("blue") if led_brightness else None
            ),
            relay_state=real_time.get("heat"),
            signal_strength=rssi,
            boost=boost_data,
            calendar=calendar_data,
            vacation=vacation_data,
            kwh_current_hour=current_hour,
            kwh_last_25_hours=self._sum_consumption(realtime_power),
            kwh_last_7_days=self._sum_consumption(
                monitoring.get("onOffRatio7Days", []) if isinstance(monitoring, dict) else []
            ),
            kwh_last_12_months=self._sum_consumption(
                monitoring.get("onOffRatio12Months", []) if isinstance(monitoring, dict) else []
            ),
        )

    async def get_data(self) -> EnstoThermostatData:
        """Get thermostat data."""
        rssi = await self._get_rssi()

        return await self._with_connection(
            lambda client: self._get_bluetooth_data(client, rssi)
        )

    @property
    def heating_power(self) -> int | None:
        """Return the configured heating power override."""
        return self._heating_power_override

    @heating_power.setter
    def heating_power(self, value: int | None) -> None:
        """Set the heating power override used in energy calculations."""
        self._heating_power_override = value

    @property
    def floor_area(self) -> int | None:
        """Return the configured floor area override."""
        return self._floor_area_override

    @floor_area.setter
    def floor_area(self, value: int | None) -> None:
        """Set the floor area override."""
        self._floor_area_override = value

    @property
    def sensor_type_name(self) -> str | None:
        """Return the configured floor sensor type override."""
        return self._sensor_type_override

    @sensor_type_name.setter
    def sensor_type_name(self, value: str | None) -> None:
        """Set the floor sensor type override."""
        self._sensor_type_override = value

    async def _maybe_sync_datetime(
        self,
        client: BleakClient,
        device_time: datetime,
    ) -> None:
        """Synchronize the thermostat wall clock with Home Assistant time.

        Best-effort: failures are logged and retried no more than once per
        DATETIME_SYNC_MIN_INTERVAL.
        """
        now = dt_util.now()

        try:
            drift = abs((device_time - now).total_seconds())
        except TypeError:
            _LOGGER.warning(
                "Thermostat returned a naive datetime, skipping clock sync"
            )
            return

        if drift <= DATETIME_SYNC_THRESHOLD.total_seconds():
            return

        if (
            self._last_time_sync is not None
            and now - self._last_time_sync < DATETIME_SYNC_MIN_INTERVAL
        ):
            return

        self._last_time_sync = now

        try:
            await ensto_helper.set_datetime(client, now.replace(microsecond=0))
        except Exception as err:
            _LOGGER.warning(
                "Failed to sync thermostat clock (off by %.0f seconds): %s",
                drift,
                err,
            )
            return

        _LOGGER.info(
            "Synchronized thermostat clock (device was off by %.0f seconds)",
            drift,
        )

    async def get_all_information(self) -> dict[str, Any]:
        """Return full diagnostic data from the thermostat."""
        return await self._with_connection(
            ensto_helper.get_json_dict
        )

    async def set_boost(
        self,
        boost_offset_degrees: float,
        setpoint_minutes: int,
    ) -> None:
        """Enable boost mode."""
        await self._with_connection(
            lambda client: ensto_helper.set_boost(
                client,
                self._reset_code,
                True,
                boost_offset_degrees,
                setpoint_minutes,
            )
        )

    async def set_boost_off(self) -> None:
        """Disable boost mode."""
        await self._with_connection(
            lambda client: ensto_helper.set_boost(
                client,
                self._reset_code,
                False,
                0,
                0,
            )
        )
    async def set_heating_mode(self, heating_mode: int) -> None:
        """Set the heating mode (1=Floor, 2=Room, 3=Combination, 4=Power, 5=Force)."""
        await self._with_connection(
            lambda client: ensto_helper.set_heating_mode(
                client,
                self._reset_code,
                heating_mode,
            )
        )

    async def set_vacation(
        self,
        date_from:datetime,
        date_to:datetime,
        offset_degrees:float,
        enabled:bool) -> None:
        """Set vacation."""
        await self._with_connection(
            lambda client: ensto_helper.set_vacation(
                client,
                self._reset_code,
                date_from,
                date_to,
                offset_degrees,
                enabled,
            )
        )

    async def set_floor_limits(self, low: float, high: float) -> None:
        """Write the floor temperature limits (combination mode)."""
        await self._with_connection(
            lambda client: ensto_helper.set_floor_limits(
                client,
                self._reset_code,
                low,
                high,
            )
        )

    async def set_calibration_offset(self, offset: float) -> None:
        """Write the room temperature calibration offset."""
        await self._with_connection(
            lambda client: ensto_helper.set_calibration_offset(
                client,
                self._reset_code,
                offset,
            )
        )

    async def set_power_control_cycle(self, minutes: int) -> None:
        """Write the power control cycle."""
        await self._with_connection(
            lambda client: ensto_helper.set_power_control_cycle(
                client,
                self._reset_code,
                minutes,
            )
        )

    async def set_child_lock(self, enabled: bool) -> None:
        """Write the child lock register."""
        await self._with_connection(
            lambda client: ensto_helper.set_child_lock(
                client,
                self._reset_code,
                enabled,
            )
        )

    async def set_adaptive_control(self, enabled: bool) -> None:
        """Enable or disable adaptive temperature control."""
        await self._with_connection(
            lambda client: ensto_helper.set_adaptive_control(
                client,
                self._reset_code,
                enabled,
            )
        )

    async def set_force_percentage(self, percentage: int) -> None:
        """Write the force control potentiometer setpoint."""
        await self._with_connection(
            lambda client: ensto_helper.set_force_percentage(
                client,
                self._reset_code,
                percentage,
            )
        )

    async def set_energy_price(self, price: float) -> None:
        """Write the energy price, preserving the stored currency."""

        async def _operation(client: BleakClient) -> bool:
            unit = await ensto_helper.get_energy_unit_dict(client)
            currency = int(unit.get("currency", 0)) if unit else 0
            return await ensto_helper.set_energy_unit(
                client,
                self._reset_code,
                currency,
                price,
            )

        await self._with_connection(_operation)

    async def set_heating_power(self, watts: int) -> None:
        """Write the heating power stored on the device."""
        await self._with_connection(
            lambda client: ensto_helper.set_heating_power(
                client,
                self._reset_code,
                watts,
            )
        )

    async def set_floor_area(self, area: int) -> None:
        """Write the floor area stored on the device."""
        await self._with_connection(
            lambda client: ensto_helper.set_floor_area_value(
                client,
                self._reset_code,
                area,
            )
        )

    async def set_floor_sensor_type(self, type_name: str) -> None:
        """Write the floor sensor type, keeping the sensor parameters."""
        type_by_name = {
            name: value for value, name in FLOOR_SENSOR_TYPES.items()
        }
        if type_name not in type_by_name:
            raise ValueError(f"Unknown floor sensor type: {type_name}")

        await self._with_connection(
            lambda client: ensto_helper.set_floor_sensor_type(
                client,
                self._reset_code,
                type_by_name[type_name],
            )
        )

    async def set_led_brightness(self, channel: str, value: int) -> None:
        """Write one LED brightness channel, preserving the others."""
        await self._with_connection(
            lambda client: ensto_helper.set_led_channel(
                client,
                self._reset_code,
                channel,
                value,
            )
        )

    async def set_energy_currency(self, currency_name: str) -> None:
        """Write the energy currency code, preserving the stored price."""
        currency = ENERGY_CURRENCY_CODES.get(currency_name)
        if currency is None:
            raise ValueError(f"Unknown energy currency: {currency_name}")

        await self._with_connection(
            lambda client: ensto_helper.set_energy_currency(
                client,
                self._reset_code,
                currency,
            )
        )

    async def set_daylight_saving(self, enabled: bool) -> None:
        """Enable or disable the day-light saving logic."""
        await self._with_connection(
            lambda client: ensto_helper.set_daylight_saving_enabled(
                client,
                self._reset_code,
                enabled,
            )
        )
