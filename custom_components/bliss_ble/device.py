"""BLE client for a single Bliss Smart Blinds motor.

Connection handling follows the upstream Go client (pkg/bliss/client.go):
connect, subscribe to the Response characteristic, log in, then write command
frames (with response). Battery motors drop the link when idle, so a failed
write triggers one reconnect and retry. Unlike upstream, scanning is left to
Home Assistant's Bluetooth stack, so this works with local adapters and with
ESPHome Bluetooth proxies alike.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import contextlib
import logging

from bleak import BleakClient
from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from bleak_retry_connector import (
    BleakClientWithServiceCache,
    BleakNotFoundError,
    establish_connection,
)

from .const import LOGIN_TIMEOUT, STATUS_TIMEOUT
from .protocol import (
    CMD_CLOSE,
    CMD_OPEN,
    CMD_READ_STATUS,
    CMD_STOP,
    COMMAND_UUID,
    DEFAULT_PASSWORD,
    DEFAULT_RANGE,
    RESPONSE_UUID,
    Event,
    EventType,
    goto_command,
    login_command,
    parse_response,
)

_LOGGER = logging.getLogger(__name__)


class BlissError(Exception):
    """Communication with the blind failed."""


class BlissDevice:
    """Async client for one motor."""

    def __init__(
        self,
        ble_device: BLEDevice,
        *,
        password: str = DEFAULT_PASSWORD,
        motor_range: int = DEFAULT_RANGE,
        idle_disconnect: float = 30.0,
    ) -> None:
        """Initialize the client."""
        self._ble_device = ble_device
        self._password = password
        self._motor_range = motor_range
        self._idle_disconnect = idle_disconnect

        self._client: BleakClient | None = None
        self._lock = asyncio.Lock()
        # Serializes status requests so a poll and movement tracking can't
        # overwrite each other's pending reply future.
        self._status_lock = asyncio.Lock()
        self._login_future: asyncio.Future[bool] | None = None
        self._status_future: asyncio.Future[Event] | None = None
        self._idle_handle: asyncio.TimerHandle | None = None
        self._idle_task: asyncio.Task[None] | None = None
        self._callbacks: list[Callable[[Event], None]] = []
        self.last_status: Event | None = None

    @property
    def address(self) -> str:
        """Return the Bluetooth address."""
        return self._ble_device.address

    @property
    def name(self) -> str:
        """Return the advertised name."""
        return self._ble_device.name or self._ble_device.address

    @property
    def connected(self) -> bool:
        """Return whether a link is currently up."""
        return self._client is not None and self._client.is_connected

    def set_ble_device(self, ble_device: BLEDevice) -> None:
        """Update the BLEDevice from a fresh advertisement (or another proxy)."""
        self._ble_device = ble_device

    def set_options(self, *, motor_range: int, idle_disconnect: float) -> None:
        """Apply changed options without reconnecting."""
        self._motor_range = motor_range
        self._idle_disconnect = idle_disconnect

    def register_callback(self, callback: Callable[[Event], None]) -> Callable[[], None]:
        """Register a callback for status events; returns an unsubscribe function."""
        self._callbacks.append(callback)

        def _unsubscribe() -> None:
            self._callbacks.remove(callback)

        return _unsubscribe

    # --- public commands -------------------------------------------------

    async def open(self) -> None:
        """Raise the blind."""
        await self._send(CMD_OPEN)

    async def close(self) -> None:
        """Lower the blind."""
        await self._send(CMD_CLOSE)

    async def stop(self) -> None:
        """Stop movement."""
        await self._send(CMD_STOP)

    async def set_position(self, device_percent: int) -> None:
        """Move to a device percentage (100 = open)."""
        await self._send(goto_command(device_percent, self._motor_range))

    async def request_status(self) -> Event:
        """Ask for a status report and wait for the reply."""
        async with self._status_lock:
            loop = asyncio.get_running_loop()
            future: asyncio.Future[Event] = loop.create_future()
            self._status_future = future
            try:
                await self._send(CMD_READ_STATUS)
                async with asyncio.timeout(STATUS_TIMEOUT):
                    return await future
            except TimeoutError as err:
                raise BlissError("No status reply from blind") from err
            finally:
                if self._status_future is future:
                    self._status_future = None

    async def disconnect(self) -> None:
        """Drop the link."""
        self._cancel_idle_timer()
        async with self._lock:
            await self._disconnect_locked()

    # --- internals -------------------------------------------------------

    async def _send(self, frame: bytes) -> None:
        async with self._lock:
            try:
                await self._ensure_connected()
                await self._write(frame)
            except (BleakError, BlissError, TimeoutError) as err:
                # Battery motors drop idle links; reconnect once and retry,
                # like the upstream client's Send().
                _LOGGER.debug("%s: write failed (%s), reconnecting", self.name, err)
                await self._disconnect_locked()
                try:
                    await self._ensure_connected()
                    await self._write(frame)
                except (BleakError, BlissError, TimeoutError) as retry_err:
                    await self._disconnect_locked()
                    raise BlissError(
                        f"Could not reach {self.name}: {retry_err}"
                    ) from retry_err
            finally:
                self._reset_idle_timer()

    async def _write(self, frame: bytes) -> None:
        assert self._client is not None
        _LOGGER.debug("%s: send %s", self.name, frame.hex())
        await self._client.write_gatt_char(COMMAND_UUID, frame, response=True)

    async def _ensure_connected(self) -> None:
        if self.connected:
            return
        _LOGGER.debug("%s: connecting", self.name)
        try:
            client = await establish_connection(
                BleakClientWithServiceCache,
                self._ble_device,
                self.name,
                disconnected_callback=self._on_disconnected,
                ble_device_callback=lambda: self._ble_device,
            )
        except BleakNotFoundError as err:
            raise BlissError(f"{self.name} not found, is it in range?") from err
        self._client = client
        try:
            await client.start_notify(RESPONSE_UUID, self._on_notify)
            await self._login()
        except Exception:
            await self._disconnect_locked()
            raise
        _LOGGER.debug("%s: connected and logged in", self.name)

    async def _login(self) -> None:
        loop = asyncio.get_running_loop()
        future: asyncio.Future[bool] = loop.create_future()
        self._login_future = future
        try:
            await self._write(login_command(self._password))
            async with asyncio.timeout(LOGIN_TIMEOUT):
                ok = await future
        except TimeoutError as err:
            raise BlissError("Login timed out") from err
        finally:
            self._login_future = None
        if not ok:
            raise BlissError("Login rejected")

    async def _disconnect_locked(self) -> None:
        client, self._client = self._client, None
        if client is None:
            return
        with contextlib.suppress(BleakError, EOFError, TimeoutError):
            if client.is_connected:
                with contextlib.suppress(BleakError, ValueError):
                    await client.stop_notify(RESPONSE_UUID)
            await client.disconnect()

    def _on_disconnected(self, client: BleakClient) -> None:
        _LOGGER.debug("%s: disconnected", self.name)
        if self._client is client:
            self._client = None

    def _on_notify(self, _char: BleakGATTCharacteristic, data: bytearray) -> None:
        event = parse_response(data)
        if event is None:
            _LOGGER.debug("%s: unparsed notification %s", self.name, bytes(data).hex())
            return
        _LOGGER.debug("%s: recv %s", self.name, event.raw.hex())

        if event.type is EventType.LOGIN_RESULT:
            if self._login_future and not self._login_future.done():
                self._login_future.set_result(bool(event.success))
            return

        if event.type is EventType.STATUS:
            self.last_status = event
            if self._status_future and not self._status_future.done():
                self._status_future.set_result(event)
            for callback in list(self._callbacks):
                callback(event)

    def _reset_idle_timer(self) -> None:
        self._cancel_idle_timer()
        if self._idle_disconnect > 0:
            loop = asyncio.get_running_loop()
            self._idle_handle = loop.call_later(self._idle_disconnect, self._on_idle)

    def _cancel_idle_timer(self) -> None:
        if self._idle_handle is not None:
            self._idle_handle.cancel()
            self._idle_handle = None

    def _on_idle(self) -> None:
        self._idle_handle = None
        _LOGGER.debug("%s: idle, disconnecting to save battery", self.name)
        self._idle_task = asyncio.get_running_loop().create_task(self._idle_disconnect_task())

    async def _idle_disconnect_task(self) -> None:
        async with self._lock:
            if self._idle_handle is not None:
                return  # a command ran meanwhile and re-armed the timer
            await self._disconnect_locked()
