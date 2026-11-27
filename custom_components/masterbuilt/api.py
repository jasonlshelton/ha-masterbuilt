"""REST client for the Masterbuilt cloud API (cas.masterbuilt.com).

Reverse-engineered from the Masterbuilt mobile app. Not affiliated with or
endorsed by Masterbuilt / Middleby Outdoor.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

import aiohttp

from .const import API_BASE, USER_AGENT

_LOGGER = logging.getLogger(__name__)

_HEX12 = re.compile(r"^[0-9a-fA-F]{12}$")
_HEX32 = re.compile(r"^[0-9a-fA-F]{32}$")


class MasterbuiltError(Exception):
    """Generic API error."""


class MasterbuiltAuthError(MasterbuiltError):
    """Login rejected or token no longer valid."""


@dataclass
class MasterbuiltDevice:
    """A paired grill or smoker."""

    mac: str  # device id used in API paths (lowercase hex, no separators)
    thing_name: str  # AWS IoT thing name
    name: str = "Masterbuilt"
    model: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False)


def _first(d: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in d and d[key] not in (None, ""):
            return d[key]
    return None


def _find_value(d: dict[str, Any], pattern: re.Pattern[str]) -> str | None:
    """Return the first string value anywhere in d that matches pattern."""
    stack: list[Any] = [d]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, str) and pattern.match(item):
            return item
    return None


def parse_paired_devices(payload: Any) -> list[MasterbuiltDevice]:
    """Turn the /paired-device response into devices.

    The exact response shape isn't documented, so this is deliberately
    tolerant: it accepts a bare list or a dict wrapping one, looks for the
    usual key names first, and falls back to pattern-matching the values.
    """
    items: list[Any]
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        wrapped = _first(payload, ("data", "devices", "items", "results", "pairedDevices"))
        items = wrapped if isinstance(wrapped, list) else [payload]
    else:
        items = []

    devices: list[MasterbuiltDevice] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        mac = _first(item, ("mac", "macAddress", "mac_address", "deviceMac", "device_id", "deviceId"))
        if not (isinstance(mac, str) and _HEX12.match(mac.replace(":", ""))):
            mac = _find_value(item, _HEX12)
        thing = _first(item, ("thing_name", "thingName", "iotThingName", "awsThingName", "thing"))
        if not isinstance(thing, str):
            thing = _find_value(item, _HEX32)
        if not mac or not thing:
            _LOGGER.warning(
                "Skipping paired device; could not find mac/thing name in keys %s",
                sorted(item.keys()),
            )
            continue
        name = _first(item, ("nickname", "deviceNickname", "device_nickname", "name", "deviceName"))
        model = _first(item, ("model", "modelNumber", "model_number", "sku", "productName"))
        devices.append(
            MasterbuiltDevice(
                mac=mac.replace(":", "").lower(),
                thing_name=thing,
                name=str(name) if name else f"Masterbuilt {mac[-4:]}",
                model=str(model) if model else None,
                raw=item,
            )
        )
    return devices


class MasterbuiltApi:
    """Thin async wrapper around the Masterbuilt REST API."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        username: str,
        password: str,
        client_id: str,
    ) -> None:
        self._session = session
        self._username = username
        self._password = password
        self._client_id = client_id
        self.token: str | None = None

    async def login(self) -> str:
        """Log in and store the bearer token."""
        try:
            async with self._session.post(
                f"{API_BASE}/auth/login",
                json={"username": self._username, "password": self._password},
                headers={"client-id": self._client_id, "User-Agent": USER_AGENT},
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status in (400, 401, 403):
                    body = await resp.text()
                    raise MasterbuiltAuthError(f"login rejected ({resp.status}): {body[:200]}")
                resp.raise_for_status()
                data = await resp.json()
        except aiohttp.ClientError as err:
            raise MasterbuiltError(f"login request failed: {err}") from err

        token = data.get("token") if isinstance(data, dict) else None
        if not token:
            raise MasterbuiltAuthError("login response had no token")
        self.token = token
        return token

    async def _get(self, path: str, retry_auth: bool = True) -> Any:
        if not self.token:
            await self.login()
        try:
            async with self._session.get(
                f"{API_BASE}{path}",
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "Accept": "application/json",
                    "User-Agent": USER_AGENT,
                },
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status == 401 and retry_auth:
                    _LOGGER.debug("Token rejected on %s; logging in again", path)
                    self.token = None
                    return await self._get(path, retry_auth=False)
                if resp.status == 401:
                    raise MasterbuiltAuthError("token rejected after fresh login")
                resp.raise_for_status()
                return await resp.json()
        except aiohttp.ClientError as err:
            raise MasterbuiltError(f"GET {path} failed: {err}") from err

    async def get_devices(self) -> list[MasterbuiltDevice]:
        payload = await self._get("/paired-device")
        devices = parse_paired_devices(payload)
        if not devices:
            _LOGGER.warning("No usable devices in /paired-device response: %s", payload)
        return devices

    async def get_shadow(self, device: MasterbuiltDevice) -> dict[str, Any]:
        """Return the device's reported state (state.reported from the shadow)."""
        payload = await self._get(
            f"/paired-device/{device.mac}/shadows/current?thing_name={device.thing_name}"
        )
        return reported_from_shadow(payload)


def reported_from_shadow(payload: Any) -> dict[str, Any]:
    """Pull state.reported out of a shadow document (REST or MQTT shapes)."""
    if not isinstance(payload, dict):
        return {}
    # shadow/update/documents wraps the document in previous/current
    if "current" in payload and isinstance(payload["current"], dict):
        payload = payload["current"]
    state = payload.get("state")
    if not isinstance(state, dict):
        return {}
    reported = state.get("reported")
    return reported if isinstance(reported, dict) else {}
