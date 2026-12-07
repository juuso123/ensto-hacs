"""Constants for the Ensto BT integration."""

from typing import Final

DOMAIN = "ensto"
ENSTO_MANUFACTURER_ID = 10246  # 0x2806 little-endian (spec: 0x0628)

# Configuration
CONF_RESET_CODE: Final = "reset_code"
CONF_TEMPERATURE_OFFSET: Final = "temperature_offset"

# Options
CONF_EXTERNAL_TEMP_ENTITY: Final = "external_temperature_entity"
CONF_EXTERNAL_HUMIDITY_ENTITY: Final = "external_humidity_entity"
CONF_HEATING_POWER: Final = "heating_power"
CONF_FLOOR_AREA: Final = "floor_area"
CONF_SENSOR_TYPE: Final = "sensor_type"

# Heating modes (thermostat heating mode setting)
HEATING_MODES: Final = {
    "floor": 1,
    "room": 2,
    "combination": 3,
    "power": 4,
    "force": 5,
}
MODE_BY_VALUE: Final = {value: key for key, value in HEATING_MODES.items()}

# Heating modes that regulate by output percentage; the output percentage
# sensors only carry values in these modes (spec 2.2.23 BYTE[2]/BYTE[19]).
OUTPUT_REGULATION_MODES: Final = frozenset(
    {
        HEATING_MODES["power"],
        HEATING_MODES["force"],
    }
)

ACTIVE_MODES: Final = {
    "manual": 1,
    "calendar": 2,
    "vacation": 3,
}
ACTIVE_MODE_BY_VALUE: Final = {
    value: key for key, value in ACTIVE_MODES.items()
}

# State persistence keys (stored in config_entry.data)
CONF_CONNECTED: Final = "connected"
CONF_LAST_SUCCESS: Final = "last_success"
CONF_CONNECTION_FAIL_COUNT: Final = "connection_fail_count"

# Discovery
CONF_DISCOVERED_EVENT_CLASSES: Final = "known_events"

# Services
SERVICE_BOOST: Final = "set_boost"
SERVICE_INFORMATION: Final = "get_information"
SERVICE_SET_VACATION: Final = "set_vacation"

# Service attributes
ATTR_ENTITY_ID: Final = "entity_id"
ATTR_DATE_FROM: Final = "date_from"
ATTR_DATE_TO: Final = "date_to"
ATTR_OFFSET_TEMPERATURE: Final = "offset_temperature"
ATTR_ENABLED: Final = "enabled"

# Defaults
DEFAULT_TEMPERATURE_OFFSET: Final = 2

# Floor sensor types (spec 2.2.10, stored per type number)
FLOOR_SENSOR_TYPES: Final = {
    1: "6,8kOhm",
    2: "10kOhm",
    3: "12kOhm",
    4: "15kOhm",
    5: "20kOhm",
    6: "33kOhm",
    7: "47kOhm",
}
FLOOR_SENSOR_TYPE_NAMES: Final = list(FLOOR_SENSOR_TYPES.values())

# Spec 2.2.15: example currency codes used by the mobile application.
ENERGY_CURRENCY_CODES: Final = {
    "EUR": 1,
    "SEK": 2,
    "NOK": 3,
    "RUB": 4,
    "USD": 5,
}
ENERGY_CURRENCY_NAMES: Final = list(ENERGY_CURRENCY_CODES)