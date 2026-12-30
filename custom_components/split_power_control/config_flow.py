"""Setup assistant and options."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components.climate import ATTR_FAN_MODES, ATTR_HVAC_ACTION, HVACAction, HVACMode
from homeassistant.config_entries import ConfigEntry, ConfigEntryState, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import ATTR_TEMPERATURE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector as sel
from homeassistant.helpers.translation import async_get_translations

from . import const as c
from .assumptions import INSULATION, OTHER_HEATING, start_values, unanswered
from .controller import Profile
from .sources import climate_temperature, suggest, to_celsius, to_stage, to_watts

HOUSE = [c.CONF_CAPACITY, c.CONF_AREA, c.CONF_INSULATION, c.CONF_OTHER_HEATING]
# They run through the cloud and cannot pass on a room temperature.
MELCLOUD = ("melcloud", "melcloud_home", "melcloudhome")
OPTIONAL_SOURCES = [c.CONF_STAGE, c.CONF_ROOM_2, c.CONF_NIGHT]
VALUES = {
    "floor_quiet": (30, 2000, "W"),
    "floor_quiet_2": (30, 2000, "W"),
    "floor_strong": (30, 2000, "W"),
    "slope": (3, 200, "W/min"),
    "curve_at_4": (30, 3000, "W"),
    "curve_mild": (0, 300, "W/K"),
    "curve_cold": (0, 600, "W/K"),
    "gain": (0.3, 2.0, None),
    "quiet_extra": (0.0, 0.6, None),
}
UNIT_VALUES = ("floor_quiet", "floor_quiet_2", "floor_strong", "slope")
CURVE_VALUES = ("curve_at_4", "curve_mild", "curve_cold")


def _entity(device_class: str | None = None, domain: str | list[str] = "sensor") -> sel.EntitySelector:
    config: sel.EntitySelectorConfig = {"domain": domain}
    if device_class:
        config["device_class"] = device_class
    return sel.EntitySelector(config)


def _number(low: float, high: float, step: float, unit: str | None = None) -> sel.NumberSelector:
    config: sel.NumberSelectorConfig = {"min": low, "max": high, "step": step, "mode": sel.NumberSelectorMode.BOX}
    if unit:
        config["unit_of_measurement"] = unit
    return sel.NumberSelector(config)


def _choice(options: list[str], key: str | None = None) -> sel.SelectSelector:
    config: sel.SelectSelectorConfig = {"options": options, "mode": sel.SelectSelectorMode.DROPDOWN}
    if key:
        config["translation_key"] = key
    return sel.SelectSelector(config)


def _fan_modes(hass: HomeAssistant, climate: str) -> list[str]:
    state = hass.states.get(climate)
    return list((state.attributes.get(ATTR_FAN_MODES) if state else None) or [])


def _sources_schema(hass: HomeAssistant, climate: str) -> vol.Schema:
    fans = _fan_modes(hass, climate) or ["auto", "medium"]
    return vol.Schema(
        {
            vol.Required(c.CONF_POWER): _entity("power"),
            vol.Required(c.CONF_ROOM): _entity("temperature"),
            vol.Required(c.CONF_OUTDOOR): _entity("temperature"),
            vol.Optional(c.CONF_STAGE): _entity(),
            vol.Optional(c.CONF_ROOM_2): _entity("temperature"),
            vol.Optional(c.CONF_ROOM_2_SHARE, default=c.DEFAULT_SHARE): _number(5, 50, 5, "%"),
            vol.Optional(c.CONF_NIGHT): _entity(domain=["binary_sensor", "input_boolean", "schedule", "switch"]),
            vol.Required(c.CONF_FAN_QUIET, default="auto" if "auto" in fans else fans[0]): _choice(fans),
            vol.Required(c.CONF_FAN_STRONG, default="medium" if "medium" in fans else fans[-1]): _choice(fans),
        }
    )


HOUSE_SCHEMA = vol.Schema(
    {
        vol.Optional(c.CONF_CAPACITY): _number(1, 20, 0.1, "kW"),
        vol.Optional(c.CONF_AREA): _number(10, 500, 1, "m²"),
        vol.Optional(c.CONF_INSULATION): _choice(list(INSULATION), "insulation"),
        vol.Optional(c.CONF_OTHER_HEATING): _choice(list(OTHER_HEATING), "other_heating"),
    }
)
BEHAVIOUR_SCHEMA = vol.Schema(
    {
        vol.Required(c.CONF_SWITCH_FAN, default=True): sel.BooleanSelector(),
        vol.Required(c.CONF_ALLOW_STOP, default=True): sel.BooleanSelector(),
        vol.Required(c.CONF_STOP_ABOVE, default=c.DEFAULT_STOP_ABOVE): _number(-10, 20, 0.5, "°C"),
    }
)
VALUES_SCHEMA = vol.Schema(
    {vol.Required(key): _number(low, high, 0.05 if unit is None else 0.1, unit) for key, (low, high, unit) in VALUES.items()}
)


def _check_sources(data: dict[str, Any]) -> dict[str, str]:
    errors = {}
    if data[c.CONF_FAN_QUIET] == data[c.CONF_FAN_STRONG]:
        errors[c.CONF_FAN_STRONG] = "same_fan"
    if data.get(c.CONF_ROOM_2) == data[c.CONF_ROOM]:
        errors[c.CONF_ROOM_2] = "same_room"
    return errors


def _from_house(answers: dict[str, Any]) -> dict[str, Any]:
    return start_values(*(answers.get(key) for key in HOUSE))


def find_warnings(hass: HomeAssistant, climate: str, data: dict[str, Any]) -> list[str]:
    """Look at the chosen entities once and collect what looks wrong."""
    found = []
    state = hass.states.get(climate)
    heating = state is not None and state.state == HVACMode.HEAT
    if state is None or climate_temperature(hass, state, ATTR_TEMPERATURE) is None:
        found.append("no_target")
    elif not heating:
        found.append("not_heating")
    power = to_watts(hass.states.get(data[c.CONF_POWER]))
    if power is None:
        found.append("no_power")
    elif power < 3 and heating and state and state.attributes.get(ATTR_HVAC_ACTION) == HVACAction.HEATING:
        found.append("power_zero")
    room = to_celsius(hass.states.get(data[c.CONF_ROOM]))
    if room is None or not 0 < room < 45:
        found.append("no_room")
    registry = er.async_get(hass)
    rooms = [registry.async_get(data[key]) for key in (c.CONF_ROOM, c.CONF_ROOM_2) if data.get(key)]
    if any(entry is not None and entry.platform == "template" for entry in rooms):
        found.append("template_room")
    outdoor = to_celsius(hass.states.get(data[c.CONF_OUTDOOR]))
    if outdoor is None or not -40 < outdoor < 50:
        found.append("no_outdoor")
    if not data.get(c.CONF_STAGE):
        found.append("no_stage")
    elif to_stage(hass.states.get(data[c.CONF_STAGE])) is None:
        found.append("bad_stage")
    if not _fan_modes(hass, climate):
        found.append("no_fan")
    for domain in MELCLOUD:
        if any(e.state is ConfigEntryState.LOADED for e in hass.config_entries.async_entries(domain)):
            found.append("melcloud")
            break
    return found


async def _texts(hass: HomeAssistant, keys: list[str], **placeholders: str) -> str:
    """Translated bullet list for a description placeholder."""
    table = await async_get_translations(hass, hass.config.language, "exceptions", [c.DOMAIN])
    lines = []
    for key in keys:
        text = table.get(f"component.{c.DOMAIN}.exceptions.{key}.message", key)
        for name, value in placeholders.items():
            text = text.replace("{" + name + "}", value)
        lines.append(f"- {text}")
    return "\n".join(lines)


class SplitPowerConfigFlow(ConfigFlow, domain=c.DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self.climate = ""
        self.options: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> SplitPowerOptionsFlow:
        return SplitPowerOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Which air conditioner?"""
        errors: dict[str, str] = {}
        entry = er.async_get(self.hass).async_get(user_input[c.CONF_CLIMATE]) if user_input else None
        if entry and entry.platform in MELCLOUD:
            errors[c.CONF_CLIMATE] = "melcloud_climate"
        elif user_input is not None:
            if user_input[c.CONF_CLIMATE] != self.climate:
                self.options = {}  # the sensors belonged to the other unit
            self.climate = user_input[c.CONF_CLIMATE]
            await self.async_set_unique_id(entry.id if entry else self.climate)
            self._abort_if_unique_id_configured()
            self._async_abort_entries_match({c.CONF_CLIMATE: self.climate})
            return await self.async_step_sources()
        schema = vol.Schema({vol.Required(c.CONF_CLIMATE): _entity(domain="climate")})
        if self.climate:
            schema = self.add_suggested_values_to_schema(schema, {c.CONF_CLIMATE: self.climate})
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_sources(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Where do the values come from?"""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _check_sources(user_input)
            if not errors:
                self._keep(user_input, OPTIONAL_SOURCES)
                return await self.async_step_house()
        found = suggest(self.hass, self.climate)
        suggested = (
            user_input
            or self.options
            or {
                key: found[name]
                for key, name in ((c.CONF_POWER, "power"), (c.CONF_OUTDOOR, "outdoor"), (c.CONF_STAGE, "stage"))
                if name in found
            }
        )
        schema = self.add_suggested_values_to_schema(_sources_schema(self.hass, self.climate), suggested)
        return self.async_show_form(step_id="sources", data_schema=schema, errors=errors)

    async def async_step_house(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A few questions about unit and house. Everything may be left empty."""
        if user_input is not None:
            self._keep(user_input, HOUSE)
            self.options[c.CONF_PROFILE] = _from_house(user_input)
            self.options[c.CONF_SOURCE_UNIT] = self.options[c.CONF_SOURCE_CURVE] = c.ASSUMED
            return await self.async_step_check()
        schema = self.add_suggested_values_to_schema(HOUSE_SCHEMA, self.options)
        return self.async_show_form(step_id="house", data_schema=schema)

    def _keep(self, answers: dict[str, Any], may_be_empty: list[str]) -> None:
        """Remember the answers. A field that was emptied on the second pass must not keep its old value."""
        self.options = {k: v for k, v in self.options.items() if k not in may_be_empty} | answers

    async def async_step_check(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show what was found and what is only assumed. From here every step can be opened again."""
        profile = self.options[c.CONF_PROFILE]
        assumed = [f"assumed_{key}" for key in unanswered(self.options, HOUSE)]
        note = "small_need" if profile["curve_at_4"] < profile["floor_quiet"] else "corrects_itself"
        return self.async_show_menu(
            step_id="check",
            menu_options=["finish", "house", "sources", "user"],
            description_placeholders={
                "warnings": await _texts(self.hass, find_warnings(self.hass, self.climate, self.options) or ["all_good"]),
                "assumed": await _texts(self.hass, assumed or ["nothing_assumed"]),
                "note": await _texts(self.hass, [note]),
                "floor": f"{profile['floor_quiet']:.0f}",
                "at_4": f"{profile['curve_at_4']:.0f}",
                "at_minus_5": f"{Profile.from_dict(profile).demand(-5):.0f}",
            },
        )

    async def async_step_finish(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        state = self.hass.states.get(self.climate)
        return self.async_create_entry(
            title=state.name if state else self.climate,
            data={c.CONF_CLIMATE: self.climate},
            options=self.options,
            description="connect",
        )


class SplitPowerOptionsFlow(OptionsFlow):
    """Changes work without a reload, the coordinator reads the options every minute."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="init", menu_options=["sources", "behaviour", "house", "values"])

    def _save(self, changes: dict[str, Any], remove: list[str] | None = None) -> ConfigFlowResult:
        options = {k: v for k, v in self.config_entry.options.items() if k not in (remove or [])}
        return self.async_create_entry(data={**options, **changes})

    async def async_step_sources(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _check_sources(user_input)
            if not errors:
                return self._save(user_input, OPTIONAL_SOURCES)
        schema = _sources_schema(self.hass, self.config_entry.data[c.CONF_CLIMATE])
        schema = self.add_suggested_values_to_schema(schema, user_input or self.config_entry.options)
        return self.async_show_form(step_id="sources", data_schema=schema, errors=errors)

    async def async_step_behaviour(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self._save(user_input)
        schema = self.add_suggested_values_to_schema(BEHAVIOUR_SCHEMA, self.config_entry.options)
        return self.async_show_form(step_id="behaviour", data_schema=schema)

    async def async_step_house(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Estimate again. Measured values of the unit stay."""
        options = self.config_entry.options
        if user_input is not None:
            values = _from_house(user_input)
            if options.get(c.CONF_SOURCE_UNIT) != c.ASSUMED:
                values = {k: v for k, v in values.items() if k not in UNIT_VALUES}
            profile = {**options.get(c.CONF_PROFILE, {}), **values}
            return self._save({**user_input, c.CONF_PROFILE: profile, c.CONF_SOURCE_CURVE: c.ASSUMED}, HOUSE)
        schema = self.add_suggested_values_to_schema(HOUSE_SCHEMA, options)
        return self.async_show_form(step_id="house", data_schema=schema)

    async def async_step_values(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        options = self.config_entry.options
        now = Profile.from_dict(options.get(c.CONF_PROFILE, {})).as_dict()
        errors: dict[str, str] = {}
        if user_input is not None:
            if not user_input["floor_quiet"] <= user_input["floor_quiet_2"]:
                errors["floor_quiet_2"] = "floor_order"
            elif user_input["floor_quiet"] > user_input["floor_strong"]:
                errors["floor_strong"] = "floor_order"
            else:
                changes: dict[str, Any] = {c.CONF_PROFILE: {**options.get(c.CONF_PROFILE, {}), **user_input}}
                if any(user_input[k] != now[k] for k in UNIT_VALUES):
                    changes[c.CONF_SOURCE_UNIT] = c.MANUAL
                if any(user_input[k] != now[k] for k in CURVE_VALUES):
                    changes[c.CONF_SOURCE_CURVE] = c.MANUAL
                return self._save(changes)
        schema = self.add_suggested_values_to_schema(VALUES_SCHEMA, user_input or now)
        return self.async_show_form(step_id="values", data_schema=schema, errors=errors)
