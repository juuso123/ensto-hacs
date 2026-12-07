
"""Models for the Ensto integration."""

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class EnstoThermostatCalendarData:
    """Calendar information from the thermostat."""

    name: str | None = None
    enabled: bool | None = None


@dataclass
class EnstoThermostatBoostData:
    """Boost information from the thermostat."""

    enabled: bool | None = None
    remaining_minutes: int | None = None
    setpoint_minutes: int | None = None
    offset_degrees: float | None = None


@dataclass
class EnstoThermostatVacationData:
    """Vacation information from the thermostat."""

    enabled: bool | None = None
    start: str | None = None
    end: str | None = None
    offset_degrees: float | None = None


@dataclass
class EnstoThermostatData:
    """Thermostat data."""

    updated: datetime | None = None
    name: str | None = None
    room_temperature: float | None = None
    floor_temperature: float | None = None
    target_temperature: float | None = None
    target_percentage: int | None = None
    potentiometer_percentage: int | None = None
    heating_mode: int | None = None
    active_mode: int | None = None
    heating_power: float | None = None
    alarm: dict[str, Any] | None = None
    floor_area: int | None = None
    sensor_type_name: str | None = None
    floor_sensor_offset: float | None = None
    target_temperature_min: float | None = None
    target_temperature_max: float | None = None
    power_control_cycle: int | None = None
    child_lock: bool | None = None
    room_calibration: float | None = None
    adaptive_control: bool | None = None
    energy_price: float | None = None
    energy_currency: int | None = None
    dst_enabled: bool | None = None
    led_red: int | None = None
    led_green: int | None = None
    led_blue: int | None = None

    # Energy period start times (from Ensto device timestamps)
    energy_current_hour_start: datetime | None = None
    energy_25h_start: datetime | None = None
    energy_7d_start: datetime | None = None
    energy_12m_start: datetime | None = None

    boost: EnstoThermostatBoostData = field(
        default_factory=EnstoThermostatBoostData
    )
    relay_state: bool | None = None
    signal_strength: int | None = None

    kwh_last_25_hours: float | None = None
    kwh_last_7_days: float | None = None
    kwh_last_12_months: float | None = None
    kwh_current_hour: float | None = None

    calendar: EnstoThermostatCalendarData = field(
        default_factory=EnstoThermostatCalendarData
    )
    vacation: EnstoThermostatVacationData = field(
        default_factory=EnstoThermostatVacationData
    )

    def to_dict(self) -> dict[str, Any]:
        """Convert the model and nested dataclasses to a dictionary."""
        return {
            "name": self.name,
            "room_temperature": self.room_temperature,
            "floor_temperature": self.floor_temperature,
            "target_temperature": self.target_temperature,
            "target_percentage": self.target_percentage,
            "potentiometer_percentage": self.potentiometer_percentage,
            "heating_mode": self.heating_mode,
            "active_mode": self.active_mode,
            "heating_power": self.heating_power,
            "alarm": self.alarm,
            "floor_area": self.floor_area,
            "sensor_type_name": self.sensor_type_name,
            "floor_sensor_offset": self.floor_sensor_offset,
            "target_temperature_min": self.target_temperature_min,
            "target_temperature_max": self.target_temperature_max,
            "power_control_cycle": self.power_control_cycle,
            "child_lock": self.child_lock,
            "room_calibration": self.room_calibration,
            "adaptive_control": self.adaptive_control,
            "energy_price": self.energy_price,
            "energy_currency": self.energy_currency,
            "dst_enabled": self.dst_enabled,
            "led_red": self.led_red,
            "led_green": self.led_green,
            "led_blue": self.led_blue,
            "relay_state": self.relay_state,
            "signal_strength": self.signal_strength,
            "boost": asdict(self.boost),
            "vacation": asdict(self.vacation),
            "calendar": asdict(self.calendar),
            "energy_usage": {
                "kwh_current_hour": self.kwh_current_hour,
                "kwh_last_25_hours": self.kwh_last_25_hours,
                "kwh_last_7_days": self.kwh_last_7_days,
                "kwh_last_12_months": self.kwh_last_12_months,
            },
        }


@dataclass
class DiscoveryInfo:
    """Bluetooth discovery information."""

    rssi: int
    name: str | None = None
    address: str | None = None
    service_uuids: list[str] = field(default_factory=list)
    manufacturer_data: dict[int, bytes] = field(default_factory=dict)
