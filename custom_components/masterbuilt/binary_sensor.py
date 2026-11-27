"""Binary sensors: door, heating, power, cook running."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import MasterbuiltConfigEntry
from .entity import MasterbuiltEntity, heat_zones


@dataclass(frozen=True, kw_only=True)
class MasterbuiltBinaryDescription(BinarySensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], bool | None]


def _flag(key: str) -> Callable[[dict[str, Any]], bool | None]:
    def fn(r: dict[str, Any]) -> bool | None:
        value = r.get(key)
        return None if value is None else bool(value)

    return fn


def _zone_heating(zone: str) -> Callable[[dict[str, Any]], bool | None]:
    def fn(r: dict[str, Any]) -> bool | None:
        value = ((r.get("heat") or {}).get(zone) or {}).get("heating")
        return None if value is None else bool(value)

    return fn


def build_descriptions(reported: dict[str, Any]) -> list[MasterbuiltBinaryDescription]:
    zones = heat_zones(reported)
    descriptions = [
        MasterbuiltBinaryDescription(
            key="door",
            translation_key="door",
            device_class=BinarySensorDeviceClass.DOOR,
            value_fn=_flag("doorOpn"),
        ),
        MasterbuiltBinaryDescription(
            key="power",
            translation_key="power",
            device_class=BinarySensorDeviceClass.POWER,
            value_fn=_flag("pwrOn"),
        ),
        MasterbuiltBinaryDescription(
            key="cook_running",
            translation_key="cook_running",
            device_class=BinarySensorDeviceClass.RUNNING,
            value_fn=_flag("engaged"),
        ),
    ]
    for zone in zones:
        descriptions.append(
            MasterbuiltBinaryDescription(
                key=f"heating_{zone}",
                translation_key="heating" if len(zones) <= 1 else "heating_zone",
                translation_placeholders={"zone": zone},
                device_class=BinarySensorDeviceClass.HEAT,
                value_fn=_zone_heating(zone),
            )
        )
    return descriptions


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MasterbuiltConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[MasterbuiltBinarySensor] = []
    for thing in coordinator.devices:
        reported = (coordinator.data or {}).get(thing, {})
        entities.extend(
            MasterbuiltBinarySensor(coordinator, thing, desc) for desc in build_descriptions(reported)
        )
    async_add_entities(entities)


class MasterbuiltBinarySensor(MasterbuiltEntity, BinarySensorEntity):
    entity_description: MasterbuiltBinaryDescription

    def __init__(self, coordinator, thing: str, description: MasterbuiltBinaryDescription) -> None:
        super().__init__(coordinator, thing, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value_fn(self.reported)
