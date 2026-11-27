"""Diagnostics with credentials and app values redacted."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from . import MasterbuiltConfigEntry
from .const import CONF_AUTHORIZER, CONF_CLIENT_ID, CONF_IOT_ENDPOINT

TO_REDACT = {CONF_USERNAME, CONF_PASSWORD, CONF_CLIENT_ID, CONF_AUTHORIZER, CONF_IOT_ENDPOINT, "ssid"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: MasterbuiltConfigEntry
) -> dict[str, Any]:
    coordinator = entry.runtime_data
    return {
        "entry": async_redact_data({**entry.data, **entry.options}, TO_REDACT),
        "mqtt_connected": bool(coordinator.mqtt and coordinator.mqtt.connected),
        "devices": [
            {
                "model": d.model,
                "paired_device_keys": sorted(d.raw.keys()),
                "reported": async_redact_data((coordinator.data or {}).get(t, {}), TO_REDACT),
            }
            for t, d in coordinator.devices.items()
        ],
    }
