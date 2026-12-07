"""Bliss Smart Blinds (Hunter Douglas) over Bluetooth Low Energy."""

from __future__ import annotations

import logging

from homeassistant.components import bluetooth
from homeassistant.components.bluetooth.match import ADDRESS, BluetoothCallbackMatcher
from homeassistant.const import CONF_ADDRESS, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady

from .const import (
    CONF_IDLE_DISCONNECT,
    CONF_MOTOR_RANGE,
    DEFAULT_IDLE_DISCONNECT,
    DEFAULT_MOTOR_RANGE,
)
from .coordinator import BlissConfigEntry, BlissCoordinator
from .device import BlissDevice

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.COVER, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: BlissConfigEntry) -> bool:
    """Set up a blind from a config entry."""
    address: str = entry.data[CONF_ADDRESS]
    ble_device = bluetooth.async_ble_device_from_address(hass, address.upper(), connectable=True)
    if ble_device is None:
        raise ConfigEntryNotReady(f"Blind {address} not found by any Bluetooth adapter or proxy")

    device = BlissDevice(
        ble_device,
        motor_range=entry.options.get(CONF_MOTOR_RANGE, DEFAULT_MOTOR_RANGE),
        idle_disconnect=entry.options.get(CONF_IDLE_DISCONNECT, DEFAULT_IDLE_DISCONNECT),
    )
    coordinator = BlissCoordinator(hass, entry, device)

    @callback
    def _async_on_advertisement(
        service_info: bluetooth.BluetoothServiceInfoBleak, _change: bluetooth.BluetoothChange
    ) -> None:
        # Keep the BLEDevice fresh so reconnects use the best adapter/proxy.
        device.set_ble_device(service_info.device)

    entry.async_on_unload(
        bluetooth.async_register_callback(
            hass,
            _async_on_advertisement,
            BluetoothCallbackMatcher({ADDRESS: address.upper()}),
            bluetooth.BluetoothScanningMode.PASSIVE,
        )
    )
    entry.async_on_unload(device.register_callback(coordinator.handle_push))

    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: BlissConfigEntry) -> None:
    """Reload when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: BlissConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.device.disconnect()
    return unloaded
