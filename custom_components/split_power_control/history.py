"""Heating curve from the recorder's history."""

from __future__ import annotations

from datetime import datetime, timedelta
from statistics import mean

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.history import state_changes_during_period
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .sources import to_celsius

DAYS = 60
WINDOW = 3  # hours


def _from_statistics(hass: HomeAssistant, entity_id: str, start: datetime, units: dict[str, str]) -> dict[int, float]:
    rows = statistics_during_period(hass, start, None, {entity_id}, "hour", units, {"mean"}).get(entity_id, [])
    return {int(r["start"] // 3600): r["mean"] for r in rows if r.get("mean") is not None}


def _from_states(hass: HomeAssistant, entity_id: str, start: datetime, convert) -> dict[int, float]:
    """Hourly values from the state history. Good enough for slowly changing temperatures."""
    hours: dict[int, list[float]] = {}
    for state in state_changes_during_period(hass, start, None, entity_id).get(entity_id, []):
        value = convert(state)
        if value is not None:
            hours.setdefault(int(state.last_updated.timestamp() // 3600), []).append(value)
    if not hours:
        return {}
    result, last = {}, None
    for hour in range(min(hours), int(dt_util.utcnow().timestamp() // 3600) + 1):
        if hour in hours:
            last = (mean(hours[hour]), hour)
        # sensors only report changes: keep the last value for a few hours
        if last is not None and hour - last[1] <= 6:
            result[hour] = last[0]
    return result


def _points(hass: HomeAssistant, power_id: str, outdoor_id: str) -> list[tuple[float, float]]:
    start = dt_util.utcnow() - timedelta(days=DAYS)
    # Only long-term statistics give a proper mean of the power; the state history alone would be skewed.
    power = _from_statistics(hass, power_id, start, {"power": "W"})
    outdoor = _from_statistics(hass, outdoor_id, start, {"temperature": "°C"})
    if len(outdoor) < 72:
        outdoor = _from_states(hass, outdoor_id, start, to_celsius) | outdoor
    windows: dict[int, list[tuple[float, float]]] = {}
    for hour, watts in power.items():
        if hour in outdoor and -40 < outdoor[hour] < 50:
            windows.setdefault(hour // WINDOW, []).append((outdoor[hour], watts))
    return [(mean(t for t, _ in v), mean(p for _, p in v)) for v in windows.values() if len(v) == WINDOW]


async def async_points(hass: HomeAssistant, power_id: str, outdoor_id: str) -> list[tuple[float, float]]:
    """(outdoor °C, mean W) for every complete three-hour window of the last weeks."""
    return await get_instance(hass).async_add_executor_job(_points, hass, power_id, outdoor_id)
