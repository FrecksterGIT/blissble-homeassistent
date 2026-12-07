"""Wire format for Hunter Douglas "Bliss Smart Blinds" BLE motors.

Ported from the Go implementation in https://github.com/viggfred/blissble
(pkg/bliss/protocol.go, MIT license). Pure functions only, no Bluetooth or
Home Assistant imports, so it can be unit-tested on its own.

Frames are plaintext. Commands are written (with response) to the Command
characteristic; replies arrive as notifications on the Response characteristic,
each prefixed with the header FF 01 02 03.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum, StrEnum

SERVICE_UUID = "00010203-0405-0607-0809-0a0b0c0d1910"
COMMAND_UUID = "00010405-0405-0607-0809-0a0b0c0d1910"
RESPONSE_UUID = "00010304-0405-0607-0809-0a0b0c0d1910"

# Universal login password hard-coded in the official app.
DEFAULT_PASSWORD = "xxxxxx"
# Position range of HD1300-class motors (16-bit little-endian on the wire).
DEFAULT_RANGE = 1000

_ROLLER = bytes([0xFF, 0x58, 0xEA, 0x41])

CMD_OPEN = _ROLLER + bytes([0xCF, 0x03, 0x01])
CMD_CLOSE = _ROLLER + bytes([0x1F, 0x03, 0x01])
CMD_STOP = _ROLLER + bytes([0x5F, 0x03, 0x01])
CMD_FINE_UP = _ROLLER + bytes([0x22, 0x03, 0x01])
CMD_FINE_DOWN = _ROLLER + bytes([0x23, 0x03, 0x01])
CMD_READ_STATUS = _ROLLER + bytes([0xD1, 0x03, 0x01])
CMD_HEARTBEAT = bytes([0xFF, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01])
CMD_FAVORITE_GOTO = _ROLLER + bytes([0x93])

_GOTO_PREFIX = _ROLLER + bytes([0xBF, 0x03])
_LOGIN_PREFIX = bytes([0xFF, 0x03, 0x03, 0x03, 0x03])
_RESPONSE_HEADER = bytes([0xFF, 0x01, 0x02, 0x03])


def login_command(password: str = DEFAULT_PASSWORD) -> bytes:
    """Return the login frame; the password is zero-padded to 6 bytes."""
    pw = password.encode()
    if len(pw) < 6:
        pw = pw.ljust(6, b"\x00")
    return _LOGIN_PREFIX + pw


def position_bytes(percent: int, motor_range: int = DEFAULT_RANGE) -> bytes:
    """Encode 0..100 % scaled to the motor range.

    Range 1000 is sent as 16-bit little-endian, any other range as one byte.
    """
    percent = max(0, min(int(percent), 100))
    if motor_range <= 0:
        motor_range = DEFAULT_RANGE
    scaled = percent * motor_range // 100
    if motor_range == 1000:
        return scaled.to_bytes(2, "little")
    return bytes([scaled & 0xFF])


def goto_command(percent: int, motor_range: int = DEFAULT_RANGE) -> bytes:
    """Return the move-to-position frame for a device percentage (100 = open)."""
    return _GOTO_PREFIX + position_bytes(percent, motor_range)


class BatteryLevel(StrEnum):
    """Coarse battery state reported in status frames."""

    NORMAL = "normal"
    LOW = "low"
    NONE = "none"
    UNKNOWN = "unknown"


class EventType(IntEnum):
    """Kind of parsed response frame."""

    UNKNOWN = 0
    STATUS = 1  # 0xD1 reply / 0xD2 pushed report
    LOGIN_RESULT = 2  # 0xD4
    PASSWORD_SET = 3  # 0xD3
    TIMER_INDEX = 4  # 0xD6
    TIMER_SET = 5  # 0xD7
    TIMER_DELETE = 6  # 0xD8


@dataclass(slots=True)
class Event:
    """A parsed notification frame."""

    type: EventType
    opcode: int
    raw: bytes = field(repr=False)
    position: int | None = None  # device percentage 0..100 (100 = open)
    position_raw: int | None = None  # motor-range units, when present
    reversed: bool = False  # direction-reverse config flag, not live movement
    limit_setting: bool = False
    remote_link: bool = False
    battery: BatteryLevel | None = None
    success: bool | None = None
    index: int | None = None


_RESULT_OPCODES = {
    0xD4: EventType.LOGIN_RESULT,
    0xD3: EventType.PASSWORD_SET,
    0xD7: EventType.TIMER_SET,
    0xD8: EventType.TIMER_DELETE,
}

_BATTERY_BITS = {
    0x00: BatteryLevel.NORMAL,
    0x08: BatteryLevel.LOW,
    0x10: BatteryLevel.NONE,
}


def parse_response(frame: bytes | bytearray) -> Event | None:
    """Decode a Response notification, or return None if it is malformed."""
    frame = bytes(frame)
    if len(frame) < 5 or not frame.startswith(_RESPONSE_HEADER):
        return None
    payload = frame[4:]
    op = payload[0]

    if op in (0xD1, 0xD2):
        if len(payload) < 3:
            return None
        flags = payload[1]
        event = Event(
            type=EventType.STATUS,
            opcode=op,
            raw=frame,
            position=payload[2],
            reversed=bool(flags & 0x01),
            limit_setting=bool(flags & 0x02),
            remote_link=bool(flags & 0x04),
            battery=_BATTERY_BITS.get(flags & 0x18, BatteryLevel.UNKNOWN),
        )
        if len(payload) >= 5:
            event.position_raw = payload[3] | (payload[4] << 8)
        return event

    if op in _RESULT_OPCODES:
        if len(payload) < 3:
            return None
        return Event(
            type=_RESULT_OPCODES[op], opcode=op, raw=frame, success=payload[2] > 0
        )

    if op == 0xD6:
        if len(payload) < 3:
            return None
        return Event(type=EventType.TIMER_INDEX, opcode=op, raw=frame, index=payload[2])

    return Event(type=EventType.UNKNOWN, opcode=op, raw=frame)
