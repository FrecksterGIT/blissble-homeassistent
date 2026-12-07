"""Cover entity for Bliss blinds."""

from __future__ import annotations

from typing import Any

from homeassistant.components.cover import (
    ATTR_POSITION,
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import BlissConfigEntry, BlissCoordinator
from .entity import BlissEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BlissConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the cover."""
    async_add_entities([BlissCover(entry.runtime_data)])


class BlissCover(BlissEntity, CoverEntity):
    """A Bliss roller blind."""

    _attr_name = None  # use the device name
    _attr_device_class = CoverDeviceClass.SHADE
    _attr_supported_features = (
        CoverEntityFeature.OPEN
        | CoverEntityFeature.CLOSE
        | CoverEntityFeature.STOP
        | CoverEntityFeature.SET_POSITION
    )

    def __init__(self, coordinator: BlissCoordinator) -> None:
        """Initialize."""
        super().__init__(coordinator, "cover")

    @property
    def current_cover_position(self) -> int | None:
        """Return 0 (closed) .. 100 (open)."""
        return self.coordinator.data.position

    @property
    def is_closed(self) -> bool | None:
        """Return whether the blind is fully closed."""
        pos = self.coordinator.data.position
        return None if pos is None else pos == 0

    @property
    def is_opening(self) -> bool:
        """Return whether the blind is opening."""
        return self.coordinator.data.moving == "opening"

    @property
    def is_closing(self) -> bool:
        """Return whether the blind is closing."""
        return self.coordinator.data.moving == "closing"

    async def async_open_cover(self, **kwargs: Any) -> None:
        """Open; with invert the motor's 'down' raises the blind."""
        coord = self.coordinator
        action = coord.device.close if coord.invert else coord.device.open
        await coord.async_command(action, "opening")

    async def async_close_cover(self, **kwargs: Any) -> None:
        """Close."""
        coord = self.coordinator
        action = coord.device.open if coord.invert else coord.device.close
        await coord.async_command(action, "closing")

    async def async_stop_cover(self, **kwargs: Any) -> None:
        """Stop."""
        await self.coordinator.async_command(self.coordinator.device.stop, None)

    async def async_set_cover_position(self, **kwargs: Any) -> None:
        """Move to a position."""
        coord = self.coordinator
        target: int = kwargs[ATTR_POSITION]
        current = coord.data.position
        moving = None
        if current is not None and target != current:
            moving = "opening" if target > current else "closing"
        device_target = coord.to_device(target)
        await coord.async_command(lambda: coord.device.set_position(device_target), moving)
