"""Data coordinator: REST polling as a fallback, MQTT pushes for live updates."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    MasterbuiltApi,
    MasterbuiltAuthError,
    MasterbuiltDevice,
    MasterbuiltError,
)
from .const import DOMAIN, POLL_INTERVAL_SECONDS
from .mqtt import MasterbuiltMqtt

_LOGGER = logging.getLogger(__name__)

# data: {thing_name: reported_state_dict}
type MasterbuiltData = dict[str, dict[str, Any]]


class MasterbuiltCoordinator(DataUpdateCoordinator[MasterbuiltData]):
    """Holds the latest reported state for every paired device on an account."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        api: MasterbuiltApi,
        devices: list[MasterbuiltDevice],
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=POLL_INTERVAL_SECONDS),
        )
        self.api = api
        self.devices = {d.thing_name: d for d in devices}
        self.mqtt: MasterbuiltMqtt | None = None
        self._token_lock = asyncio.Lock()

    async def _async_update_data(self) -> MasterbuiltData:
        data: MasterbuiltData = dict(self.data or {})
        try:
            for thing, device in self.devices.items():
                reported = await self.api.get_shadow(device)
                if reported:
                    data[thing] = reported
        except MasterbuiltAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except MasterbuiltError as err:
            raise UpdateFailed(str(err)) from err
        return data

    async def async_get_token(self, force_new: bool) -> str:
        """Token for MQTT; re-login when asked (after a disconnect/refusal)."""
        async with self._token_lock:
            if force_new or not self.api.token:
                return await self.api.login()
            return self.api.token

    @callback
    def handle_mqtt_reported(self, thing: str, reported: dict[str, Any]) -> None:
        if thing not in self.devices:
            return
        data = dict(self.data or {})
        data[thing] = reported
        self.async_set_updated_data(data)

    async def async_send_desired(self, thing: str, desired: dict[str, Any]) -> None:
        if self.mqtt is None:
            raise MasterbuiltError("MQTT is not running; commands are unavailable")
        try:
            await self.mqtt.async_publish_desired(thing, desired)
        except RuntimeError as err:
            raise MasterbuiltError(str(err)) from err
