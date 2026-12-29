"""Start values from a few questions about the unit and the house. Pure Python.

These are rough assumptions, not measurements. The controller was developed on one unit in one home, so
everything is scaled from there. The measurement run and the heating curve from history replace them later,
and the slow trim of the controller corrects what is left.
"""

from __future__ import annotations

from typing import Any

from .controller import REF_QUIET, REF_QUIET_2, REF_SLOPE, REF_STRONG, Profile, clip

REF_CAPACITY = 3.2  # kW, nominal heating capacity of the MSZ-LN25
REF_AREA = 80.0  # m², assumed when the question is left empty
# Heat loss in W/K per m² of heated floor area, ventilation included
INSULATION = {"good": 0.8, "average": 1.25, "poor": 2.2}
# Share of the heat this unit has to deliver
OTHER_HEATING = {"none": 1.0, "some": 0.7, "most": 0.4}
GAINS = 5.0  # W/m² from people, appliances and sun
# People tend to enter the room with the unit, but the heat also leaves through doors and inner walls. A guess that
# is too low costs warmth on cold days, one that is too high is corrected quickly.
LEAST_NEED = 0.5


def heat_need(area: float, insulation: str) -> float:
    """Heat the home needs at 4 °C outside and 21 °C inside, W."""
    return area * max(INSULATION[insulation] * 17 - GAINS, 2.0)


def start_values(
    capacity_kw: float | None = None,
    area: float | None = None,
    insulation: str | None = None,
    other_heating: str | None = None,
) -> dict[str, Any]:
    """Profile values to begin with. Unanswered questions count as the reference home."""
    size = clip((capacity_kw or REF_CAPACITY) / REF_CAPACITY, 0.6, 3.0)
    home = area or REF_AREA
    need = heat_need(home, insulation or "average") / heat_need(REF_AREA, "average")
    need = clip(need * OTHER_HEATING[other_heating or "none"], LEAST_NEED, 4.0)
    ref = Profile()
    return {
        "floor_quiet": round(REF_QUIET * size, 1),
        "floor_quiet_2": round(REF_QUIET_2 * size, 1),
        "floor_strong": round(REF_STRONG * size, 1),
        "slope": round(REF_SLOPE * size, 1),
        "curve_at_4": round(ref.curve_at_4 * need, 1),
        "curve_mild": round(ref.curve_mild * need, 1),
        "curve_cold": round(ref.curve_cold * need, 1),
        # The gain is multiplied by the size of the unit, but what counts is how much the home reacts.
        "gain": round(clip(home / REF_AREA / size, 0.5, 1.5), 2),
    }


def unanswered(answers: dict[str, Any], keys: list[str]) -> list[str]:
    """Which questions were left empty."""
    return [k for k in keys if answers.get(k) in (None, "")]
