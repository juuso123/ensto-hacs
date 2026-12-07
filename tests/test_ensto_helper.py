"""Tests for the Ensto BLE protocol helper."""

from __future__ import annotations

from datetime import datetime
import struct
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.ensto import ensto_helper
from custom_components.ensto.const import ENSTO_MANUFACTURER_ID

assert ENSTO_MANUFACTURER_ID is not None


def _client_with_reads(reads: dict[str, bytes | bytearray]) -> MagicMock:
    """Create a fake BleakClient returning canned characteristic reads."""
    client = MagicMock()
    client.address = "AA:BB:CC:DD:EE:FF"
    client.read_gatt_char = AsyncMock(side_effect=lambda uuid: bytearray(reads[uuid]))
    client.write_gatt_char = AsyncMock()
    return client


class TestDecodeResetKey:
    """Test decode_reset_key."""

    def test_decodes_first_four_bytes(self) -> None:
        assert ensto_helper.decode_reset_key(b"\x01\x02\x03\x04\x05") == [1, 2, 3, 4]

    def test_too_short_raises(self) -> None:
        with pytest.raises(ValueError, match="too short"):
            ensto_helper.decode_reset_key(b"\x01\x02")


class TestCalculateCrc:
    """Test calculate_crc."""

    def test_known_value(self) -> None:
        assert ensto_helper.calculate_crc(b"ENSTO") == 4923

    def test_result_is_14_bit(self) -> None:
        assert ensto_helper.calculate_crc(b"\x01\x02\x03") == 11693
        assert 0 <= ensto_helper.calculate_crc(bytes(range(256))) <= 0x3FFF


class TestValidateGattLength:
    """Test validate_gatt_length."""

    def test_valid_length(self) -> None:
        ensto_helper.validate_gatt_length(b"\x00" * 10, 10, "uuid")

    def test_too_short_raises(self) -> None:
        with pytest.raises(ValueError, match="expected at least 10"):
            ensto_helper.validate_gatt_length(b"\x00" * 9, 10, "uuid")


class TestGetNormalized:
    """Test get_normalized."""

    def test_strips_null_terminated_bytes(self) -> None:
        assert ensto_helper.get_normalized(b"Kitchen\x00garbage") == "Kitchen"

    def test_accepts_str_and_strips(self) -> None:
        assert ensto_helper.get_normalized("  Kitchen  ") == "Kitchen"

    def test_strips_trailing_null_characters(self) -> None:
        assert (
            ensto_helper.get_normalized("Keitti\u00f6\u0000\u0000")
            == "Keittio"
        )

    def test_transliterates_scandinavian_characters(self) -> None:
        assert ensto_helper.get_normalized("Keitti\u00f6") == "Keittio"
        assert ensto_helper.get_normalized("S\u00e4v\u00e5") == "Sava"

    def test_decodes_utf8_scandinavian_characters(self) -> None:
        assert (
            ensto_helper.get_normalized("Keitti\u00f6".encode("utf-8"))
            == "Keittio"
        )

    def test_falls_back_to_latin1(self) -> None:
        assert (
            ensto_helper.get_normalized("Keitti\u00f6".encode("latin-1"))
            == "Keittio"
        )

    def test_rejects_other_types(self) -> None:
        with pytest.raises(TypeError):
            ensto_helper.get_normalized(123)


class TestCreateBoostByteArray:
    """Test create_boost_byte_array."""

    def test_payload_layout(self) -> None:
        payload = ensto_helper.create_boost_byte_array(
            boost_enabled=True,
            boost_offset_degrees=1.5,
            boost_offset_percentage=0,
            boost_time_set_point=30,
            boost_time_minutes=0,
        )
        assert bytes(payload) == b"\x01\x96\x00\x00\x1e\x00\x00\x00"

    def test_offset_out_of_range_raises(self) -> None:
        with pytest.raises(ValueError, match="outside the supported range"):
            ensto_helper.create_boost_byte_array(
                True, 400.0, 0, 30, 0
            )

    def test_percentage_out_of_range_raises(self) -> None:
        with pytest.raises(ValueError, match="percentage"):
            ensto_helper.create_boost_byte_array(
                True, 1.5, 256, 30, 0
            )

    def test_setpoint_out_of_range_raises(self) -> None:
        with pytest.raises(ValueError, match="setpoint"):
            ensto_helper.create_boost_byte_array(
                True, 1.5, 0, 65536, 0
            )

    def test_duration_out_of_range_raises(self) -> None:
        with pytest.raises(ValueError, match="duration"):
            ensto_helper.create_boost_byte_array(
                True, 1.5, 0, 30, -1
            )


class TestSetHeatingMode:
    """Test set_heating_mode."""

    async def test_writes_pairing_and_mode_byte(self) -> None:
        client = _client_with_reads({})

        result = await ensto_helper.set_heating_mode(
            client,
            reset_code=bytes([1, 2, 3, 4]),
            heating_mode=3,
        )

        assert result is True
        calls = client.write_gatt_char.call_args_list
        assert len(calls) == 2
        written_uuid, written_payload = calls[1].args
        assert written_uuid == ensto_helper.HEATING_MODE_UUID
        assert bytes(written_payload) == b"\x03"

    async def test_invalid_mode_raises(self) -> None:
        client = _client_with_reads({})

        with pytest.raises(ValueError, match="Invalid heating mode"):
            await ensto_helper.set_heating_mode(
                client,
                bytes([1, 2, 3, 4]),
                6,
            )


class TestConfigWrites:
    """Test the device-stored setting writes."""

    RESET_CODE = bytes([1, 2, 3, 4])

    @staticmethod
    def _written_payload(client: MagicMock) -> tuple[str, bytes]:
        calls = client.write_gatt_char.call_args_list
        assert len(calls) == 2
        uuid, payload = calls[1].args
        return uuid, bytes(payload)

    async def test_set_floor_limits_payload(self) -> None:
        client = _client_with_reads({})

        result = await ensto_helper.set_floor_limits(
            client, self.RESET_CODE, 10, 45
        )

        assert result is True
        uuid, payload = self._written_payload(client)
        assert uuid == ensto_helper.TEMPERATURE_LIMITS_UUID
        assert payload == struct.pack("<HH", 1000, 4500)

    async def test_set_floor_limits_gap_too_small(self) -> None:
        client = _client_with_reads({})

        with pytest.raises(ValueError, match="at least 8"):
            await ensto_helper.set_floor_limits(
                client, self.RESET_CODE, 20, 25
            )

    async def test_set_floor_limits_out_of_range(self) -> None:
        client = _client_with_reads({})

        with pytest.raises(ValueError, match="out of range"):
            await ensto_helper.set_floor_limits(
                client, self.RESET_CODE, 4, 45
            )

    async def test_set_calibration_offset_payload(self) -> None:
        client = _client_with_reads({})

        result = await ensto_helper.set_calibration_offset(
            client, self.RESET_CODE, -1.5
        )

        assert result is True
        uuid, payload = self._written_payload(client)
        assert uuid == ensto_helper.CALIBRATION_UUID
        assert payload == struct.pack("<h", -15)

    async def test_set_calibration_offset_out_of_range(self) -> None:
        client = _client_with_reads({})

        with pytest.raises(ValueError, match="out of range"):
            await ensto_helper.set_calibration_offset(
                client, self.RESET_CODE, 6
            )

    async def test_set_power_control_cycle_payload(self) -> None:
        client = _client_with_reads({})

        result = await ensto_helper.set_power_control_cycle(
            client, self.RESET_CODE, 120
        )

        assert result is True
        uuid, payload = self._written_payload(client)
        assert uuid == ensto_helper.POWER_CONTROL_CYCLE_UUID
        assert payload == b"\x78"

    async def test_set_power_control_cycle_out_of_range(self) -> None:
        client = _client_with_reads({})

        with pytest.raises(ValueError, match="out of range"):
            await ensto_helper.set_power_control_cycle(
                client, self.RESET_CODE, 20
            )

    async def test_set_child_lock_payload(self) -> None:
        client = _client_with_reads({})

        result = await ensto_helper.set_child_lock(
            client, self.RESET_CODE, True
        )

        assert result is True
        uuid, payload = self._written_payload(client)
        assert uuid == ensto_helper.CHILD_LOCK_UUID
        assert payload == b"\x01\x00\x00"

    async def test_set_adaptive_control_payload(self) -> None:
        client = _client_with_reads({})

        result = await ensto_helper.set_adaptive_control(
            client, self.RESET_CODE, False
        )

        assert result is True
        uuid, payload = self._written_payload(client)
        assert uuid == ensto_helper.ADAPTIVE_CONTROL_UUID
        assert payload == b"\x00"

    async def test_set_force_percentage_payload(self) -> None:
        client = _client_with_reads({})

        result = await ensto_helper.set_force_percentage(
            client, self.RESET_CODE, 65
        )

        assert result is True
        uuid, payload = self._written_payload(client)
        assert uuid == ensto_helper.FORCE_CONTROL_UUID
        assert payload == b"\x41"

    async def test_set_force_percentage_out_of_range(self) -> None:
        client = _client_with_reads({})

        with pytest.raises(ValueError, match="out of range"):
            await ensto_helper.set_force_percentage(
                client, self.RESET_CODE, 101
            )

    async def test_set_energy_unit_payload(self) -> None:
        client = _client_with_reads({})

        result = await ensto_helper.set_energy_unit(
            client, self.RESET_CODE, 1, 1.2
        )

        assert result is True
        uuid, payload = self._written_payload(client)
        assert uuid == ensto_helper.ENERGY_UNIT_UUID
        assert payload == struct.pack("<BBH", 1, 0, 120)

    async def test_set_heating_power_payload(self) -> None:
        client = _client_with_reads({})

        result = await ensto_helper.set_heating_power(
            client, self.RESET_CODE, 270
        )

        assert result is True
        uuid, payload = self._written_payload(client)
        assert uuid == ensto_helper.HEATING_POWER_UUID
        assert payload == struct.pack("<H", 270)

    async def test_set_heating_power_out_of_range(self) -> None:
        client = _client_with_reads({})

        with pytest.raises(ValueError, match="out of range"):
            await ensto_helper.set_heating_power(
                client, self.RESET_CODE, 10000
            )

    async def test_set_floor_area_value_payload(self) -> None:
        client = _client_with_reads({})

        result = await ensto_helper.set_floor_area_value(
            client, self.RESET_CODE, 40
        )

        assert result is True
        uuid, payload = self._written_payload(client)
        assert uuid == ensto_helper.FLOOR_AREA_UUID
        assert payload == struct.pack("<H", 40)

    async def test_set_floor_sensor_type_keeps_parameters(self) -> None:
        sensor_config = bytes([2]) + bytes(range(1, 13))
        client = _client_with_reads(
            {ensto_helper.SENSOR_TYPE_UUID: sensor_config}
        )

        result = await ensto_helper.set_floor_sensor_type(
            client, self.RESET_CODE, 7
        )

        assert result is True
        uuid, payload = self._written_payload(client)
        assert uuid == ensto_helper.SENSOR_TYPE_UUID
        assert payload == bytes([7]) + bytes(range(1, 13))

    async def test_set_floor_sensor_type_invalid(self) -> None:
        client = _client_with_reads({})

        with pytest.raises(ValueError, match="Invalid floor sensor type"):
            await ensto_helper.set_floor_sensor_type(
                client, self.RESET_CODE, 9
            )

    async def test_set_led_channel_preserves_others(self) -> None:
        client = _client_with_reads(
            {ensto_helper.LED_BRIGHTNESS_UUID: bytes([10, 20, 30])}
        )

        result = await ensto_helper.set_led_channel(
            client, self.RESET_CODE, "green", 80
        )

        assert result is True
        uuid, payload = self._written_payload(client)
        assert uuid == ensto_helper.LED_BRIGHTNESS_UUID
        assert payload == bytes([10, 80, 30])

    async def test_set_led_channel_invalid(self) -> None:
        client = _client_with_reads({})

        with pytest.raises(ValueError, match="Invalid LED channel"):
            await ensto_helper.set_led_channel(
                client, self.RESET_CODE, "yellow", 50
            )

    async def test_set_energy_currency_preserves_price(self) -> None:
        client = _client_with_reads(
            {ensto_helper.ENERGY_UNIT_UUID: struct.pack("<BBH", 1, 0, 120)}
        )

        result = await ensto_helper.set_energy_currency(
            client, self.RESET_CODE, 5
        )

        assert result is True
        uuid, payload = self._written_payload(client)
        assert uuid == ensto_helper.ENERGY_UNIT_UUID
        assert payload == struct.pack("<BBH", 5, 0, 120)

    async def test_set_daylight_saving_preserves_offsets(self) -> None:
        dst_config = bytes([1, 0]) + struct.pack("<hhh", 1, 2, 120)
        client = _client_with_reads(
            {ensto_helper.DAYLIGHT_SAVING_UUID: dst_config}
        )

        result = await ensto_helper.set_daylight_saving_enabled(
            client, self.RESET_CODE, False
        )

        assert result is True
        uuid, payload = self._written_payload(client)
        assert uuid == ensto_helper.DAYLIGHT_SAVING_UUID
        assert payload == bytes([0, 0]) + struct.pack("<hhh", 1, 2, 120)


class TestGetRealTimeDict:
    """Test get_real_time_dict."""

    async def test_parses_real_time_data(self) -> None:
        payload = bytearray(20)
        payload[1:3] = struct.pack("<H", 250)
        payload[4:6] = struct.pack("<h", 200)
        payload[6:8] = struct.pack("<h", 400)
        payload[8] = 1
        payload[13] = 2
        payload[14] = 2
        payload[15] = 1
        payload[16:18] = struct.pack("<H", 60)
        payload[18:20] = struct.pack("<H", 30)
        client = _client_with_reads({ensto_helper.DATA_UUID: bytes(payload)})

        result = await ensto_helper.get_real_time_dict(client)

        assert result["targetTemperature"] == 25.0
        assert result["roomTemperature"] == 20.0
        assert result["floorTemperature"] == 40.0
        assert result["heat"] is True
        assert result["activeMode"] == 2
        assert result["heatingMode"] == 2
        assert result["boostEnabled"] is True
        assert result["boostSetpointMinutes"] == 60
        assert result["boostRemainingMinutes"] == 30

    async def test_applies_floor_sensor_offset(self) -> None:
        payload = bytearray(20)
        payload[1:3] = struct.pack("<H", 250)
        payload[4:6] = struct.pack("<h", 200)
        payload[6:8] = struct.pack("<h", 400)
        payload[8] = 1
        sensor_payload = struct.pack(
            "<BHHHHHh", 7, 1000, 4300, 180, 4000, 47000, -20
        )
        client = _client_with_reads(
            {
                ensto_helper.DATA_UUID: bytes(payload),
                ensto_helper.SENSOR_TYPE_UUID: sensor_payload,
            }
        )

        result = await ensto_helper.get_real_time_dict(client)

        assert result["floorTemperature"] == 38.0

    async def test_keeps_raw_floor_without_sensor_read(self) -> None:
        payload = bytearray(20)
        payload[6:8] = struct.pack("<h", 400)
        payload[8] = 1
        client = _client_with_reads({ensto_helper.DATA_UUID: bytes(payload)})

        result = await ensto_helper.get_real_time_dict(client)

        assert result["floorTemperature"] == 40.0

    async def test_short_payload_raises(self) -> None:
        client = _client_with_reads({ensto_helper.DATA_UUID: b"\x00" * 10})

        with pytest.raises(ValueError, match="expected at least 20"):
            await ensto_helper.get_real_time_dict(client)

    async def test_invalid_relay_state_raises(self) -> None:
        payload = bytearray(20)
        payload[8] = 2
        client = _client_with_reads({ensto_helper.DATA_UUID: bytes(payload)})

        with pytest.raises(ValueError, match="Invalid relay state"):
            await ensto_helper.get_real_time_dict(client)

    async def test_parses_output_percentages(self) -> None:
        payload = bytearray(21)
        payload[3] = 75
        payload[20] = 42
        client = _client_with_reads({ensto_helper.DATA_UUID: bytes(payload)})

        result = await ensto_helper.get_real_time_dict(client)

        assert result["targetPercentage"] == 75
        assert result["potentiometerPercentage"] == 42

    async def test_potentiometer_missing_in_short_payload(self) -> None:
        payload = bytearray(20)
        payload[3] = 30
        client = _client_with_reads({ensto_helper.DATA_UUID: bytes(payload)})

        result = await ensto_helper.get_real_time_dict(client)

        assert result["targetPercentage"] == 30
        assert result["potentiometerPercentage"] is None

    async def test_unset_percentages_reported_as_none(self) -> None:
        payload = bytearray(21)
        payload[3] = 0xFF
        payload[20] = 0xFF
        client = _client_with_reads({ensto_helper.DATA_UUID: bytes(payload)})

        result = await ensto_helper.get_real_time_dict(client)

        assert result["targetPercentage"] is None
        assert result["potentiometerPercentage"] is None


class TestGetBoostDict:
    """Test get_boost_dict."""

    async def test_parses_boost_data(self) -> None:
        payload = bytearray(8)
        payload[0] = 1
        payload[1:3] = struct.pack("<h", 150)
        payload[3] = 200
        payload[4:6] = struct.pack("<H", 30)
        payload[6:8] = struct.pack("<H", 15)
        client = _client_with_reads({ensto_helper.BOOST_UUID: bytes(payload)})

        result = await ensto_helper.get_boost_dict(client)

        assert result == {
            "boostEnabled": True,
            "boostOffsetDegrees": 1.5,
            "boostSetpointMinutes": 30,
            "boostPercentage": 200,
            "boostTimeMinutes": 15,
        }

    async def test_invalid_enabled_raises(self) -> None:
        payload = bytearray(8)
        payload[0] = 5
        client = _client_with_reads({ensto_helper.BOOST_UUID: bytes(payload)})

        with pytest.raises(ValueError, match="Invalid boost enabled"):
            await ensto_helper.get_boost_dict(client)


class TestGetSensorDict:
    """Test get_sensor_dict."""

    async def test_parses_full_sensor_payload(self) -> None:
        payload = struct.pack("<BHHHHHh", 7, 1000, 4300, 180, 4000, 47000, -20)
        client = _client_with_reads({ensto_helper.SENSOR_TYPE_UUID: payload})

        result = await ensto_helper.get_sensor_dict(client)

        assert result["sensorType"] == 7
        assert result["sensorTypeName"] == "47kOhm"
        assert result["sensorBValue"] == 4300
        assert result["sensorResistanceAt25C"] == 47000
        assert result["floorSensorOffset"] == -2.0

    async def test_short_payload_returns_type_only(self) -> None:
        client = _client_with_reads({ensto_helper.SENSOR_TYPE_UUID: b"\x02"})

        result = await ensto_helper.get_sensor_dict(client)

        assert result["sensorType"] == 2
        assert result["sensorTypeName"] == "10kOhm"
        assert "floorSensorOffset" not in result

    async def test_unknown_type_reports_raw_value(self) -> None:
        client = _client_with_reads({ensto_helper.SENSOR_TYPE_UUID: b"\x63"})

        result = await ensto_helper.get_sensor_dict(client)

        assert result["sensorTypeName"] == "Unknown (99)"


class TestGetTemperatureLimits:
    """Test get_temperature_limits."""

    async def test_parses_limits(self) -> None:
        payload = struct.pack("<hh", 500, 5000)
        client = _client_with_reads(
            {ensto_helper.TEMPERATURE_LIMITS_UUID: payload}
        )

        result = await ensto_helper.get_temperature_limits(client)

        assert result == {"low": 5.0, "high": 50.0}

    async def test_short_payload_raises(self) -> None:
        client = _client_with_reads(
            {ensto_helper.TEMPERATURE_LIMITS_UUID: b"\x01\x02"}
        )

        with pytest.raises(ValueError, match="expected at least 4"):
            await ensto_helper.get_temperature_limits(client)


class TestGetCalibrationDict:
    """Test get_calibration_dict."""

    async def test_parses_positive_calibration(self) -> None:
        client = _client_with_reads(
            {ensto_helper.CALIBRATION_UUID: struct.pack("<h", 20)}
        )

        result = await ensto_helper.get_calibration_dict(client)

        assert result == {"roomCalibration": 2.0}

    async def test_parses_negative_calibration(self) -> None:
        client = _client_with_reads(
            {ensto_helper.CALIBRATION_UUID: struct.pack("<h", -20)}
        )

        result = await ensto_helper.get_calibration_dict(client)

        assert result == {"roomCalibration": -2.0}

    async def test_out_of_range_raises(self) -> None:
        client = _client_with_reads(
            {ensto_helper.CALIBRATION_UUID: struct.pack("<h", 51)}
        )

        with pytest.raises(ValueError, match="Invalid calibration"):
            await ensto_helper.get_calibration_dict(client)

    async def test_short_payload_raises(self) -> None:
        client = _client_with_reads({ensto_helper.CALIBRATION_UUID: b"\x14"})

        with pytest.raises(ValueError, match="expected at least 2"):
            await ensto_helper.get_calibration_dict(client)


class TestGetVacationDict:
    """Test get_vacation_dict."""

    async def test_parses_vacation_data(self) -> None:
        payload = bytearray(
            [26, 1, 2, 8, 30, 26, 1, 9, 8, 30]
        ) + struct.pack("<h", 150) + b"\x00\x00" + b"\x01"
        client = _client_with_reads({ensto_helper.VACATION_TIME_UUID: bytes(payload)})

        result = await ensto_helper.get_vacation_dict(client)

        assert result["dateFrom"] == "2026-01-02T08:30:00"
        assert result["dateTo"] == "2026-01-09T08:30:00"
        assert result["offsetTemperature"] == 1.5
        assert result["enabled"] is True

    async def test_invalid_enabled_raises(self) -> None:
        payload = bytearray(15)
        payload[0:5] = b"\x1a\x01\x02\x08\x1e"
        payload[5:10] = b"\x1a\x01\t\x08\x1e"
        payload[14] = 7
        client = _client_with_reads({ensto_helper.VACATION_TIME_UUID: bytes(payload)})

        with pytest.raises(ValueError, match="Invalid vacation enabled"):
            await ensto_helper.get_vacation_dict(client)


class TestSetVacation:
    """Test set_vacation."""

    async def test_writes_pairing_and_payload(self) -> None:
        client = _client_with_reads({})
        date_from = datetime(2026, 1, 2, 8, 30)
        date_to = datetime(2026, 1, 9, 8, 30)

        result = await ensto_helper.set_vacation(
            client,
            reset_code=bytes([1, 2, 3, 4]),
            date_from=date_from,
            date_to=date_to,
            offset_temperature=1.5,
            enabled=True,
        )

        assert result is True
        reset_calls = client.write_gatt_char.call_args_list
        assert len(reset_calls) == 2
        written_uuid, written_payload = reset_calls[1].args
        assert written_uuid == ensto_helper.VACATION_TIME_UUID
        assert bytes(written_payload) == (
            b"\x1a\x01\x02\x08\x1e\x1a\x01\t\x08\x1e\x96\x00\x00\x00\x01"
        )

    async def test_end_before_start_raises(self) -> None:
        client = _client_with_reads({})

        with pytest.raises(ValueError, match="End date must be after start date"):
            await ensto_helper.set_vacation(
                client,
                bytes([1, 2, 3, 4]),
                datetime(2026, 1, 9, 8, 30),
                datetime(2026, 1, 2, 8, 30),
                1.5,
                True,
            )

    async def test_offset_out_of_range_raises(self) -> None:
        client = _client_with_reads({})

        with pytest.raises(ValueError, match="out of range"):
            await ensto_helper.set_vacation(
                client,
                bytes([1, 2, 3, 4]),
                datetime(2026, 1, 2, 8, 30),
                datetime(2026, 1, 9, 8, 30),
                100.0,
                True,
            )


class TestSetBoost:
    """Test set_boost."""

    async def test_writes_pairing_and_boost_payload(self) -> None:
        client = _client_with_reads({})

        result = await ensto_helper.set_boost(
            client,
            reset_code=bytes([1, 2, 3, 4]),
            boost_enabled=True,
            boost_offset_degrees=1.5,
            boost_time_set_point=30,
        )

        assert result is True
        calls = client.write_gatt_char.call_args_list
        assert len(calls) == 2
        written_uuid, written_payload = calls[1].args
        assert written_uuid == ensto_helper.BOOST_UUID
        assert bytes(written_payload) == b"\x01\x96\x00\x00\x1e\x00\x00\x00"


class TestReadGattValidation:
    """Test read_gatt argument validation."""

    async def test_invalid_retries_raises(self) -> None:
        with pytest.raises(ValueError, match="max_retries"):
            await ensto_helper.read_gatt(MagicMock(), "uuid", max_retries=0)

    async def test_invalid_packets_raises(self) -> None:
        with pytest.raises(ValueError, match="max_packets"):
            await ensto_helper.read_gatt(MagicMock(), "uuid", max_packets=0)

    async def test_invalid_timeout_raises(self) -> None:
        with pytest.raises(ValueError, match="timeout"):
            await ensto_helper.read_gatt(MagicMock(), "uuid", timeout=0)


class TestGetSettingsDict:
    """Test get_settings_dict and its readers."""

    async def test_reads_all_settings(self) -> None:
        reads = {
            ensto_helper.DAYLIGHT_SAVING_UUID: bytes(
                [1, 0] + list(struct.pack("<hhh", 1, 1, 120))
            ),
            ensto_helper.POWER_CONTROL_CYCLE_UUID: b"\x3c",
            ensto_helper.CHILD_LOCK_UUID: struct.pack("<BH", 1, 4321),
            ensto_helper.LED_BRIGHTNESS_UUID: bytes([50, 60, 70]),
            ensto_helper.ENERGY_UNIT_UUID: struct.pack("<BBH", 1, 0, 120),
            ensto_helper.ALARM_CODE_UUID: b"\x24",
            ensto_helper.MASTER_CONTROL_UUID: bytes([1, 2]),
        }
        client = _client_with_reads(reads)

        result = await ensto_helper.get_settings_dict(client)

        assert result["daylightSaving"] == {
            "enabled": True,
            "winterToSummerOffsetHours": 1,
            "summerToWinterOffsetHours": 1,
            "timezoneOffsetMinutes": 120,
        }
        assert result["powerControlCycle"] == 60
        assert result["childLock"] == {"enabled": True, "lockValue": 4321}
        assert result["ledBrightness"] == {"red": 50, "green": 60, "blue": 70}
        assert result["energyUnit"] == {"currency": 1, "price": 1.2}
        assert result["alarmCode"] == {
            "code": 0x24,
            "alarms": ["high_limit", "floor_sensor_missing"],
        }
        assert result["masterControl"] == {"state": 1, "slaveCount": 2}

    async def test_no_alarms(self) -> None:
        client = _client_with_reads({ensto_helper.ALARM_CODE_UUID: b"\x00"})

        result = await ensto_helper.get_alarm_code_dict(client)

        assert result == {"code": 0, "alarms": []}

    async def test_failed_read_returns_none(self) -> None:
        client = MagicMock()
        client.read_gatt_char = AsyncMock(side_effect=OSError("gone"))

        result = await ensto_helper.get_settings_dict(client)

        assert result["daylightSaving"] is None
        assert result["powerControlCycle"] is None
        assert result["childLock"] is None
        assert result["ledBrightness"] is None
        assert result["energyUnit"] is None
        assert result["alarmCode"] is None
        assert result["masterControl"] is None


class TestGetJsonDictExtraSections:
    """Test the settings and boost sections in get_json_dict."""

    async def test_includes_settings_and_boost(self) -> None:
        payload = bytearray(20)
        payload[1:3] = struct.pack("<H", 250)
        payload[4:6] = struct.pack("<h", 200)
        payload[6:8] = struct.pack("<h", 400)
        payload[8] = 1
        reads = {
            ensto_helper.DEVICE_NAME_UUID: b"Kitchen\x00",
            ensto_helper.DATA_UUID: bytes(payload),
            ensto_helper.CALENDAR_MODE_UUID: b"\x01",
            ensto_helper.BOOST_UUID: struct.pack(
                "<bhHBH", 1, 150, 0, 30, 60
            ),
            ensto_helper.DAYLIGHT_SAVING_UUID: bytes(8),
            ensto_helper.POWER_CONTROL_CYCLE_UUID: b"\x3c",
            ensto_helper.CHILD_LOCK_UUID: bytes(3),
            ensto_helper.LED_BRIGHTNESS_UUID: bytes([50, 50, 50]),
            ensto_helper.ENERGY_UNIT_UUID: struct.pack("<BBH", 1, 0, 120),
            ensto_helper.ALARM_CODE_UUID: b"\x00",
            ensto_helper.MASTER_CONTROL_UUID: bytes([1, 0]),
        }
        client = _client_with_reads(reads)

        with (
            patch.object(
                ensto_helper,
                "get_datetime",
                new=AsyncMock(
                    return_value=datetime(2026, 12, 6, 9, 8, 6)
                ),
            ),
            patch.object(
                ensto_helper,
                "get_monitoring_dict",
                new=AsyncMock(return_value={}),
            ),
            patch.object(
                ensto_helper,
                "get_realtime_power_dict",
                new=AsyncMock(return_value=[]),
            ),
            patch.object(
                ensto_helper,
                "get_vacation_dict",
                new=AsyncMock(return_value={}),
            ),
            patch.object(
                ensto_helper,
                "get_information_dict",
                new=AsyncMock(return_value={}),
            ),
            patch.object(
                ensto_helper,
                "get_calibration_dict",
                new=AsyncMock(return_value={}),
            ),
            patch.object(
                ensto_helper,
                "get_calendar_name",
                new=AsyncMock(return_value="Program 1"),
            ),
            patch.object(
                ensto_helper,
                "get_calendar_day_dict",
                new=AsyncMock(return_value={"days": []}),
            ),
        ):
            result = await ensto_helper.get_json_dict(client)

        assert result["settings"]["alarmCode"] == {"code": 0, "alarms": []}
        assert result["settings"]["powerControlCycle"] == 60
        assert result["boost"]["boostEnabled"] is True
        assert result["boost"]["boostOffsetDegrees"] == 1.5


class TestParseFloorArea:
    """Test parse_floor_area."""

    async def test_decodes_area(self) -> None:
        assert ensto_helper.parse_floor_area(struct.pack("<H", 40)) == 40

    async def test_short_payload_raises(self) -> None:
        with pytest.raises(ValueError, match="expected at least 2"):
            ensto_helper.parse_floor_area(b"\x28")


class TestConsumptionReaders:
    """Test get_monitoring_dict and get_realtime_power_dict."""

    @staticmethod
    def _client(reads: dict[str, bytes]) -> MagicMock:
        client = _client_with_reads(reads)
        client.mtu_size = 247
        return client

    @staticmethod
    def _monitoring_payload() -> bytes:
        """Build a valid monitoring payload with ratio 50 everywhere."""
        return (
            bytes([1, 1, 26])
            + bytes([0, 50]) * 8
            + bytes([1, 26])
            + bytes([0, 50]) * 13
        )

    @staticmethod
    def _final_packet(payload: bytes) -> bytes:
        """Wrap a payload in a single final GATT packet."""
        return bytes([0x40]) + payload

    async def test_monitoring_uses_device_power(self) -> None:
        client = self._client(
            {
                ensto_helper.POWER_UUID: self._final_packet(
                    self._monitoring_payload()
                ),
                ensto_helper.HEATING_POWER_UUID: struct.pack("<H", 200),
            }
        )

        result = await ensto_helper.get_monitoring_dict(client)

        assert result["onOffRatio7Days"][0]["consumption"] == 2.4

    async def test_monitoring_monthly_records(self) -> None:
        client = self._client(
            {
                ensto_helper.POWER_UUID: self._final_packet(
                    self._monitoring_payload()
                ),
                ensto_helper.HEATING_POWER_UUID: struct.pack("<H", 200),
            }
        )

        result = await ensto_helper.get_monitoring_dict(client)

        assert result["onOffRatio12Months"][0]["ratio"] == 50

    async def test_realtime_power_uses_device_power(self) -> None:
        client = self._client(
            {
                ensto_helper.REAL_TIME_POWER_UUID: self._final_packet(
                    bytes([14, 1, 12, 26]) + bytes([0, 50])
                ),
                ensto_helper.HEATING_POWER_UUID: struct.pack("<H", 300),
            }
        )

        result = await ensto_helper.get_realtime_power_dict(client)

        assert result[0]["consumption"] == 0.15
