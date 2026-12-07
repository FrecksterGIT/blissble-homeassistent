"""BlissDevice tests against a fake BLE client (no Bluetooth needed).

Run inside the Home Assistant container, which ships bleak and
bleak-retry-connector.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))

from bleak.exc import BleakError  # noqa: E402

from custom_components.bliss_ble import device as device_mod  # noqa: E402
from custom_components.bliss_ble.protocol import (  # noqa: E402
    CMD_OPEN,
    CMD_READ_STATUS,
    COMMAND_UUID,
    BatteryLevel,
    login_command,
)

STATUS_50 = bytes.fromhex("ff010203d10232f401")
LOGIN_OK = bytes.fromhex("ff010203d40001")
LOGIN_BAD = bytes.fromhex("ff010203d40000")


class FakeClient:
    """Mimics the parts of BleakClient the device uses."""

    def __init__(self, login_reply: bytes = LOGIN_OK, fail_writes: int = 0) -> None:
        self.is_connected = True
        self.writes: list[bytes] = []
        self._notify = None
        self._login_reply = login_reply
        self._fail_writes = fail_writes

    async def start_notify(self, _uuid, callback) -> None:
        self._notify = callback

    async def stop_notify(self, _uuid) -> None:
        self._notify = None

    async def disconnect(self) -> None:
        self.is_connected = False

    async def write_gatt_char(self, uuid, data, response) -> None:
        assert uuid == COMMAND_UUID and response is True
        if self._fail_writes:
            self._fail_writes -= 1
            raise BleakError("link dropped")
        self.writes.append(bytes(data))
        reply = None
        if bytes(data).startswith(bytes.fromhex("ff03030303")):
            reply = self._login_reply
        elif bytes(data) == CMD_READ_STATUS:
            reply = STATUS_50
        if reply is not None:
            asyncio.get_running_loop().call_soon(self._notify, None, bytearray(reply))


@pytest.fixture
def clients(monkeypatch):
    """Queue of FakeClients handed out by establish_connection."""
    queue: list[FakeClient] = []
    made: list[FakeClient] = []

    async def fake_establish(*_args, **_kwargs):
        client = queue.pop(0) if queue else FakeClient()
        made.append(client)
        return client

    monkeypatch.setattr(device_mod, "establish_connection", fake_establish)
    return SimpleNamespace(queue=queue, made=made)


def _device(idle: float = 0) -> device_mod.BlissDevice:
    ble = SimpleNamespace(address="AA:BB:CC:DD:EE:01", name="HD1300")
    return device_mod.BlissDevice(ble, idle_disconnect=idle)


def test_status_logs_in_first_and_parses_reply(clients) -> None:
    async def run():
        dev = _device()
        seen = []
        dev.register_callback(seen.append)
        ev = await dev.request_status()
        return dev, ev, seen

    dev, ev, seen = asyncio.run(run())
    client = clients.made[0]
    assert client.writes == [login_command(), CMD_READ_STATUS]
    assert (ev.position, ev.position_raw, ev.battery) == (50, 500, BatteryLevel.NORMAL)
    assert seen == [ev]
    assert dev.last_status is ev


def test_reconnects_once_when_write_fails(clients) -> None:
    # First link: login ok, then the open write fails -> reconnect on a new link.
    clients.queue.extend([FakeClient(fail_writes=0), FakeClient()])

    async def run():
        dev = _device()
        await dev.request_status()  # link 1 up
        clients.made[0]._fail_writes = 1  # next write on link 1 fails
        await dev.open()

    asyncio.run(run())
    assert len(clients.made) == 2
    assert clients.made[0].is_connected is False
    assert clients.made[1].writes == [login_command(), CMD_OPEN]


def test_rejected_login_raises(clients) -> None:
    clients.queue.extend([FakeClient(login_reply=LOGIN_BAD), FakeClient(login_reply=LOGIN_BAD)])

    with pytest.raises(device_mod.BlissError):
        asyncio.run(_device().open())
    assert all(not c.is_connected for c in clients.made)


def test_idle_disconnect(clients) -> None:
    async def run():
        dev = _device(idle=0.05)
        await dev.open()
        assert dev.connected
        await asyncio.sleep(0.15)
        return dev

    dev = asyncio.run(run())
    assert dev.connected is False


def test_concurrent_status_requests_both_get_replies(clients) -> None:
    async def run():
        dev = _device()
        return await asyncio.gather(dev.request_status(), dev.request_status())

    first, second = asyncio.run(run())
    assert first.position == second.position == 50
