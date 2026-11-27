"""Masterbuilt grills and smokers (unofficial cloud integration)."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import MasterbuiltApi, MasterbuiltAuthError, MasterbuiltError
from .const import CONF_AUTHORIZER, CONF_CLIENT_ID, CONF_IOT_ENDPOINT, PLATFORMS
from .coordinator import MasterbuiltCoordinator
from .mqtt import MasterbuiltMqtt

_LOGGER = logging.getLogger(__name__)

type MasterbuiltConfigEntry = ConfigEntry[MasterbuiltCoordinator]


def entry_setting(entry: ConfigEntry, key: str) -> str:
    """Options override data, so app values can be updated without re-adding."""
    return entry.options.get(key) or entry.data[key]


async def async_setup_entry(hass: HomeAssistant, entry: MasterbuiltConfigEntry) -> bool:
    api = MasterbuiltApi(
        async_get_clientsession(hass),
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
        entry_setting(entry, CONF_CLIENT_ID),
    )
    try:
        await api.login()
        devices = await api.get_devices()
    except MasterbuiltAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except MasterbuiltError as err:
        raise ConfigEntryNotReady(str(err)) from err

    coordinator = MasterbuiltCoordinator(hass, entry, api, devices)
    await coordinator.async_config_entry_first_refresh()

    mqtt = MasterbuiltMqtt(
        hass,
        endpoint=entry_setting(entry, CONF_IOT_ENDPOINT),
        authorizer=entry_setting(entry, CONF_AUTHORIZER),
        get_token=coordinator.async_get_token,
        thing_names=list(coordinator.devices),
        on_reported=coordinator.handle_mqtt_reported,
    )
    try:
        await mqtt.async_start()
        coordinator.mqtt = mqtt
    except Exception as err:  # noqa: BLE001 - sensors still work via REST polling
        _LOGGER.warning("MQTT start failed; live updates and control unavailable: %s", err)

    entry.runtime_data = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MasterbuiltConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded and entry.runtime_data.mqtt is not None:
        await entry.runtime_data.mqtt.async_stop()
    return unloaded


async def _async_reload(hass: HomeAssistant, entry: MasterbuiltConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
