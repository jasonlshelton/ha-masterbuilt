"""Config flow for Masterbuilt."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import MasterbuiltApi, MasterbuiltAuthError, MasterbuiltError
from .const import CONF_AUTHORIZER, CONF_CLIENT_ID, CONF_IOT_ENDPOINT, DOMAIN

_LOGGER = logging.getLogger(__name__)

APP_SETTINGS = (CONF_CLIENT_ID, CONF_AUTHORIZER, CONF_IOT_ENDPOINT)


def _clean_endpoint(value: str) -> str:
    """Accept a bare host or a wss:// URL; store the bare host."""
    value = value.strip()
    for prefix in ("wss://", "https://"):
        if value.startswith(prefix):
            value = value[len(prefix):]
    return value.split("/", 1)[0]


class MasterbuiltConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def _validate(self, data: dict[str, Any]) -> dict[str, str]:
        api = MasterbuiltApi(
            async_get_clientsession(self.hass),
            data[CONF_USERNAME],
            data[CONF_PASSWORD],
            data[CONF_CLIENT_ID],
        )
        try:
            await api.login()
            devices = await api.get_devices()
        except MasterbuiltAuthError:
            return {"base": "invalid_auth"}
        except MasterbuiltError:
            return {"base": "cannot_connect"}
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Unexpected error validating Masterbuilt login")
            return {"base": "unknown"}
        if not devices:
            return {"base": "no_devices"}
        return {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_IOT_ENDPOINT] = _clean_endpoint(user_input[CONF_IOT_ENDPOINT])
            await self.async_set_unique_id(user_input[CONF_USERNAME].strip().lower())
            self._abort_if_unique_id_configured()
            errors = await self._validate(user_input)
            if not errors:
                return self.async_create_entry(title=user_input[CONF_USERNAME], data=user_input)

        defaults = user_input or {}
        schema = vol.Schema(
            {
                vol.Required(CONF_USERNAME, default=defaults.get(CONF_USERNAME, "")): str,
                vol.Required(CONF_PASSWORD): str,
                vol.Required(CONF_CLIENT_ID, default=defaults.get(CONF_CLIENT_ID, "")): str,
                vol.Required(CONF_AUTHORIZER, default=defaults.get(CONF_AUTHORIZER, "")): str,
                vol.Required(CONF_IOT_ENDPOINT, default=defaults.get(CONF_IOT_ENDPOINT, "")): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, **entry.options, CONF_PASSWORD: user_input[CONF_PASSWORD]}
            errors = await self._validate(data)
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): str}),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return MasterbuiltOptionsFlow()


class MasterbuiltOptionsFlow(OptionsFlow):
    """Update the app values (client-id, authorizer, endpoint) if Masterbuilt rotates them."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            user_input[CONF_IOT_ENDPOINT] = _clean_endpoint(user_input[CONF_IOT_ENDPOINT])
            return self.async_create_entry(data=user_input)

        current = {k: self.config_entry.options.get(k) or self.config_entry.data[k] for k in APP_SETTINGS}
        schema = vol.Schema(
            {vol.Required(k, default=current[k]): str for k in APP_SETTINGS}
        )
        return self.async_show_form(step_id="init", data_schema=schema)
