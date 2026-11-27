"""Constants for the Masterbuilt integration."""

from __future__ import annotations

DOMAIN = "masterbuilt"

# Config entry keys
CONF_CLIENT_ID = "client_id"
CONF_AUTHORIZER = "authorizer_name"
CONF_IOT_ENDPOINT = "iot_endpoint"

# Masterbuilt cloud REST API
API_BASE = "https://cas.masterbuilt.com/api/v1"

# REST polling is only a fallback; live updates arrive over MQTT.
POLL_INTERVAL_SECONDS = 300

# Sent with every request so Masterbuilt can tell where the traffic comes from.
USER_AGENT = "ha-masterbuilt (Home Assistant custom integration)"

PLATFORMS = ["binary_sensor", "number", "sensor"]
