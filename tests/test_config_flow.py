"""Setup assistant and options."""

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.split_power_control.config_flow import find_warnings
from custom_components.split_power_control.const import DOMAIN

from .helpers import CLIMATE, OUTDOOR, OUTPUT, POWER, ROOM, STAGE, FakeUnit, setup

SOURCES = {
    "power_entity": POWER,
    "room_entity": ROOM,
    "outdoor_entity": OUTDOOR,
    "stage_entity": STAGE,
    "fan_quiet": "auto",
    "fan_strong": "medium",
}


def suggested(result):
    return {str(k): (k.description or {}).get("suggested_value") for k in result["data_schema"].schema}


async def begin(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["step_id"] == "user"
    return await hass.config_entries.flow.async_configure(result["flow_id"], {"climate_entity": CLIMATE})


async def test_whole_setup(hass, freezer):
    unit = FakeUnit(hass, freezer)
    unit.register()
    unit.write()
    result = await begin(hass)
    assert result["step_id"] == "sources"
    found = suggested(result)
    assert (found["power_entity"], found["outdoor_entity"], found["stage_entity"]) == (POWER, OUTDOOR, STAGE)

    configure = hass.config_entries.flow.async_configure
    result = await configure(result["flow_id"], SOURCES)
    assert result["step_id"] == "house"
    result = await configure(result["flow_id"], {"capacity_kw": 6.4, "heated_area": 120, "insulation": "poor"})
    assert result["step_id"] == "check"
    shown = result["description_placeholders"]
    assert shown["warnings"] == "- No problems found."
    assert shown["assumed"] == "- No other heating"
    assert shown["floor"] == "216"  # quietest stage, twice the reference unit
    assert "rough estimates" in shown["note"]

    result = await configure(result["flow_id"], {"next_step_id": "finish"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    options = result["result"].options
    assert options["source_unit"] == options["source_curve"] == "assumed"
    assert options["profile"]["floor_strong"] == 330
    assert hass.states.get("switch.ac_control").state == "off"
    assert hass.states.get(OUTPUT) is not None

    # the same unit cannot be set up twice
    assert (await begin(hass))["reason"] == "already_configured"


async def test_going_back_keeps_the_answers(hass, freezer):
    FakeUnit(hass, freezer).write()
    result = await begin(hass)
    flow = result["flow_id"]
    configure = hass.config_entries.flow.async_configure
    await configure(flow, {**SOURCES, "room_2_entity": OUTDOOR})
    await configure(flow, {"heated_area": 35, "insulation": "good"})

    result = await configure(flow, {"next_step_id": "house"})
    assert suggested(result)["heated_area"] == 35 and suggested(result)["insulation"] == "good"
    result = await configure(flow, {"heated_area": 80})  # insulation emptied
    assert result["description_placeholders"]["at_4"] == "185"

    result = await configure(flow, {"next_step_id": "sources"})
    assert suggested(result)["room_2_entity"] == OUTDOOR
    result = await configure(flow, SOURCES)  # second room sensor emptied
    assert suggested(result)["heated_area"] == 80
    await configure(flow, {"heated_area": 80})

    result = await configure(flow, {"next_step_id": "user"})
    assert suggested(result)["climate_entity"] == CLIMATE
    result = await configure(flow, {"climate_entity": CLIMATE})
    assert suggested(result)["power_entity"] == POWER
    await configure(flow, SOURCES)
    await configure(flow, {"heated_area": 80})
    result = await configure(flow, {"next_step_id": "finish"})
    options = result["result"].options
    assert options["heated_area"] == 80
    assert "insulation" not in options and "room_2_entity" not in options


async def test_small_need_is_explained(hass, freezer):
    FakeUnit(hass, freezer).write()
    result = await begin(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], SOURCES)
    answers = {"capacity_kw": 3.2, "heated_area": 35, "insulation": "good"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], answers)
    assert "count all rooms" in result["description_placeholders"]["note"]


async def test_empty_answers_are_shown_as_assumptions(hass, freezer):
    unit = FakeUnit(hass, freezer)
    unit.power, unit.outdoor, unit.stage = 0.0, -63.5, "?"
    MockConfigEntry(domain="melcloud").add_to_hass(hass)
    unit.write()
    result = await begin(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], SOURCES)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    shown = result["description_placeholders"]
    assert len(shown["assumed"].splitlines()) == 4
    assert "0 W" in shown["warnings"] and "-63.5" in shown["warnings"] and "fan stage" in shown["warnings"]
    assert "MELCloud" not in shown["warnings"]  # not loaded


@pytest.mark.parametrize("domain", ["melcloud", "melcloud_home", "melcloudhome"])
async def test_active_melcloud_is_pointed_out(hass, freezer, domain):
    FakeUnit(hass, freezer).write()
    other = MockConfigEntry(domain=domain, state=ConfigEntryState.LOADED)
    other.add_to_hass(hass)
    assert "melcloud" in find_warnings(hass, CLIMATE, SOURCES)
    other.mock_state(hass, ConfigEntryState.NOT_LOADED)  # nothing to unload at the end of the test


async def test_template_sensor_as_room_sensor_is_pointed_out(hass, freezer):
    FakeUnit(hass, freezer).write()
    assert "template_room" not in find_warnings(hass, CLIMATE, SOURCES)
    entry = er.async_get(hass).async_get_or_create("sensor", "template", "x", suggested_object_id="mean")
    assert "template_room" in find_warnings(hass, CLIMATE, {**SOURCES, "room_2_entity": entry.entity_id})


async def test_climate_of_melcloud_is_refused(hass, freezer):
    entry = er.async_get(hass).async_get_or_create("climate", "melcloudhome", "x", suggested_object_id="ac")
    assert entry.entity_id == CLIMATE
    FakeUnit(hass, freezer).write()
    assert (await begin(hass))["errors"] == {"climate_entity": "melcloud_climate"}


async def test_fan_modes_have_to_differ(hass, freezer):
    FakeUnit(hass, freezer).write()
    result = await begin(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {**SOURCES, "fan_strong": "auto"})
    assert result["errors"] == {"fan_strong": "same_fan"}


async def option_step(hass, entry, step, data):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": step})
    assert result["step_id"] == step
    result = await hass.config_entries.options.async_configure(result["flow_id"], data)
    await hass.async_block_till_done()
    return result


async def test_options(hass, freezer):
    entry = await setup(hass, FakeUnit(hass, freezer), night_entity="input_boolean.night", source_unit="measured")
    coordinator = entry.runtime_data

    await option_step(hass, entry, "sources", {**SOURCES, "fan_strong": "high"})
    assert "night_entity" not in entry.options  # an emptied optional field really goes away
    assert coordinator.profile.fan_strong == "high"

    await option_step(hass, entry, "behaviour", {"switch_fan": True, "allow_stop": False, "stop_above": 7})
    assert not coordinator._may_stop(5.0, 15.0)

    values = coordinator.profile.as_dict() | {"floor_strong": 200.0}
    values = {k: v for k, v in values.items() if not k.startswith("fan")}
    await option_step(hass, entry, "values", values)
    assert (coordinator.profile.floor_strong, entry.options["source_unit"]) == (200, "manual")
    assert "source_curve" not in entry.options

    # estimating again keeps the values of the unit and replaces the curve
    await option_step(hass, entry, "house", {"capacity_kw": 9, "heated_area": 160})
    assert coordinator.profile.floor_strong == 200
    assert coordinator.profile.curve_at_4 == 370

    result = await option_step(hass, entry, "values", values | {"floor_quiet": 500})
    assert result["errors"]
    assert entry.runtime_data is coordinator  # never reloaded
