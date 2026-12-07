"""Config flow for Bliss Smart Blinds."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_discovered_service_info,
)
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_IDLE_DISCONNECT,
    CONF_INVERT,
    CONF_MOTOR_RANGE,
    CONF_POLL_INTERVAL,
    DEFAULT_IDLE_DISCONNECT,
    DEFAULT_INVERT,
    DEFAULT_MOTOR_RANGE,
    DEFAULT_POLL_INTERVAL,
    DOMAIN,
    MOTOR_RANGES,
    NAME_PREFIXES,
)
from .device import BlissDevice, BlissError
from .protocol import SERVICE_UUID

_LOGGER = logging.getLogger(__name__)


def is_bliss(info: BluetoothServiceInfoBleak) -> bool:
    """Return whether an advertisement looks like a Bliss motor."""
    if SERVICE_UUID in (uuid.lower() for uuid in info.service_uuids):
        return True
    return bool(info.name) and info.name.upper().startswith(NAME_PREFIXES)


def _title(info: BluetoothServiceInfoBleak) -> str:
    return f"{info.name or 'Bliss blind'} ({info.address[-5:]})"


class BlissConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize."""
        self._discovery: BluetoothServiceInfoBleak | None = None
        self._discovered: dict[str, BluetoothServiceInfoBleak] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return BlissOptionsFlow()

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        """Handle a blind found by Bluetooth discovery."""
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        if not is_bliss(discovery_info):
            return self.async_abort(reason="not_supported")
        self._discovery = discovery_info
        self.context["title_placeholders"] = {"name": _title(discovery_info)}
        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm a discovered blind, checking that login works."""
        assert self._discovery is not None
        errors: dict[str, str] = {}
        if user_input is not None:
            if await self._async_can_connect(self._discovery):
                return self._create(self._discovery)
            errors["base"] = "cannot_connect"
        self._set_confirm_only()
        return self.async_show_form(
            step_id="bluetooth_confirm",
            description_placeholders={"name": _title(self._discovery)},
            errors=errors,
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick one of the blinds currently seen by Home Assistant."""
        errors: dict[str, str] = {}
        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            info = self._discovered[address]
            await self.async_set_unique_id(address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            if await self._async_can_connect(info):
                return self._create(info)
            errors["base"] = "cannot_connect"

        current = self._async_current_ids(include_ignore=False)
        self._discovered = {
            info.address: info
            for info in async_discovered_service_info(self.hass, connectable=True)
            if info.address not in current and is_bliss(info)
        }
        if not self._discovered:
            return self.async_abort(reason="no_devices_found")

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ADDRESS): vol.In(
                        {addr: _title(info) for addr, info in self._discovered.items()}
                    )
                }
            ),
            errors=errors,
        )

    async def _async_can_connect(self, info: BluetoothServiceInfoBleak) -> bool:
        device = BlissDevice(info.device, idle_disconnect=0)
        try:
            await device.request_status()
        except BlissError as err:
            _LOGGER.warning("Could not talk to %s: %s", info.address, err)
            return False
        finally:
            await device.disconnect()
        return True

    def _create(self, info: BluetoothServiceInfoBleak) -> ConfigFlowResult:
        return self.async_create_entry(
            title=info.name or "Bliss blind",
            data={CONF_ADDRESS: info.address},
            options={
                CONF_INVERT: DEFAULT_INVERT,
                CONF_MOTOR_RANGE: DEFAULT_MOTOR_RANGE,
                CONF_POLL_INTERVAL: DEFAULT_POLL_INTERVAL,
                CONF_IDLE_DISCONNECT: DEFAULT_IDLE_DISCONNECT,
            },
        )


class BlissOptionsFlow(OptionsFlow):
    """Options: direction, motor range and battery/connection trade-offs."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            user_input[CONF_MOTOR_RANGE] = int(user_input[CONF_MOTOR_RANGE])
            user_input[CONF_POLL_INTERVAL] = int(user_input[CONF_POLL_INTERVAL])
            user_input[CONF_IDLE_DISCONNECT] = int(user_input[CONF_IDLE_DISCONNECT])
            return self.async_create_entry(data=user_input)

        opts = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_INVERT, default=opts.get(CONF_INVERT, DEFAULT_INVERT)
                ): bool,
                vol.Required(
                    CONF_MOTOR_RANGE,
                    default=str(opts.get(CONF_MOTOR_RANGE, DEFAULT_MOTOR_RANGE)),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[str(r) for r in MOTOR_RANGES],
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required(
                    CONF_POLL_INTERVAL,
                    default=opts.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0, max=1440, step=1, unit_of_measurement="min",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_IDLE_DISCONNECT,
                    default=opts.get(CONF_IDLE_DISCONNECT, DEFAULT_IDLE_DISCONNECT),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0, max=3600, step=1, unit_of_measurement="s",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
