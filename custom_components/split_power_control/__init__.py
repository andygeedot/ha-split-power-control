"""Split Power Control: regulates the heating power of a Mitsubishi split unit."""

from __future__ import annotations

from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant

from .coordinator import SplitPowerConfigEntry, SplitPowerCoordinator

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.NUMBER, Platform.SENSOR, Platform.SWITCH]


async def async_setup_entry(hass: HomeAssistant, entry: SplitPowerConfigEntry) -> bool:
    coordinator = SplitPowerCoordinator(hass, entry)
    await coordinator.async_load()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    async def save(_: Event) -> None:
        await coordinator.async_save()

    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, save))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SplitPowerConfigEntry) -> bool:
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_save()
        entry.runtime_data.clear_issues()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: SplitPowerConfigEntry) -> None:
    await SplitPowerCoordinator(hass, entry).store.async_remove()
