"""The integration inside Home Assistant."""

import pytest
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from homeassistant.loader import async_get_integration
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from pytest_homeassistant_custom_component.components.diagnostics import get_diagnostics_for_config_entry

from custom_components.split_power_control.const import DOMAIN, VERSION

from .helpers import CLIMATE, HALL, OUTDOOR, OUTPUT, POWER, ROOM, STAGE, STATUS, SWITCH, FakeUnit, setup, value
from .plant import Plant


@pytest.fixture
def unit(hass, freezer):
    return FakeUnit(hass, freezer)


async def turn(hass, on):
    await hass.services.async_call("switch", "turn_on" if on else "turn_off", {"entity_id": SWITCH}, blocking=True)
    await hass.async_block_till_done()


async def press(hass, name):
    await hass.services.async_call("button", "press", {"entity_id": f"button.ac_{name}"}, blocking=True)
    await hass.async_block_till_done()


def understood(hass):
    """What the unit makes of the output: cutting off and rounding must give the same half degree."""
    sent = value(hass, OUTPUT)
    cut, rounded = int(sent * 2) / 2, round(sent * 2) / 2
    assert cut == rounded
    return cut


async def test_after_setup_it_only_calculates(hass, unit):
    unit.room = 20.8
    await setup(hass, unit)
    assert hass.states.get(SWITCH).state == "off"
    await unit.minutes(10)
    assert hass.states.get(STATUS).state == "monitoring"
    assert understood(hass) == 21.0  # the real room temperature in half degrees
    assert value(hass, "sensor.ac_target_power") > 0
    assert unit.fan_calls == []


async def test_regulates_after_switching_on(hass, unit):
    unit.room = 20.6
    await setup(hass, unit)
    await turn(hass, True)
    await unit.minutes(3)
    assert hass.states.get(STATUS).state == "regulating"
    assert hass.states.get("binary_sensor.ac_controller_active").state == "on"
    assert understood(hass) <= 20.5
    await turn(hass, False)
    assert hass.states.get(STATUS).state == "monitoring"
    assert understood(hass) == 20.5


async def test_output_changes_regularly(hass, unit):
    """ESPHome only hears about changed values and would fall back to the internal sensor."""
    await setup(hass, unit)
    seen = set()
    for _ in range(4):
        await unit.minutes()
        seen.add(hass.states.get(OUTPUT).state)
        assert understood(hass) == 21.0
    assert len(seen) == 2


PROBLEM = "binary_sensor.ac_problem"


def room_issue(hass, entry, key="room_entity"):
    return (DOMAIN, f"room_failed_{key}_{entry.entry_id}") in ir.async_get(hass).issues


async def test_without_room_temperature_it_heats_by_the_outdoor_temperature(hass, unit):
    unit.room = 20.8
    entry = await setup(hass, unit)
    x = entry.runtime_data
    await turn(hass, True)
    await unit.minutes(60)
    unit.fail(ROOM)
    await unit.minutes(10)  # a short dropout is bridged
    assert hass.states.get(STATUS).state == "regulating"
    assert hass.states.get(PROBLEM).state == "off"
    await unit.minutes(8)
    trim = x.state["trim"]
    assert trim > 1
    assert hass.states.get(STATUS).state == "outdoor_only"
    assert hass.states.get(PROBLEM).state == "on"
    assert hass.states.get(PROBLEM).attributes["failed_room_sensors"] == [ROOM]
    assert hass.states.get("binary_sensor.ac_controller_active").state == "on"
    assert hass.states.get("sensor.ac_room_temperature").state == "unknown"
    assert not room_issue(hass, entry)
    for _ in range(11):  # the unit gets a value every minute
        await unit.minutes(60)
        assert 20.0 <= understood(hass) <= 22.0
    assert room_issue(hass, entry)
    assert x.state["trim"] == trim
    assert value(hass, "sensor.ac_target_power") == pytest.approx(x.state["demand"] + trim, abs=0.2)
    unit.outdoor = 0.0  # the heating curve still counts
    await unit.minutes(2)
    assert value(hass, "sensor.ac_target_power") == pytest.approx(337 + trim, abs=0.2)
    # not forever: without any feedback from the room the error would keep growing
    await unit.minutes(60)
    assert hass.states.get(STATUS).state == "no_room"
    assert hass.states.get(OUTPUT).state == STATE_UNAVAILABLE


async def test_room_sensor_comes_back(hass, unit):
    entry = await setup(hass, unit)
    await turn(hass, True)
    await unit.minutes(10)
    unit.fail(ROOM)
    await unit.minutes(60)
    assert hass.states.get(STATUS).state == "outdoor_only"
    assert room_issue(hass, entry)
    unit.silent.clear()
    unit.room = 20.5
    await unit.minutes(1)
    assert hass.states.get(STATUS).state == "regulating"
    assert hass.states.get(PROBLEM).state == "off"
    assert not room_issue(hass, entry)
    assert entry.runtime_data.state["room_avg"] == 20.5  # starts from the new value, not from the old average
    assert understood(hass) <= 20.5


async def test_constant_template_sensor(hass, unit):
    """Template sensors do not report an unchanged value again. After three hours that looks like a failure."""
    unit.room = 20.96
    entry = await setup(hass, unit)
    await turn(hass, True)
    await unit.minutes(3)
    unit.silent.add(ROOM)
    await unit.minutes(175)
    assert hass.states.get(STATUS).state == "regulating"
    assert hass.states.get(PROBLEM).state == "off"
    await unit.minutes(20)
    assert hass.states.get(STATUS).state == "outdoor_only"
    assert hass.states.get(PROBLEM).state == "on"
    assert 20.0 <= understood(hass) <= 22.0
    await unit.minutes(10)
    assert room_issue(hass, entry)
    unit.silent.clear()
    unit.room = 20.9
    await unit.minutes(1)
    assert hass.states.get(STATUS).state == "regulating"
    assert hass.states.get(PROBLEM).state == "off"


@pytest.mark.parametrize("stuck", [False, True])
async def test_second_room_sensor_takes_over_without_a_jump(hass, unit, stuck):
    unit.room, unit.hall = 21.0, 20.6
    entry = await setup(hass, unit, room_2_entity=HALL, room_2_share=20)
    await turn(hass, True)
    await unit.minutes(30)
    room = "sensor.ac_room_temperature"
    assert value(hass, room) == pytest.approx(20.92)
    unit.silent.add(ROOM)
    if not stuck:
        unit.fail(ROOM)
    await unit.minutes(200 if stuck else 20)
    assert hass.states.get(STATUS).state == "regulating"
    assert value(hass, room) == pytest.approx(20.92)
    assert hass.states.get(PROBLEM).state == "on"
    unit.hall = 20.1  # now it follows the second sensor alone
    await unit.minutes(12)
    assert value(hass, room) == pytest.approx(20.42)
    assert room_issue(hass, entry)
    assert not room_issue(hass, entry, "room_2_entity")
    unit.silent.clear()
    await unit.minutes(1)
    assert value(hass, room) == pytest.approx(0.8 * 21.0 + 0.2 * 20.1)
    assert hass.states.get(PROBLEM).state == "off"
    assert not room_issue(hass, entry)


async def test_difference_is_not_learned_from_a_stuck_sensor(hass, unit):
    unit.room, unit.hall = 21.0, 20.6
    entry = await setup(hass, unit, room_2_entity=HALL)
    await unit.minutes(30)
    unit.silent.add(ROOM)
    await unit.minutes(61)
    unit.hall = 19.6
    await unit.minutes(90)
    assert entry.runtime_data.room_gap["value"] == pytest.approx(0.4)


async def test_second_room_sensor_fails(hass, unit):
    unit.room, unit.hall = 21.0, 20.6
    entry = await setup(hass, unit, room_2_entity=HALL, room_2_share=20)
    await turn(hass, True)
    await unit.minutes(30)
    unit.fail(HALL)
    await unit.minutes(30)
    assert hass.states.get(STATUS).state == "regulating"
    assert value(hass, "sensor.ac_room_temperature") == pytest.approx(20.92)
    assert room_issue(hass, entry, "room_2_entity")
    unit.fail(ROOM)
    await unit.minutes(20)
    assert hass.states.get(STATUS).state == "outdoor_only"


async def test_without_room_and_outdoor_temperature_the_unit_is_on_its_own(hass, unit):
    await setup(hass, unit)
    await turn(hass, True)
    await unit.minutes(3)
    unit.fail(ROOM)
    unit.outdoor = -63.5
    await unit.minutes(50)
    assert hass.states.get(STATUS).state == "outdoor_only"
    await unit.minutes(12)
    assert hass.states.get(STATUS).state == "no_room"


async def test_switched_off_it_does_not_heat_by_the_outdoor_temperature(hass, unit):
    await setup(hass, unit)
    await unit.minutes(3)
    unit.fail(ROOM)
    await unit.minutes(20)
    assert hass.states.get(STATUS).state == "no_room"
    assert hass.states.get(OUTPUT).state == STATE_UNAVAILABLE
    with pytest.raises(ServiceValidationError):
        await press(hass, "start_measurement_run")


async def test_failure_survives_a_reload(hass, unit):
    unit.room, unit.hall = 21.0, 20.6
    entry = await setup(hass, unit, room_2_entity=HALL)
    await turn(hass, True)
    await unit.minutes(30)
    unit.fail(ROOM)
    await unit.minutes(20)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await unit.minutes(2)
    assert value(hass, "sensor.ac_room_temperature") == pytest.approx(20.92)  # still knows the difference
    unit.fail(HALL)
    await unit.minutes(20)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await unit.minutes(2)
    assert hass.states.get(STATUS).state == "outdoor_only"


async def test_no_measurement_run_without_room_temperature(hass, unit):
    await setup(hass, unit)
    await turn(hass, True)
    await unit.minutes(3)
    unit.fail(ROOM)
    await unit.minutes(20)
    assert hass.states.get(STATUS).state == "outdoor_only"
    with pytest.raises(ServiceValidationError):
        await press(hass, "start_measurement_run")


async def test_unchanged_values_of_the_unit_are_not_old(hass, unit):
    """The Mitsubishi integration does not write unchanged values again."""
    unit.register()
    await setup(hass, unit)
    await unit.minutes(30, write=False)
    assert hass.states.get(STATUS).state == "monitoring"


async def test_old_plug_reading_is_not_used(hass, unit):
    await setup(hass, unit)
    await unit.minutes(9, write=False)
    assert hass.states.get(STATUS).state == "monitoring"
    await unit.minutes(8, write=False)
    assert hass.states.get(STATUS).state == "no_power"


async def test_implausible_outdoor_temperature(hass, unit):
    await setup(hass, unit)
    unit.outdoor = -63.5
    await unit.minutes(3)
    assert hass.states.get(STATUS).attributes["outdoor"] == 6.0


async def test_no_outdoor_temperature_at_all(hass, unit):
    unit.outdoor = -63.5
    await setup(hass, unit)
    assert hass.states.get(STATUS).state == "no_outdoor"


async def test_not_heating_passes_on_the_room(hass, unit):
    unit.values["hvac"] = "cool"
    unit.room = 24.0
    await setup(hass, unit)
    await turn(hass, True)
    await unit.minutes(2)
    assert hass.states.get(STATUS).state == "not_heating"
    assert understood(hass) == 24.0
    assert hass.states.get("binary_sensor.ac_problem").state == "off"


async def test_fan_is_switched_and_not_repeated_every_minute(hass, unit):
    unit.outdoor, unit.power, unit.room = 12.0, 165.0, 21.2
    await setup(hass, unit)
    await turn(hass, True)
    await unit.minutes(12)
    assert 1 <= len(unit.fan_calls) <= 2
    assert (
        unit.fan_calls[0].data == {"entity_id": CLIMATE, "fan_mode": "auto"} or unit.fan_calls[0].data["fan_mode"] == "auto"
    )


async def test_fan_is_left_alone_if_not_allowed(hass, unit):
    unit.outdoor, unit.power, unit.room = 12.0, 165.0, 21.2
    await setup(hass, unit, switch_fan=False)
    await turn(hass, True)
    await unit.minutes(12)
    assert unit.fan_calls == []


async def test_unit_that_ignores_the_output_is_reported(hass, unit):
    unit.room, unit.values["current"] = 21.0, 24.0
    entry = await setup(hass, unit)
    await turn(hass, True)
    await unit.minutes(20)
    issues = ir.async_get(hass).issues
    assert (DOMAIN, f"not_accepted_{entry.entry_id}") in issues
    assert hass.states.get("binary_sensor.ac_problem").state == "on"
    unit.values["current"] = 21.0
    await unit.minutes(2)
    assert (DOMAIN, f"not_accepted_{entry.entry_id}") not in issues


async def test_power_that_is_always_zero(hass, unit):
    unit.power = 0.0
    entry = await setup(hass, unit)
    await unit.minutes(12)
    assert hass.states.get(STATUS).state == "power_zero"
    assert (DOMAIN, f"power_zero_{entry.entry_id}") in ir.async_get(hass).issues


async def test_missing_entity_is_reported(hass, unit):
    entry = await setup(hass, unit)
    hass.states.async_remove(OUTDOOR)
    await unit.minutes(12, write=False)
    assert (DOMAIN, f"source_missing_outdoor_entity_{entry.entry_id}") in ir.async_get(hass).issues


async def test_state_survives_a_reload(hass, unit):
    unit.room = 20.3
    entry = await setup(hass, unit)
    await turn(hass, True)
    await unit.minutes(5)
    before, command = dict(entry.runtime_data.state), understood(hass)
    assert command != 20.5
    # the sources are gone while Home Assistant starts
    for entity_id in (CLIMATE, POWER, OUTDOOR, STAGE, ROOM):
        hass.states.async_set(entity_id, STATE_UNAVAILABLE)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(SWITCH).state == "on"
    assert entry.runtime_data.state["mode_ts"] == before["mode_ts"]
    # the last command stays, a jump to the real room temperature could stop the unit
    assert understood(hass) == command
    assert hass.states.get("binary_sensor.ac_problem").state == "off"
    await unit.minutes(12, write=False)
    assert hass.states.get(STATUS).state == "no_climate"


@pytest.mark.parametrize(("minutes_down", "blocked"), [(0, True), (3, False)])
async def test_start_during_a_restart_is_no_failed_stop(hass, unit, minutes_down, blocked):
    """The unit started by itself while Home Assistant was down. Later stops must still be possible."""
    unit.outdoor, unit.power, unit.stage, unit.room = 12.0, 12.0, 1, 21.6
    entry = await setup(hass, unit)
    coordinator = entry.runtime_data
    await turn(hass, True)
    coordinator.state |= {"mode": "stopped", "mode_ts": coordinator.state["ts"] - 3600}
    await unit.minutes(2)
    assert coordinator.state["mode"] == "stopped"
    unit.power = 65.0
    unit.freezer.tick(60 * minutes_down)
    await unit.minutes(2)
    assert (coordinator.state["no_stop_ts"] > 0) is blocked


async def test_options_work_without_reload(hass, unit):
    entry = await setup(hass, unit)
    coordinator = entry.runtime_data
    await hass.services.async_call(
        "number", "set_value", {"entity_id": "number.ac_power_needed_at_4_degc", "value": 300}, blocking=True
    )
    await unit.minutes(1)
    assert entry.runtime_data is coordinator
    assert coordinator.profile.curve_at_4 == 300
    assert value(hass, "sensor.ac_demand_from_outdoor_temperature") == pytest.approx(278)
    assert hass.states.get(STATUS).attributes["heating_curve"] == "manual"


async def test_fahrenheit_system(hass, unit):
    hass.config.units = US_CUSTOMARY_SYSTEM
    unit.values["target"], unit.values["current"] = 70, 70  # 21 °C on the unit
    entry = await setup(hass, unit)
    state = hass.states.get(OUTPUT)
    assert state.attributes["unit_of_measurement"] == "°C"
    assert float(state.state) == pytest.approx(21.1, abs=0.02)
    assert entry.runtime_data.data.readings.target == 21.0


async def test_second_room_sensor(hass, unit):
    unit.hall = 18.0
    await setup(hass, unit, room_2_entity=HALL, room_2_share=20)
    assert value(hass, "sensor.ac_room_temperature") == pytest.approx(20.4)


async def test_text_stages_of_esphome(hass, unit):
    unit.stage = "GENTLE"
    await setup(hass, unit)
    assert hass.states.get(STATUS).attributes["stage"] == 2


async def test_stage_is_estimated_without_sensor(hass, unit):
    unit.values["fan"], unit.power = "auto", 110.0
    await setup(hass, unit, stage_entity=None)
    attributes = hass.states.get(STATUS).attributes
    assert (attributes["stage"], attributes["stage_estimated"]) == (1, True)
    unit.power = 12.0
    await unit.minutes(1)
    assert hass.states.get(STATUS).attributes["stage"] == 0


async def test_versions_match(hass):
    assert (await async_get_integration(hass, DOMAIN)).version == VERSION


async def test_diagnostics_contain_no_entity_ids(hass, hass_client, unit):
    entry = await setup(hass, unit)
    await unit.minutes(2)
    text = str(await get_diagnostics_for_config_entry(hass, hass_client, entry))
    assert "monitoring" in text
    for entity_id in (CLIMATE, POWER, OUTDOOR, STAGE, ROOM):
        assert entity_id not in text


async def test_curve_needs_history(hass, unit):
    await setup(hass, unit)
    with pytest.raises(HomeAssistantError):
        await press(hass, "heating_curve_from_history")


async def test_calibration_refuses_bad_conditions(hass, unit):
    unit.room = 19.0
    await setup(hass, unit)
    with pytest.raises(ServiceValidationError):
        await press(hass, "start_measurement_run")


async def test_calibration_can_be_aborted(hass, unit):
    await setup(hass, unit)
    await press(hass, "start_measurement_run")
    await unit.minutes(3)
    assert hass.states.get(STATUS).state == "calibrating"
    await press(hass, "abort_measurement_run")
    assert hass.states.get(STATUS).state == "monitoring"
    assert hass.states.get("sensor.ac_measurement_run").attributes["error"] == "aborted"


async def drive(hass, unit, plant, minutes, until=lambda: False):
    """Closed loop through Home Assistant: the unit sees the output, its values go back into the states."""
    rooms = []
    for _ in range(minutes):
        for call in unit.fan_calls:
            unit.values["fan"] = call.data["fan_mode"]
        unit.fan_calls.clear()
        seen = understood(hass)
        unit.power = round(plant.tick(seen - 21.0, unit.values["fan"]), 1)
        unit.stage, unit.room, unit.values["current"] = plant.now_stage, plant.reading, seen
        unit.outdoor = plant.outdoor(plant.minute)
        await unit.minutes()
        rooms.append(plant.room)
        if until():
            break
    return rooms


async def test_closed_loop(hass, unit):
    await setup(hass, unit)
    await turn(hass, True)
    rooms = await drive(hass, unit, Plant(outdoor=lambda m: 6.0), 720)
    settled = rooms[240:]
    assert sum(abs(r - 21) <= 0.3 for r in settled) / len(settled) > 0.9
    assert hass.states.get("binary_sensor.ac_problem").state == "off"


@pytest.mark.parametrize("size", [1.0, 2.0])
async def test_calibration_run_replaces_the_assumptions(hass, unit, size):
    entry = await setup(hass, unit)
    unit.power = 177 * size
    await unit.minutes(1)
    await press(hass, "start_measurement_run")
    sensor = "sensor.ac_measurement_run"
    await drive(
        hass, unit, Plant(size=size, outdoor=lambda m: 6.0), 260, lambda: hass.states.get(sensor).state in ("done", "failed")
    )
    state = hass.states.get(sensor)
    assert state.state == "done", state.attributes
    assert entry.runtime_data.profile.floor_strong == pytest.approx(165 * size, rel=0.06)
    assert hass.states.get(STATUS).attributes["unit_values"] == "measured"
    assert hass.states.get(STATUS).state == "monitoring"  # the switch is still off
