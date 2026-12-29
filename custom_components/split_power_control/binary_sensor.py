"""Is the controller in charge, and does the unit do what it is told?"""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CALIBRATING, MONITORING, NOT_HEATING, REGULATING
from .coordinator import SplitPowerConfigEntry
from .entity import SplitPowerEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: SplitPowerConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([ActiveSensor(entry.runtime_data, "active"), ProblemSensor(entry.runtime_data, "problem")])


class ActiveSensor(SplitPowerEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.RUNNING

    @property
    def is_on(self) -> bool:
        return self.coordinator.data.status in (REGULATING, CALIBRATING)


class ProblemSensor(SplitPowerEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self) -> bool:
        data = self.coordinator.data
        return data.not_accepted or data.status not in (REGULATING, CALIBRATING, MONITORING, NOT_HEATING)

    @property
    def extra_state_attributes(self) -> dict[str, bool | int]:
        return {"not_accepted": self.coordinator.data.not_accepted, "minutes_not_followed": self.coordinator.mismatch}
