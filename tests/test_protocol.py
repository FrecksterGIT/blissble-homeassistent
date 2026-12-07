"""Protocol tests, ported from upstream pkg/bliss/protocol_test.go vectors."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

_PROTOCOL = Path(__file__).parents[1] / "custom_components" / "bliss_ble" / "protocol.py"
_spec = importlib.util.spec_from_file_location("bliss_protocol", _PROTOCOL)
protocol = importlib.util.module_from_spec(_spec)
sys.modules["bliss_protocol"] = protocol
_spec.loader.exec_module(protocol)


def test_fixed_frames() -> None:
    assert protocol.CMD_OPEN.hex() == "ff58ea41cf0301"
    assert protocol.CMD_CLOSE.hex() == "ff58ea411f0301"
    assert protocol.CMD_STOP.hex() == "ff58ea415f0301"
    assert protocol.CMD_READ_STATUS.hex() == "ff58ea41d10301"


def test_login() -> None:
    assert protocol.login_command("xxxxxx").hex() == "ff03030303787878787878"
    # Short passwords are zero-padded to 6 bytes.
    assert protocol.login_command("ab").hex() == "ff03030303616200000000"


def test_goto_range_1000() -> None:
    assert protocol.goto_command(50, 1000).hex() == "ff58ea41bf03f401"
    assert protocol.goto_command(100, 1000).hex() == "ff58ea41bf03e803"
    assert protocol.goto_command(0, 1000).hex() == "ff58ea41bf030000"
    assert protocol.goto_command(150, 1000).hex() == "ff58ea41bf03e803"  # clamped


def test_goto_single_byte_range() -> None:
    assert protocol.goto_command(50, 100).hex() == "ff58ea41bf0332"


def test_parse_status_pushed_low_battery_reversed() -> None:
    ev = protocol.parse_response(bytes.fromhex("ff010203d20940"))
    assert ev.type is protocol.EventType.STATUS
    assert ev.position == 0x40
    assert ev.reversed is True
    assert ev.battery is protocol.BatteryLevel.LOW
    assert ev.position_raw is None


def test_parse_status_reply_with_raw() -> None:
    # flags 0x10 -> battery none; 50 % with raw 500 (f4 01).
    ev = protocol.parse_response(bytes.fromhex("ff010203d21032f401"))
    assert ev.position == 50
    assert ev.position_raw == 500
    assert ev.battery is protocol.BatteryLevel.NONE
    ev = protocol.parse_response(bytes.fromhex("ff010203d10264"))
    assert ev.opcode == 0xD1
    assert ev.reversed is False
    assert ev.limit_setting is True
    assert ev.battery is protocol.BatteryLevel.NORMAL


def test_parse_login_result() -> None:
    assert protocol.parse_response(bytes.fromhex("ff010203d40001")).success is True
    assert protocol.parse_response(bytes.fromhex("ff010203d40000")).success is False


def test_parse_rejects_bad_frames() -> None:
    assert protocol.parse_response(b"\x01\x02") is None
    assert protocol.parse_response(bytes.fromhex("aabbccddee")) is None
    assert protocol.parse_response(bytes.fromhex("ff010203d201")) is None  # too short


def test_parse_unknown_opcode() -> None:
    ev = protocol.parse_response(bytes.fromhex("ff010203ab"))
    assert ev.type is protocol.EventType.UNKNOWN
    assert ev.opcode == 0xAB


def test_upstream_captured_status_frames() -> None:
    # Vectors copied from upstream protocol_test.go.
    ev = protocol.parse_response(bytes.fromhex("ff010203d1024bee02ce1f00"))
    assert (ev.position, ev.position_raw, ev.battery) == (75, 750, protocol.BatteryLevel.NORMAL)
    ev = protocol.parse_response(bytes.fromhex("ff010203d21064e803"))
    assert (ev.position, ev.position_raw, ev.battery) == (100, 1000, protocol.BatteryLevel.NONE)
    ev = protocol.parse_response(bytes.fromhex("ff010203d10263e703ce1fb3"))
    assert ev.position == 99


def test_upstream_result_frames() -> None:
    assert protocol.parse_response(bytes.fromhex("ff010203d70001")).type is protocol.EventType.TIMER_SET
    assert protocol.parse_response(bytes.fromhex("ff010203d80001")).type is protocol.EventType.TIMER_DELETE
    ev = protocol.parse_response(bytes.fromhex("ff010203d6000a"))
    assert (ev.type, ev.index) == (protocol.EventType.TIMER_INDEX, 10)
