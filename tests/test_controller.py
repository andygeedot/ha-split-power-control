"""Closed-loop tests of the controller against the simple plant."""

import pytest

from custom_components.split_power_control.calibration import Calibration, fit_heating_curve
from custom_components.split_power_control.controller import (
    Inputs,
    Profile,
    fan_change_allowed,
    new_state,
    step,
)

from .plant import Plant


def run(plant, prof=None, hours=30, target=lambda m: 21.0, may_stop=True, day=True, blind=lambda m: False):
    prof = prof or Profile()
    state, offset, fan, rows, switches, age, last = new_state(), 0.0, "medium", [], 0, 9, 3
    for m in range(hours * 60):
        power = plant.tick(offset, fan)
        stage = plant.now_stage
        age = age + 1 if stage == last else 0
        last = stage
        state = step(
            Inputs(
                ts=1_000_000 + 60 * m,
                target=target(m),
                room=None if blind(m) else plant.reading,
                power=power,
                stage=stage,
                fan=fan,
                outdoor=plant.outdoor(m),
                enabled=True,
                may_stop=may_stop and plant.outdoor(m) >= 5,
                day=day,
            ),
            state,
            prof,
        )
        offset = state["command"] - target(m)
        if fan_change_allowed(fan, state["fan"], power, stage, age * 60, state["mode"], prof):
            fan, switches = state["fan"], switches + 1
        rows.append((plant.room - target(m), power, state["mode"], offset))
    return rows, switches


def share(rows, band=0.3, skip=360):
    rows = rows[skip:]
    return sum(abs(r[0]) <= band for r in rows) / len(rows)


@pytest.mark.parametrize("outdoor", [-5, 0, 4, 7])
@pytest.mark.parametrize("lag", [0, 2])
def test_holds_room(outdoor, lag):
    rows, switches = run(Plant(outdoor=lambda m: outdoor, lag=lag))
    assert share(rows) > 0.9
    assert switches <= 10


@pytest.mark.parametrize("size", [0.6, 1.0, 2.0])
def test_other_sizes_with_matching_profile(size):
    prof = Profile(
        floor_quiet=108 * size,
        floor_quiet_2=180 * size,
        floor_strong=165 * size,
        slope=19 * size,
        curve_at_4=185 * size,
        curve_mild=11 * size,
        curve_cold=47 * size,
    )
    rows, _ = run(Plant(size=size, outdoor=lambda m: 1.0), prof)
    assert share(rows) > 0.9


@pytest.mark.parametrize("house", [0.7, 1.4])
def test_wrong_heating_curve_is_corrected(house):
    rows, _ = run(Plant(outdoor=lambda m: 2.0, house=house), hours=48)
    assert share(rows, 0.35, skip=24 * 60) > 0.9


def test_reheats_without_much_overshoot():
    rows, _ = run(Plant(outdoor=lambda m: 4.0, room=18.0), hours=24)
    assert max(r[0] for r in rows) < 0.8
    assert abs(rows[-1][0]) < 0.4


def test_defrost_does_not_run_away():
    rows, _ = run(Plant(outdoor=lambda m: 1.0, defrosts=(500, 700, 900)))
    assert max(r[0] for r in rows[360:]) < 0.6


def test_too_warm_stops_only_when_allowed():
    sun = lambda m: 1.6 if 480 < m < 840 else 0.0  # noqa: E731
    rows, _ = run(Plant(outdoor=lambda m: 10.0, gains=sun))
    assert any(r[2] == "stopped" for r in rows)
    rows, _ = run(Plant(outdoor=lambda m: 10.0, gains=sun), may_stop=False)
    assert not any(r[2] == "stopped" for r in rows)
    assert max(r[3] for r in rows) <= 1.11


@pytest.mark.parametrize("house", [0.8, 1.0, 1.2])
@pytest.mark.parametrize("change", [-6, 0, 6])
def test_twelve_hours_without_room_temperature(house, change):
    """Two days to learn, then only the outdoor temperature is known while it changes from 4 °C."""
    begin, end = 48 * 60, 60 * 60
    outdoor = lambda m: 4 + change * min(max(m - begin, 0) / 720, 1)  # noqa: E731
    rows, _ = run(Plant(outdoor=outdoor, house=house), hours=72, blind=lambda m: begin <= m < end)
    assert max(abs(r[0]) for r in rows[begin:end]) < 1.0
    assert all(-1.01 <= r[3] <= 1.11 for r in rows[begin:end])
    assert abs(rows[-1][0]) < 0.4


def test_command_stays_in_safe_range():
    rows, _ = run(Plant(outdoor=lambda m: -8.0, room=17.0), hours=12)
    assert all(-4.01 <= r[3] <= 2.01 for r in rows)


def test_disabled_never_reports_active():
    state = step(
        Inputs(ts=1, target=21, room=21, power=150, stage=3, fan="medium", outdoor=5, enabled=False, may_stop=True),
        new_state(),
        Profile(),
    )
    assert state["active"] is False


def test_fan_is_not_changed_under_load_or_by_hand():
    prof = Profile()
    assert fan_change_allowed("medium", "auto", 200, 3, 400, "quiet", prof)
    assert not fan_change_allowed("medium", "auto", 300, 3, 400, "quiet", prof)
    assert not fan_change_allowed("medium", "auto", 200, 0, 400, "quiet", prof)
    assert not fan_change_allowed("medium", "auto", 200, 3, 100, "quiet", prof)
    assert not fan_change_allowed("high", "auto", 200, 3, 400, "quiet", prof)


@pytest.mark.parametrize("size", [0.7, 1.0, 2.0])
def test_calibration_finds_the_unit(size):
    plant, cal, offset, fan = Plant(size=size, outdoor=lambda m: 6.0), Calibration("auto", "medium"), 0.0, "medium"
    for _ in range(240):
        power = plant.tick(offset, fan)
        offset, fan = cal.tick(power, plant.now_stage, fan, plant.reading, 21.0)
        assert offset <= 1.0
        if not cal.running:
            break
    assert cal.phase == "done", cal.error
    result = cal.result()
    assert result["floor_strong"] == pytest.approx(165 * size, rel=0.06)
    assert result["floor_quiet"] == pytest.approx(108 * size, rel=0.08)
    assert result["slope"] == pytest.approx(20 * size, rel=0.35)


def test_calibration_gives_up_when_nothing_reacts():
    cal = Calibration("auto", "medium")
    for _ in range(200):
        cal.tick(165.0, 3, "medium", 21.0, 21.0)
    assert cal.phase == "failed"
    assert cal.error == "no_reaction"


def test_calibration_stops_when_room_gets_cold():
    cal = Calibration("auto", "medium")
    cal.tick(165.0, 3, "medium", 19.5, 21.0)
    assert cal.error == "room_too_cold"


def test_heating_curve_fit():
    prof = Profile(curve_at_4=300, curve_mild=20, curve_cold=60)
    points = [(t / 4, prof.demand(t / 4)) for t in range(-24, 40) for _ in range(3)]
    result = fit_heating_curve(points, 165)
    assert result["curve_at_4"] == pytest.approx(300, rel=0.05)
    assert result["curve_mild"] == pytest.approx(20, rel=0.1)
    assert result["curve_cold"] == pytest.approx(60, rel=0.1)
    assert fit_heating_curve(points[:10], 165) is None
