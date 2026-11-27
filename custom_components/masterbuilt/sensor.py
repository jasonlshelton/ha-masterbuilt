"""Sensors: cabinet temp, set temp, probe temps and targets, diagnostics."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import SIGNAL_STRENGTH_DECIBELS_MILLIWATT, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import MasterbuiltConfigEntry
from .entity import MasterbuiltEntity, probe_keys, temp_unit

# Probe readings at or above this are treated as "no probe" placeholders.
PROBE_INVALID_MIN = 1000


@dataclass(frozen=True, kw_only=True)
class MasterbuiltSensorDescription(SensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], Any]
    is_temperature: bool = False


def _probe_temp(probe: str) -> Callable[[dict[str, Any]], Any]:
    def fn(r: dict[str, Any]) -> Any:
        value = ((r.get("probes") or {}).get(probe) or {}).get("temp")
        if value is None or not isinstance(value, (int, float)) or value >= PROBE_INVALID_MIN:
            return None
        return value

    return fn




def _errors(r: dict[str, Any]) -> Any:
    errs = r.get("errors")
    if not isinstance(errs, list):
        return None
    return ",".join(str(e) for e in errs if e) or "none"


def build_descriptions(reported: dict[str, Any]) -> list[MasterbuiltSensorDescription]:
    descriptions: list[MasterbuiltSensorDescription] = [
        MasterbuiltSensorDescription(
            key="cabinet_temp",
            translation_key="cabinet_temp",
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            value_fn=lambda r: r.get("mainTemp"),
            is_temperature=True,
        ),
        MasterbuiltSensorDescription(
            key="wifi_signal",
            translation_key="wifi_signal",
            device_class=SensorDeviceClass.SIGNAL_STRENGTH,
            native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
            state_class=SensorStateClass.MEASUREMENT,
            entity_category=EntityCategory.DIAGNOSTIC,
            entity_registry_enabled_default=False,
            value_fn=lambda r: r.get("RSSI"),
        ),
        MasterbuiltSensorDescription(
            key="errors",
            translation_key="errors",
            entity_category=EntityCategory.DIAGNOSTIC,
            value_fn=_errors,
        ),
    ]
    # Set temperature and probe targets are exposed as number entities
    # (number.py), which show the current value too, so no duplicate sensors.
    for probe in probe_keys(reported):
        descriptions.append(
            MasterbuiltSensorDescription(
                key=f"probe_{probe}",
                translation_key="probe_temp",
                translation_placeholders={"probe": probe.lstrip("p")},
                device_class=SensorDeviceClass.TEMPERATURE,
                state_class=SensorStateClass.MEASUREMENT,
                value_fn=_probe_temp(probe),
                is_temperature=True,
            )
        )
    return descriptions


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MasterbuiltConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[MasterbuiltSensor] = []
    for thing in coordinator.devices:
        reported = (coordinator.data or {}).get(thing, {})
        entities.extend(
            MasterbuiltSensor(coordinator, thing, desc) for desc in build_descriptions(reported)
        )
    async_add_entities(entities)


class MasterbuiltSensor(MasterbuiltEntity, SensorEntity):
    entity_description: MasterbuiltSensorDescription

    def __init__(self, coordinator, thing: str, description: MasterbuiltSensorDescription) -> None:
        super().__init__(coordinator, thing, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.reported)

    @property
    def native_unit_of_measurement(self) -> str | None:
        if self.entity_description.is_temperature:
            return temp_unit(self.reported)
        return self.entity_description.native_unit_of_measurement
