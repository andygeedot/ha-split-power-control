"""Buttons for the measurement run and for learning the heating curve."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SplitPowerConfigEntry, SplitPowerCoordinator
from .entity import SplitPowerEntity


@dataclass(frozen=True, kw_only=True)
class SplitButtonDescription(ButtonEntityDescription):
    press: Callable[[SplitPowerCoordinator], Awaitable[None]]


BUTTONS = (
    SplitButtonDescription(key="start_calibration", press=lambda x: x.async_start_calibration()),
    SplitButtonDescription(key="abort_calibration", press=lambda x: x.async_abort_calibration()),
    SplitButtonDescription(key="learn_curve", press=lambda x: x.async_learn_curve()),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: SplitPowerConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities(SplitButton(entry.runtime_data, description) for description in BUTTONS)


class SplitButton(SplitPowerEntity, ButtonEntity):
    entity_description: SplitButtonDescription
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: SplitPowerCoordinator, description: SplitButtonDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    async def async_press(self) -> None:
        await self.entity_description.press(self.coordinator)
