"""Number entities: heat zone set temperature (and experimental probe alarms)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import MasterbuiltConfigEntry
from .api import MasterbuiltError
from .entity import MasterbuiltEntity, heat_zones, probe_keys, temp_unit

# Fallback range when the device doesn't report min/max (710 reports 100-275 F)
DEFAULT_MIN_F, DEFAULT_MAX_F = 100, 275
PROBE_MIN_F, PROBE_MAX_F = 0, 250


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MasterbuiltConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[NumberEntity] = []
    for thing in coordinator.devices:
        reported = (coordinator.data or {}).get(thing, {})
        zones = heat_zones(reported)
        entities.extend(
            MasterbuiltSetTemp(coordinator, thing, zone, single=len(zones) <= 1) for zone in zones
        )
        entities.extend(MasterbuiltProbeTarget(coordinator, thing, p) for p in probe_keys(reported))
    async_add_entities(entities)


class MasterbuiltSetTemp(MasterbuiltEntity, NumberEntity):
    """Set temperature for one heat zone.

    Sends {"state":{"desired":{"heat":{"<zone>":{"trgt":N}}}}} to the shadow,
    which is exactly what the Masterbuilt app sends.
    """

    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_mode = NumberMode.BOX
    _attr_native_step = 1

    def __init__(self, coordinator, thing: str, zone: str, single: bool) -> None:
        super().__init__(coordinator, thing, f"set_temp_control_{zone}")
        self._zone = zone
        self._attr_translation_key = "set_temp" if single else "set_temp_zone"
        self._attr_translation_placeholders = {"zone": zone}

    @property
    def _zone_state(self) -> dict[str, Any]:
        return (self.reported.get("heat") or {}).get(self._zone) or {}

    @property
    def native_unit_of_measurement(self) -> str:
        return temp_unit(self.reported)

    @property
    def native_min_value(self) -> float:
        return float(self._zone_state.get("min", DEFAULT_MIN_F))

    @property
    def native_max_value(self) -> float:
        return float(self._zone_state.get("max", DEFAULT_MAX_F))

    @property
    def native_value(self) -> float | None:
        return self._zone_state.get("trgt")

    async def async_set_native_value(self, value: float) -> None:
        try:
            await self.coordinator.async_send_desired(
                self._thing, {"heat": {self._zone: {"trgt": int(round(value))}}}
            )
        except MasterbuiltError as err:
            raise HomeAssistantError(f"Could not set temperature: {err}") from err


class MasterbuiltProbeTarget(MasterbuiltEntity, NumberEntity):
    """Probe alarm target. EXPERIMENTAL: command shape inferred, not captured.

    Disabled by default. Sends {"probes":{"pN":{"trgt":N}}} as a desired
    shadow update; 0 clears the alarm.
    """

    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_mode = NumberMode.BOX
    _attr_native_step = 1
    _attr_native_min_value = PROBE_MIN_F
    _attr_native_max_value = PROBE_MAX_F
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator, thing: str, probe: str) -> None:
        super().__init__(coordinator, thing, f"probe_{probe}_target_control")
        self._probe = probe
        self._attr_translation_key = "probe_target"
        self._attr_translation_placeholders = {"probe": probe.lstrip("p")}

    @property
    def native_unit_of_measurement(self) -> str:
        return temp_unit(self.reported)

    @property
    def native_value(self) -> float | None:
        return ((self.reported.get("probes") or {}).get(self._probe) or {}).get("trgt")

    async def async_set_native_value(self, value: float) -> None:
        try:
            await self.coordinator.async_send_desired(
                self._thing, {"probes": {self._probe: {"trgt": int(round(value))}}}
            )
        except MasterbuiltError as err:
            raise HomeAssistantError(f"Could not set probe target: {err}") from err
