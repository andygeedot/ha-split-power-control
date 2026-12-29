"""Start values from the questions about unit and house."""

import pytest

from custom_components.split_power_control.assumptions import INSULATION, OTHER_HEATING, start_values, unanswered
from custom_components.split_power_control.controller import Profile

from .plant import Plant
from .test_controller import run, share


def test_nothing_answered_gives_the_reference():
    ref = Profile().as_dict()
    assert start_values() == {k: ref[k] for k in start_values()}


def test_more_need_gives_more_power():
    need = [start_values(3.2, area, ins)["curve_at_4"] for area, ins in ((40, "good"), (80, "average"), (120, "poor"))]
    assert need == sorted(need) and need[0] < 100 < 185 < need[2]
    assert start_values(other_heating="most")["curve_at_4"] < start_values(other_heating="some")["curve_at_4"] < 185


def test_big_unit_in_small_room_is_gentle():
    assert start_values(7.0, 40)["gain"] == 0.5
    assert start_values(7.0, 40)["floor_strong"] > 300


def test_all_answers_stay_in_the_ranges_of_the_options():
    from custom_components.split_power_control.config_flow import VALUES

    for kw in (None, 1, 3.2, 20):
        for area in (None, 10, 80, 500):
            for ins in (None, *INSULATION):
                for other in (None, *OTHER_HEATING):
                    values = start_values(kw, area, ins, other)
                    assert all(VALUES[k][0] <= v <= VALUES[k][1] for k, v in values.items()), values


def test_unanswered():
    assert unanswered({"a": 1, "b": None}, ["a", "b", "c"]) == ["b", "c"]


@pytest.mark.parametrize("house", [0.6, 1.0, 1.6])
@pytest.mark.parametrize("guess", ["good", "average", "poor"])
def test_wrong_guess_is_survivable(house, guess):
    """The home needs something else than the answers suggest: the room must still end up near the target."""
    prof = Profile.from_dict(start_values(3.2, 80, guess))
    rows, _ = run(Plant(outdoor=lambda m: 2.0, house=house), prof, hours=60)
    assert share(rows, 0.4, skip=36 * 60) > 0.85


def test_room_only_instead_of_the_whole_home():
    """Someone enters just the room with the unit, but the unit heats the reference home. Two cold days."""
    prof = Profile.from_dict(start_values(3.2, 35, "good"))
    assert prof.curve_at_4 == Profile().curve_at_4 / 2
    rows, _ = run(Plant(outdoor=lambda m: -3.0), prof, hours=48)
    assert share(rows, 0.4) > 0.95
