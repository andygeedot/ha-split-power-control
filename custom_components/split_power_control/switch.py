"""The switch that hands the unit over to the controller. Off after setup."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SplitPowerConfigEntry
from .entity import SplitPowerEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: SplitPowerConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([ControlSwitch(entry.runtime_data, "control")])


class ControlSwitch(SplitPowerEntity, SwitchEntity):
    @property
    def is_on(self) -> bool:
        return self.coordinator.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_enabled(False)
