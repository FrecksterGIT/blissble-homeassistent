"""Constants for the Bliss Smart Blinds (BLE) integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "bliss_ble"
MANUFACTURER = "Hunter Douglas"

# BLE local-name prefixes of supported motors (HD1000/1001/1200/1300,
# HD3600..3900, Tuiss TS...).
NAME_PREFIXES = ("HD1", "HD3", "TS")

CONF_INVERT = "invert"
CONF_MOTOR_RANGE = "motor_range"
CONF_POLL_INTERVAL = "poll_interval"  # minutes, 0 = no periodic refresh
CONF_IDLE_DISCONNECT = "idle_disconnect"  # seconds, 0 = keep connected

DEFAULT_INVERT = False
DEFAULT_MOTOR_RANGE = 1000
DEFAULT_POLL_INTERVAL = 30
DEFAULT_IDLE_DISCONNECT = 30

MOTOR_RANGES = [1000, 100]

LOGIN_TIMEOUT = 3.0  # seconds, matches the upstream client
STATUS_TIMEOUT = 5.0  # seconds to wait for a status reply

# Movement tracking after a command (mirrors blissha's trackUntilSettled).
TRACK_INTERVAL = timedelta(seconds=2)
TRACK_TIMEOUT = timedelta(seconds=90)
SETTLE_STABLE_READS = 2
