"""End-to-end tests against a real Home Assistant core (cloud calls mocked).

Run with pytest-homeassistant-custom-component installed:
    pytest tests/ha
"""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.masterbuilt.api import MasterbuiltAuthError, MasterbuiltDevice
from custom_components.masterbuilt.const import (
    CONF_AUTHORIZER,
    CONF_CLIENT_ID,
    CONF_IOT_ENDPOINT,
    DOMAIN,
)

DEVICE = MasterbuiltDevice(
    mac="a1b2c3d4e5f6", thing_name="0123456789abcdef0123456789abcdef", name="Test Smoker"
)
REPORTED = {
    "model": "E:S:W710:1:D",
    "vers": "3.2.00",
    "fah": True,
    "pwrOn": True,
    "engaged": True,
    "doorOpn": False,
    "mainTemp": 217,
    "heat": {"t2": {"heating": True, "trgt": 275, "max": 275, "min": 100}},
    "errors": [0, 0, 0, 0, 0],
    "RSSI": -59,
    "probes": {"p1": {"temp": 152, "trgt": 165}},
}
USER_INPUT = {
    CONF_USERNAME: "cook@example.com",
    CONF_PASSWORD: "pw",
    CONF_CLIENT_ID: "cid",
    CONF_AUTHORIZER: "authz",
    CONF_IOT_ENDPOINT: "wss://example-ats.iot.us-east-2.amazonaws.com/mqtt",
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
def mock_api():
    with (
        patch("custom_components.masterbuilt.api.MasterbuiltApi.login", AsyncMock(return_value="tok")),
        patch(
            "custom_components.masterbuilt.api.MasterbuiltApi.get_devices",
            AsyncMock(return_value=[DEVICE]),
        ),
        patch(
            "custom_components.masterbuilt.api.MasterbuiltApi.get_shadow",
            AsyncMock(return_value=REPORTED),
        ),
    ):
        yield


async def test_config_flow_creates_entry(hass: HomeAssistant, mock_api) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    with patch("custom_components.masterbuilt.async_setup_entry", AsyncMock(return_value=True)):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_IOT_ENDPOINT] == "example-ats.iot.us-east-2.amazonaws.com"


async def test_config_flow_bad_login(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    with patch(
        "custom_components.masterbuilt.api.MasterbuiltApi.login",
        AsyncMock(side_effect=MasterbuiltAuthError("no")),
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_setup_entities_and_set_temp(hass: HomeAssistant, mock_api) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="cook@example.com",
        data={**USER_INPUT, CONF_IOT_ENDPOINT: "example-ats.iot.us-east-2.amazonaws.com"},
    )
    entry.add_to_hass(hass)
    hass.config.units = US_CUSTOMARY_SYSTEM
    publish = AsyncMock()
    with (
        patch("custom_components.masterbuilt.mqtt.MasterbuiltMqtt.async_start", AsyncMock()),
        patch("custom_components.masterbuilt.mqtt.MasterbuiltMqtt.async_stop", AsyncMock()),
        patch("custom_components.masterbuilt.mqtt.MasterbuiltMqtt.async_publish_desired", publish),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        assert hass.states.get("sensor.test_smoker_cabinet_temperature").state == "217"
        assert hass.states.get("sensor.test_smoker_probe_1").state == "152"
        assert hass.states.get("sensor.test_smoker_probe_2").state == "unknown"
        assert hass.states.get("binary_sensor.test_smoker_door").state == "off"
        assert hass.states.get("binary_sensor.test_smoker_heating").state == "on"
        set_temp = hass.states.get("number.test_smoker_set_temperature")
        assert float(set_temp.state) == 275
        assert set_temp.attributes["min"] == 100
        assert set_temp.attributes["max"] == 275

        await hass.services.async_call(
            "number",
            "set_value",
            {"entity_id": "number.test_smoker_set_temperature", "value": 225},
            blocking=True,
        )
        publish.assert_awaited_once_with(
            "0123456789abcdef0123456789abcdef", {"heat": {"t2": {"trgt": 225}}}
        )

        # MQTT push updates the state without polling
        coordinator = entry.runtime_data
        coordinator.handle_mqtt_reported(
            "0123456789abcdef0123456789abcdef", {**REPORTED, "mainTemp": 230}
        )
        await hass.async_block_till_done()
        assert hass.states.get("sensor.test_smoker_cabinet_temperature").state == "230"

        assert await hass.config_entries.async_unload(entry.entry_id)
