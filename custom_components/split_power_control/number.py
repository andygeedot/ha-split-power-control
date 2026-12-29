"""The two values worth adjusting by hand."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.number import NumberEntity, NumberEntityDescription, NumberMode
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_SOURCE_CURVE, MANUAL
from .coordinator import SplitPowerConfigEntry, SplitPowerCoordinator
from .entity import SplitPowerEntity


@dataclass(frozen=True, kw_only=True)
class SplitNumberDescription(NumberEntityDescription):
    field: str
    scale: float = 1.0
    is_curve: bool = False


NUMBERS = (
    SplitNumberDescription(
        key="gain", field="gain", scale=100, native_min_value=30, native_max_value=200, native_step=5,
        native_unit_of_measurement=PERCENTAGE,
    ),
    SplitNumberDescription(
        key="curve_at_4", field="curve_at_4", is_curve=True, native_min_value=30, native_max_value=3000, native_step=5,
        native_unit_of_measurement=UnitOfPower.WATT,
    ),
)  # fmt: skip


async def async_setup_entry(
    hass: HomeAssistant, entry: SplitPowerConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities(SplitNumber(entry.runtime_data, description) for description in NUMBERS)


class SplitNumber(SplitPowerEntity, NumberEntity):
    entity_description: SplitNumberDescription
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator: SplitPowerCoordinator, description: SplitNumberDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float:
        return round(getattr(self.coordinator.profile, self.entity_description.field) * self.entity_description.scale)

    async def async_set_native_value(self, value: float) -> None:
        d = self.entity_description
        sources = {CONF_SOURCE_CURVE: MANUAL} if d.is_curve else {}
        self.coordinator.update_profile({d.field: value / d.scale}, **sources)
        self.coordinator.async_update_listeners()
