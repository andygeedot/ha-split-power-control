"""Is the controller in charge, and does the unit do what it is told?"""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CALIBRATING, MONITORING, NOT_HEATING, OUTDOOR_ONLY, REGULATING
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
        return self.coordinator.data.status in (REGULATING, OUTDOOR_ONLY, CALIBRATING)


class ProblemSensor(SplitPowerEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self) -> bool:
        data = self.coordinator.data
        if data.status == NOT_HEATING:
            return data.not_accepted
        return data.not_accepted or bool(data.readings.failed) or data.status not in (REGULATING, CALIBRATING, MONITORING)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        x = self.coordinator
        return {
            "not_accepted": x.data.not_accepted,
            "minutes_not_followed": x.mismatch,
            "failed_room_sensors": [x.option(key) for key in x.data.readings.failed],
        }
