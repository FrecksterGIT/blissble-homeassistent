"""Battery sensor for Bliss blinds."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import BlissConfigEntry, BlissCoordinator
from .entity import BlissEntity
from .protocol import BatteryLevel

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BlissConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensor."""
    async_add_entities([BlissBatterySensor(entry.runtime_data)])


class BlissBatterySensor(BlissEntity, SensorEntity):
    """Coarse battery state reported by the motor (normal / low / none)."""

    _attr_translation_key = "battery_state"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [level.value for level in BatteryLevel]
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: BlissCoordinator) -> None:
        """Initialize."""
        super().__init__(coordinator, "battery_state")

    @property
    def native_value(self) -> str | None:
        """Return the battery state."""
        battery = self.coordinator.data.battery
        return battery.value if battery else None
