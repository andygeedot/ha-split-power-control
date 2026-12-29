"""Diagnostics without names: entity ids are replaced by the integration they come from."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from . import const as c
from .coordinator import SplitPowerConfigEntry

ENTITIES = (c.CONF_POWER, c.CONF_OUTDOOR, c.CONF_STAGE, c.CONF_ROOM, c.CONF_ROOM_2, c.CONF_NIGHT)


def _source(hass: HomeAssistant, entity_id: str | None) -> dict[str, Any] | None:
    if not entity_id:
        return None
    entry, state = er.async_get(hass).async_get(entity_id), hass.states.get(entity_id)
    return {
        "integration": entry.platform if entry else None,
        "state": state.state if state else None,
        "unit": state.attributes.get("unit_of_measurement") if state else None,
    }


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: SplitPowerConfigEntry) -> dict[str, Any]:
    x = entry.runtime_data
    return {
        "version": c.VERSION,
        "climate": _source(hass, x.climate),
        "sources": {key: _source(hass, x.option(key)) for key in ENTITIES},
        "options": {k: v for k, v in entry.options.items() if k not in ENTITIES},
        "enabled": x.enabled,
        "status": x.data.status,
        "not_accepted": x.data.not_accepted,
        "state": x.state,
        "last_calibration": x.last_calibration,
        "log": list(x.log),
    }
