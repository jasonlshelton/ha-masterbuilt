"""MQTT client wiring without a network connection."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.core import HomeAssistant

from custom_components.masterbuilt.mqtt import MasterbuiltMqtt

THING = "0123456789abcdef0123456789abcdef"


async def test_client_setup_and_messages(hass: HomeAssistant) -> None:
    got = []
    mqtt = MasterbuiltMqtt(
        hass,
        endpoint="example-ats.iot.us-east-2.amazonaws.com",
        authorizer="authz",
        get_token=AsyncMock(return_value="tok"),
        thing_names=[THING],
        on_reported=lambda thing, rep: got.append((thing, rep)),
    )
    with patch.object(MasterbuiltMqtt, "_connect", MagicMock()):
        await mqtt.async_start()
    client = mqtt._client
    assert client is not None
    assert client._username == b"tok?x-amz-customauthorizer-name=authz"
    assert client._transport == "websockets"

    # on_connect subscribes and requests the current shadow
    fake = MagicMock()
    mqtt._on_connect(fake, None, None, SimpleNamespace(is_failure=False), None)
    topics = [c.args[0] for c in fake.subscribe.call_args_list]
    assert f"$aws/things/{THING}/shadow/update/documents" in topics
    fake.publish.assert_called_once_with(f"$aws/things/{THING}/shadow/get", "", qos=1)

    # a documents message reaches the callback with current.state.reported
    doc = {"previous": {}, "current": {"state": {"reported": {"mainTemp": 199}}}}
    msg = SimpleNamespace(topic=f"$aws/things/{THING}/shadow/update/documents", payload=json.dumps(doc).encode())
    mqtt._on_message(None, None, msg)
    await hass.async_block_till_done()
    assert got == [(THING, {"mainTemp": 199})]

    # publishing desired state goes to shadow/update
    mqtt.connected = True
    with patch.object(client, "publish", MagicMock(return_value=SimpleNamespace(rc=0))) as pub:
        await mqtt.async_publish_desired(THING, {"heat": {"t2": {"trgt": 225}}})
    pub.assert_called_once_with(
        f"$aws/things/{THING}/shadow/update",
        json.dumps({"state": {"desired": {"heat": {"t2": {"trgt": 225}}}}}),
        qos=1,
    )
    mqtt._stopping = True
    mqtt._client = None
