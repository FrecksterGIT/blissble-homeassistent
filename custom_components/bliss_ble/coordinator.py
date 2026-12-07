"""Coordinator holding the state of one blind."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_INVERT,
    CONF_POLL_INTERVAL,
    DEFAULT_INVERT,
    DEFAULT_POLL_INTERVAL,
    DOMAIN,
    SETTLE_STABLE_READS,
    TRACK_INTERVAL,
    TRACK_TIMEOUT,
)
from .device import BlissDevice, BlissError
from .protocol import BatteryLevel, Event

_LOGGER = logging.getLogger(__name__)

type BlissConfigEntry = ConfigEntry[BlissCoordinator]


@dataclass(frozen=True, slots=True)
class BlissState:
    """Last known state in Home Assistant convention (0 = closed, 100 = open)."""

    position: int | None = None
    battery: BatteryLevel | None = None
    moving: str | None = None  # "opening", "closing" or None


class BlissCoordinator(DataUpdateCoordinator[BlissState]):
    """Polls the blind on an interval and follows it while it moves."""

    config_entry: BlissConfigEntry

    def __init__(self, hass: HomeAssistant, entry: BlissConfigEntry, device: BlissDevice) -> None:
        """Initialize."""
        poll = entry.options.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {device.address}",
            update_interval=timedelta(minutes=poll) if poll else None,
            always_update=False,
        )
        self.device = device
        self.invert: bool = entry.options.get(CONF_INVERT, DEFAULT_INVERT)
        self._track_task: asyncio.Task[None] | None = None
        self.data = BlissState()

    # --- conversion ------------------------------------------------------

    def to_ha(self, device_pos: int) -> int:
        """Device % (100 = open) -> HA %, honouring the invert option."""
        pos = max(0, min(device_pos, 100))
        return 100 - pos if self.invert else pos

    def to_device(self, ha_pos: int) -> int:
        """HA % -> device %."""
        pos = max(0, min(ha_pos, 100))
        return 100 - pos if self.invert else pos

    # --- updates ---------------------------------------------------------

    async def _async_update_data(self) -> BlissState:
        try:
            event = await self.device.request_status()
        except BlissError as err:
            raise UpdateFailed(str(err)) from err
        return self._state_from(event, moving=self.data.moving)

    def _state_from(self, event: Event, moving: str | None) -> BlissState:
        return BlissState(
            position=self.to_ha(event.position) if event.position is not None else None,
            battery=event.battery or self.data.battery,
            moving=moving,
        )

    @callback
    def handle_push(self, event: Event) -> None:
        """Status frames pushed by the motor (0xD2) or replies outside polling."""
        self.async_set_updated_data(self._state_from(event, moving=self.data.moving))

    # --- commands --------------------------------------------------------

    async def async_command(
        self, action: Callable[[], Awaitable[None]], moving: str | None
    ) -> None:
        """Run a movement command, then follow the blind until it stops."""
        try:
            await action()
        except BlissError as err:
            raise HomeAssistantError(str(err)) from err
        self.async_set_updated_data(replace(self.data, moving=moving))
        self._start_tracking()

    def _start_tracking(self) -> None:
        if self._track_task and not self._track_task.done():
            self._track_task.cancel()
        self._track_task = self.config_entry.async_create_background_task(
            self.hass, self._track_until_settled(), f"{DOMAIN} track {self.device.address}"
        )

    async def _track_until_settled(self) -> None:
        """Poll every 2 s until the position is unchanged for 2 reads (or 90 s)."""
        deadline = dt_util.utcnow() + TRACK_TIMEOUT
        last: int | None = None
        stable = 0
        try:
            while dt_util.utcnow() < deadline:
                await asyncio.sleep(TRACK_INTERVAL.total_seconds())
                try:
                    event = await self.device.request_status()
                except BlissError as err:
                    _LOGGER.debug("%s: tracking read failed: %s", self.device.name, err)
                    continue
                pos = event.position
                if pos == last:
                    stable += 1
                    if stable >= SETTLE_STABLE_READS:
                        break
                else:
                    last, stable = pos, 0
                self.async_set_updated_data(self._state_from(event, moving=self.data.moving))
        finally:
            # A newer command may have replaced this task; let that one own the state.
            if asyncio.current_task() is self._track_task:
                self.async_set_updated_data(replace(self.data, moving=None))
