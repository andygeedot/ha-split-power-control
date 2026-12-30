"""A fake air conditioner made of plain states."""

from datetime import timedelta

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed, async_mock_service

from custom_components.split_power_control.const import DOMAIN

CLIMATE = "climate.ac"
POWER = "sensor.ac_power"
OUTDOOR = "sensor.ac_outside_temperature"
STAGE = "sensor.ac_power_mode"
ROOM = "sensor.room"
HALL = "sensor.hall"
OUTPUT = "sensor.ac_reported_temperature"
SWITCH = "switch.ac_control"
STATUS = "sensor.ac_status"
OPTIONS = {
    "power_entity": POWER,
    "outdoor_entity": OUTDOOR,
    "stage_entity": STAGE,
    "room_entity": ROOM,
    "fan_quiet": "auto",
    "fan_strong": "medium",
    "profile": {},
}
FANS = ["auto", "low", "low-medium", "medium", "high", "full"]


class FakeUnit:
    """Writes the states an air conditioner integration would write."""

    def __init__(self, hass: HomeAssistant, freezer) -> None:
        self.hass, self.freezer = hass, freezer
        self.values = {"target": 21.0, "current": 21.0, "fan": "medium", "hvac": "heat", "action": "heating"}
        self.power, self.outdoor, self.stage, self.room = 200.0, 6.0, 3, 21.0
        self.hall: float | None = None
        self.silent: set[str] = set()  # sensors that do not write anything at the moment
        self.fan_calls: list = []

    def register(self) -> None:
        """Put climate and its sensors on one device, like the Mitsubishi integration does."""
        source = MockConfigEntry(domain="mitsubishi")
        source.add_to_hass(self.hass)
        device = dr.async_get(self.hass).async_get_or_create(
            config_entry_id=source.entry_id, identifiers={("mitsubishi", "x")}
        )
        registry = er.async_get(self.hass)
        for domain, object_id, unique, kind in (
            ("climate", "ac", "climate", None),
            ("sensor", "ac_power", "power", "power"),
            ("sensor", "ac_outside_temperature", "outside_temp", "temperature"),
            ("sensor", "ac_inside_temperature", "inside_temp", "temperature"),
            ("sensor", "ac_power_mode", "power_mode", None),
        ):
            registry.async_get_or_create(
                domain, "mitsubishi", unique, suggested_object_id=object_id, device_id=device.id, config_entry=source,
                original_device_class=kind,
            )  # fmt: skip

    def write(self) -> None:
        v, put = self.values, self.hass.states.async_set
        attributes = {
            "temperature": v["target"], "current_temperature": v["current"], "fan_mode": v["fan"],
            "hvac_action": v["action"], "fan_modes": FANS, "friendly_name": "AC",
        }  # fmt: skip
        put(CLIMATE, v["hvac"], attributes)
        put(POWER, str(self.power), {"unit_of_measurement": "W", "device_class": "power"})
        put(OUTDOOR, str(self.outdoor), {"unit_of_measurement": "°C", "device_class": "temperature"})
        put(STAGE, str(self.stage))
        for entity_id, value in ((ROOM, self.room), (HALL, self.hall)):
            if value is not None and entity_id not in self.silent:
                put(entity_id, str(value), {"unit_of_measurement": "°C", "device_class": "temperature"})

    def fail(self, entity_id: str) -> None:
        self.silent.add(entity_id)
        self.hass.states.async_set(entity_id, "unavailable")

    async def minutes(self, count: int = 1, write: bool = True) -> None:
        for _ in range(count):
            self.freezer.tick(timedelta(seconds=61))
            if write:
                self.write()
            async_fire_time_changed(self.hass)
            await self.hass.async_block_till_done(wait_background_tasks=True)


async def setup(hass: HomeAssistant, unit: FakeUnit, **options) -> MockConfigEntry:
    unit.write()
    entry = MockConfigEntry(domain=DOMAIN, title="AC", data={"climate_entity": CLIMATE}, options={**OPTIONS, **options})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    # only now: setting up the integration loads the real climate component and its services
    unit.fan_calls = async_mock_service(hass, "climate", "set_fan_mode")
    return entry


def value(hass: HomeAssistant, entity_id: str) -> float:
    return float(hass.states.get(entity_id).state)
