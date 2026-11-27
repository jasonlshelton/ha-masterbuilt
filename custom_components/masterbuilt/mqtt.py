"""Live updates and commands over AWS IoT MQTT (WebSocket + custom authorizer).

The Masterbuilt app connects to AWS IoT over wss://<endpoint>/mqtt using the
same bearer token it gets from the REST login, passed as the MQTT username with
the custom authorizer name appended. No password, no SigV4.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import paho.mqtt.client as paho
from homeassistant.core import HomeAssistant
from homeassistant.util.ssl import client_context
from paho.mqtt.enums import CallbackAPIVersion

from .api import reported_from_shadow

_LOGGER = logging.getLogger(__name__)

TOKEN_REFRESH_MIN_INTERVAL = 60  # seconds between forced re-logins after disconnects


class MasterbuiltMqtt:
    """Runs a paho client on its own thread and hands updates to HA's loop."""

    def __init__(
        self,
        hass: HomeAssistant,
        endpoint: str,
        authorizer: str,
        get_token: Callable[[bool], Awaitable[str]],
        thing_names: list[str],
        on_reported: Callable[[str, dict[str, Any]], None],
    ) -> None:
        self._hass = hass
        self._endpoint = endpoint
        self._authorizer = authorizer
        self._get_token = get_token  # get_token(force_new) -> token
        self._things = thing_names
        self._on_reported = on_reported
        self._client: paho.Client | None = None
        self._stopping = False
        self._last_refresh = 0.0
        self.connected = False

    def _username(self, token: str) -> str:
        return f"{token}?x-amz-customauthorizer-name={self._authorizer}"

    async def async_start(self) -> None:
        token = await self._get_token(False)
        client = paho.Client(
            callback_api_version=CallbackAPIVersion.VERSION2,
            client_id=f"ha-masterbuilt-{uuid.uuid4()}",
            transport="websockets",
            protocol=paho.MQTTv311,
        )
        client.ws_set_options(path="/mqtt")
        client.tls_set_context(client_context())
        client.username_pw_set(self._username(token), None)
        client.reconnect_delay_set(min_delay=5, max_delay=300)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        self._client = client
        self._stopping = False
        await self._hass.async_add_executor_job(self._connect)

    def _connect(self) -> None:
        assert self._client is not None
        self._client.connect_async(self._endpoint, 443, keepalive=30)
        self._client.loop_start()

    async def async_stop(self) -> None:
        self._stopping = True
        if self._client is None:
            return
        client = self._client
        self._client = None

        def _stop() -> None:
            client.disconnect()
            client.loop_stop()

        await self._hass.async_add_executor_job(_stop)

    # --- paho callbacks (run on paho's thread) --------------------------------

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            _LOGGER.warning("MQTT connect refused: %s", reason_code)
            self._schedule_token_refresh()
            return
        self.connected = True
        _LOGGER.debug("MQTT connected to %s", self._endpoint)
        for thing in self._things:
            base = f"$aws/things/{thing}/shadow"
            client.subscribe(f"{base}/update/documents", qos=1)
            client.subscribe(f"{base}/get/accepted", qos=1)
            client.publish(f"{base}/get", "", qos=1)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties) -> None:
        self.connected = False
        if self._stopping:
            return
        _LOGGER.debug("MQTT disconnected (%s); paho will reconnect", reason_code)
        # The custom authorizer validates the token on every connect, so make
        # sure the next attempt uses a fresh one.
        self._schedule_token_refresh()

    def _on_message(self, client, userdata, msg: paho.MQTTMessage) -> None:
        try:
            payload = json.loads(msg.payload or b"{}")
        except ValueError:
            _LOGGER.debug("Ignoring non-JSON message on %s", msg.topic)
            return
        parts = msg.topic.split("/")
        if len(parts) < 3:
            return
        thing = parts[2]
        reported = reported_from_shadow(payload)
        if reported:
            self._hass.loop.call_soon_threadsafe(self._on_reported, thing, reported)

    # --- token handling -------------------------------------------------------

    def _schedule_token_refresh(self) -> None:
        now = time.monotonic()
        if now - self._last_refresh < TOKEN_REFRESH_MIN_INTERVAL:
            return
        self._last_refresh = now
        self._hass.loop.call_soon_threadsafe(
            lambda: self._hass.async_create_task(self._async_refresh_token())
        )

    async def _async_refresh_token(self) -> None:
        try:
            token = await self._get_token(True)
        except Exception as err:  # noqa: BLE001 - keep the MQTT loop alive
            _LOGGER.warning("Could not refresh Masterbuilt token: %s", err)
            return
        if self._client is not None:
            self._client.username_pw_set(self._username(token), None)

    # --- commands -------------------------------------------------------------

    async def async_publish_desired(self, thing_name: str, desired: dict[str, Any]) -> None:
        """Ask the device to change state via its shadow."""
        if self._client is None or not self.connected:
            raise RuntimeError("Not connected to Masterbuilt MQTT")
        payload = json.dumps({"state": {"desired": desired}})
        topic = f"$aws/things/{thing_name}/shadow/update"
        _LOGGER.debug("Publishing %s to %s", payload, topic)
        info = self._client.publish(topic, payload, qos=1)
        if info.rc != paho.MQTT_ERR_SUCCESS:
            raise RuntimeError(f"MQTT publish failed: {paho.error_string(info.rc)}")
