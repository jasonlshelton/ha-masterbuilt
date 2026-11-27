"""Parser tests that run without Home Assistant installed."""

import importlib.util
import pathlib
import sys
import types

_API = pathlib.Path(__file__).parents[1] / "custom_components" / "masterbuilt" / "api.py"
_spec = importlib.util.spec_from_file_location("masterbuilt_api", _API)
api = importlib.util.module_from_spec(_spec)
# api.py only uses a relative import for constants; provide them.

_const = types.ModuleType("masterbuilt_api_const")
_const.API_BASE = "https://example.invalid/api/v1"
_const.USER_AGENT = "test"
sys.modules["masterbuilt_const_stub"] = _const
_src = _API.read_text().replace("from .const import", "from masterbuilt_const_stub import")
sys.modules["masterbuilt_api"] = api
exec(compile(_src, str(_API), "exec"), api.__dict__)

SHADOW = {
    "state": {
        "reported": {
            "model": "E:S:W710:1:D",
            "mainTemp": 217,
            "heat": {"t2": {"heating": True, "trgt": 275, "max": 275, "min": 100}},
            "probes": {"p1": {"temp": 152, "trgt": 165}},
        }
    },
    "metadata": {},
    "version": 4618,
}


def test_reported_from_rest_shadow():
    r = api.reported_from_shadow(SHADOW)
    assert r["mainTemp"] == 217
    assert r["heat"]["t2"]["trgt"] == 275


def test_reported_from_mqtt_documents():
    doc = {"previous": {"state": {"reported": {"mainTemp": 1}}}, "current": SHADOW}
    assert api.reported_from_shadow(doc)["mainTemp"] == 217


def test_reported_from_garbage():
    assert api.reported_from_shadow(None) == {}
    assert api.reported_from_shadow({"state": "x"}) == {}


def test_parse_devices_named_keys():
    devs = api.parse_paired_devices(
        [{"mac": "A1B2C3D4E5F6", "thing_name": "0123456789abcdef0123456789abcdef", "nickname": "test_smoker"}]
    )
    assert len(devs) == 1
    assert devs[0].mac == "a1b2c3d4e5f6"
    assert devs[0].thing_name == "0123456789abcdef0123456789abcdef"
    assert devs[0].name == "test_smoker"


def test_parse_devices_wrapped_and_unknown_keys():
    devs = api.parse_paired_devices(
        {"data": [{"whatever": {"id": "a1b2c3d4e5f6", "iot": {"t": "0123456789abcdef0123456789abcdef"}}}]}
    )
    assert devs[0].mac == "a1b2c3d4e5f6"
    assert devs[0].thing_name == "0123456789abcdef0123456789abcdef"


def test_parse_devices_skips_incomplete():
    assert api.parse_paired_devices([{"name": "no ids"}]) == []
