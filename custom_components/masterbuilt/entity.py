"""Shared entity base for Masterbuilt devices."""

from __future__ import annotations

from typing import Any

from homeassistant.const import UnitOfTemperature
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import MasterbuiltCoordinator

DEFAULT_PROBES = ("p1", "p2", "p3", "p4")


def probe_keys(reported: dict[str, Any]) -> list[str]:
    """Probe ids to create entities for: the usual four plus any extra reported."""
    keys = set(DEFAULT_PROBES) | set((reported.get("probes") or {}).keys())
    return sorted(keys, key=lambda k: (len(k), k))


def heat_zones(reported: dict[str, Any]) -> list[str]:
    """Heat zone ids (the 710 reports a single zone, 't2')."""
    return sorted((reported.get("heat") or {}).keys())


def temp_unit(reported: dict[str, Any]) -> str:
    return UnitOfTemperature.FAHRENHEIT if reported.get("fah", True) else UnitOfTemperature.CELSIUS


def format_mac(mac: str) -> str:
    return ":".join(mac[i : i + 2] for i in range(0, len(mac), 2))


class MasterbuiltEntity(CoordinatorEntity[MasterbuiltCoordinator]):
    """Base entity tied to one paired device (by AWS IoT thing name)."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: MasterbuiltCoordinator, thing: str, key: str) -> None:
        super().__init__(coordinator)
        self._thing = thing
        device = coordinator.devices[thing]
        self._attr_unique_id = f"{device.mac}_{key}"
        reported = self.reported
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device.mac)},
            connections={(CONNECTION_BLUETOOTH, format_mac(device.mac))},
            manufacturer="Masterbuilt",
            model=device.model or reported.get("model"),
            name=device.name,
            sw_version=reported.get("vers"),
        )

    @property
    def reported(self) -> dict[str, Any]:
        return (self.coordinator.data or {}).get(self._thing, {})

    @property
    def available(self) -> bool:
        return super().available and bool(self.reported)
