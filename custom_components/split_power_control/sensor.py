"""The temperature for the unit, and what the controller is thinking."""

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
from homeassistant.const import EntityCategory, UnitOfPower, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .calibration import DONE, FAILED, ORDER
from .const import ASSUMED, CONF_SOURCE_CURVE, CONF_SOURCE_UNIT, STATUS
from .controller import QUIET, STOPPED, STRONG
from .coordinator import SplitPowerConfigEntry, SplitPowerCoordinator
from .entity import SplitPowerEntity

IDLE = "idle"


@dataclass(frozen=True, kw_only=True)
class SplitSensorDescription(SensorEntityDescription):
    value: Callable[[SplitPowerCoordinator], Any]
    attributes: Callable[[SplitPowerCoordinator], dict[str, Any]] | None = None


def _calibration(x: SplitPowerCoordinator) -> str:
    if x.calibration is not None:
        return x.calibration.phase
    if not x.last_calibration:
        return IDLE
    return FAILED if x.last_calibration.get("error") else DONE


def _calibration_attributes(x: SplitPowerCoordinator) -> dict[str, Any]:
    result: dict[str, Any] = dict(x.last_calibration)
    if x.calibration is not None and x.calibration.running:
        result = {"progress": x.calibration.progress, "minutes": x.calibration.total, **x.calibration.found}
    return result


def _status_attributes(x: SplitPowerCoordinator) -> dict[str, Any]:
    r, s = x.data.readings, x.state
    return {
        "power": r.power,
        "outdoor": r.outdoor,
        "stage": r.stage,
        "stage_estimated": r.stage_estimated,
        "fan": r.fan,
        "wanted_fan": s.get("fan"),
        "command": s.get("command"),
        "trim": s["trim"],
        "day": r.day,
        "unit_values": x.option(CONF_SOURCE_UNIT, ASSUMED),
        "heating_curve": x.option(CONF_SOURCE_CURVE, ASSUMED),
    }


TEMPERATURE = {
    "device_class": SensorDeviceClass.TEMPERATURE,
    "state_class": SensorStateClass.MEASUREMENT,
    "native_unit_of_measurement": UnitOfTemperature.CELSIUS,
}
POWER = {
    "device_class": SensorDeviceClass.POWER,
    "state_class": SensorStateClass.MEASUREMENT,
    "native_unit_of_measurement": UnitOfPower.WATT,
    "suggested_display_precision": 0,
}

SENSORS = (
    # Always in °C, also on systems set to °F: the climate integrations take the bare number.
    SplitSensorDescription(
        key="reported_temperature", **TEMPERATURE, suggested_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1, value=lambda x: x.data.reported,
    ),
    SplitSensorDescription(
        key="room_temperature", **TEMPERATURE, suggested_display_precision=1,
        value=lambda x: None if x.data.readings.room is None else round(x.data.readings.room, 2),
    ),
    SplitSensorDescription(key="target_power", **POWER, value=lambda x: x.state.get("target_power")),
    SplitSensorDescription(
        key="demand", **POWER, entity_category=EntityCategory.DIAGNOSTIC, value=lambda x: x.state.get("demand")
    ),
    SplitSensorDescription(
        key="mode", device_class=SensorDeviceClass.ENUM, options=[STOPPED, QUIET, STRONG],
        value=lambda x: x.state["mode"] or None,
    ),
    SplitSensorDescription(
        key="status", device_class=SensorDeviceClass.ENUM, options=STATUS, value=lambda x: x.data.status,
        attributes=_status_attributes,
    ),
    SplitSensorDescription(
        key="calibration", device_class=SensorDeviceClass.ENUM, options=[IDLE, *ORDER, DONE, FAILED],
        entity_category=EntityCategory.DIAGNOSTIC, value=_calibration, attributes=_calibration_attributes,
    ),
)  # fmt: skip


async def async_setup_entry(
    hass: HomeAssistant, entry: SplitPowerConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities(SplitSensor(entry.runtime_data, description) for description in SENSORS)


class SplitSensor(SplitPowerEntity, SensorEntity):
    entity_description: SplitSensorDescription

    def __init__(self, coordinator: SplitPowerCoordinator, description: SplitSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        # If the controller has nothing to say, the output has to go away, so the unit uses its own sensor.
        return super().available and (
            self.entity_description.key != "reported_temperature" or self.coordinator.data.reported is not None
        )

    @property
    def native_value(self) -> Any:
        return self.entity_description.value(self.coordinator)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        get = self.entity_description.attributes
        return get(self.coordinator) if get else None
