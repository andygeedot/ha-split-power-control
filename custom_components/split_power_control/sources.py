"""Read the source entities in the units the controller works in."""

from __future__ import annotations

import math

from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, UnitOfPower, UnitOfTemperature
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.util.unit_conversion import PowerConverter, TemperatureConverter

# Text values of the ESPHome CN105 component, in the order of the unit's own numbers
STAGES = {"idle": 0, "low": 1, "gentle": 2, "medium": 3, "moderate": 4, "high": 5, "diffuse": 6}


def number(state: State | None) -> float | None:
    if state is None:
        return None
    try:
        value = float(state.state)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def to_watts(state: State | None) -> float | None:
    value = number(state)
    if value is None or state is None:
        return None
    unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT, UnitOfPower.WATT)
    if unit not in PowerConverter.VALID_UNITS:
        return None
    return PowerConverter.convert(value, unit, UnitOfPower.WATT)


def to_celsius(state: State | None) -> float | None:
    value = number(state)
    if value is None or state is None:
        return None
    unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT, UnitOfTemperature.CELSIUS)
    if unit not in TemperatureConverter.VALID_UNITS:
        return None
    return TemperatureConverter.convert(value, unit, UnitOfTemperature.CELSIUS)


def climate_temperature(hass: HomeAssistant, state: State, attribute: str) -> float | None:
    """Temperature attribute of a climate entity in °C. They follow the unit system of Home Assistant."""
    value = state.attributes.get(attribute)
    if not isinstance(value, (int, float)):
        return None
    return TemperatureConverter.convert(float(value), hass.config.units.temperature_unit, UnitOfTemperature.CELSIUS)


def to_stage(state: State | None) -> int | None:
    """Fan stage that is really running: 0 = idle or defrosting, 1 to 5."""
    if state is None:
        return None
    if (value := number(state)) is not None:
        return int(value)
    return STAGES.get(state.state.lower())


def same_device(hass: HomeAssistant, one: str, other: str) -> bool:
    registry = er.async_get(hass)
    a, b = registry.async_get(one), registry.async_get(other)
    return bool(a and b and a.device_id and a.device_id == b.device_id)


def suggest(hass: HomeAssistant, climate: str) -> dict[str, str]:
    """Find power, outdoor temperature and running fan stage on the climate entity's own device."""
    registry = er.async_get(hass)
    entry = registry.async_get(climate)
    found: dict[str, str] = {}
    if entry is None or entry.device_id is None:
        return found
    for item in er.async_entries_for_device(registry, entry.device_id):
        if item.domain != "sensor":
            continue
        text = f"{item.entity_id} {item.unique_id} {item.original_name or ''}".lower()
        kind = item.device_class or item.original_device_class
        if kind == "power":
            found.setdefault("power", item.entity_id)
        elif kind == "temperature" and any(w in text for w in ("outside", "outdoor", "außen", "aussen")):
            found.setdefault("outdoor", item.entity_id)
        elif kind is None and "sub_mode" not in text and any(w in text for w in ("power_mode", "power mode", "stage")):
            found.setdefault("stage", item.entity_id)
    return found
