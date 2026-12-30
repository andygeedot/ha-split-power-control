"""Cascade controller for Mitsubishi split units. Pure Python, no Home Assistant imports.

Outer loop (slow): room temperature -> target power in watts.
Inner loop (fast): measured power -> the room temperature the unit is told, in 0.5 K steps.

One call of `step` per minute. The state is a plain dict so it can be stored as JSON.
Why it is built this way is explained in docs/how-it-works.md.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import Any

STOPPED = "stopped"
QUIET = "quiet"
STRONG = "strong"

# Unit the controller was developed on (MSZ-LN25), all other values are derived from these.
REF_QUIET = 108.0
REF_QUIET_2 = 180.0
REF_STRONG = 165.0
REF_SLOPE = 19.0


def clip(x: float, lo: float, hi: float) -> float:
    return min(max(x, lo), hi)


@dataclass(frozen=True)
class Profile:
    """What differs from unit to unit and from house to house."""

    # lowest continuous power, W: quiet fan at stage 1, quiet fan at stage 2, strong fan
    floor_quiet: float = REF_QUIET
    floor_quiet_2: float = REF_QUIET_2
    floor_strong: float = REF_STRONG
    # how fast the power reacts, W/min per K of reported deviation
    slope: float = REF_SLOPE
    # heating curve: electrical power needed at 4 °C, W/K above and below 3 °C
    curve_at_4: float = 185.0
    curve_mild: float = 11.0
    curve_cold: float = 47.0
    # 1.0 = 350 W per K near the target
    gain: float = 1.0
    # extra power the quiet fan needs for the same heat in the room
    quiet_extra: float = 0.3
    fan_quiet: str = "auto"
    fan_strong: str = "medium"

    @property
    def size(self) -> float:
        """Size of the unit compared with the one the constants were measured on."""
        return self.floor_strong / REF_STRONG

    def demand(self, outdoor: float) -> float:
        """Heating curve: power the house needs at this outdoor temperature."""
        if outdoor >= 3:
            watts = self.curve_at_4 - self.curve_mild * (outdoor - 4)
        else:
            watts = self.curve_at_4 + self.curve_mild + self.curve_cold * (3 - outdoor)
        return clip(watts, 60 * self.size, 1000 * self.size)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Profile:
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known and v is not None})

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Inputs:
    """Everything the controller sees in one minute."""

    ts: int
    target: float
    room: float | None  # None: heat by the outdoor temperature alone
    power: float
    stage: int
    fan: str
    outdoor: float
    enabled: bool
    may_stop: bool
    day: bool = True
    may_switch_fan: bool = True
    reason: str = ""


def new_state() -> dict[str, Any]:
    return {
        "room_avg": None, "power_avg": None, "trim": 0.0, "bias": -0.25, "carry": 0.0, "ramp": None,
        "mode": "", "mode_ts": 0, "kick_ts": 0, "defrost_ts": 0, "strain_ts": 0, "no_stop_ts": 0,
        "boosting": False, "active": False, "ts": 0, "active_ts": 0, "quiet_ts": 0,
    }  # fmt: skip


def step(inp: Inputs, old: dict[str, Any], prof: Profile) -> dict[str, Any]:
    """Run one minute. Returns the new state including `command`, `target_power` and `fan`."""
    s = {**new_state(), **old}
    t = inp.ts
    size = prof.size
    quiet_fan = inp.fan == prof.fan_quiet
    strong_fan = inp.fan == prof.fan_strong

    # --- averages; start again after a gap of more than 10 minutes -----------------------------
    gap = t - s["ts"] > 600
    power_avg = inp.power if gap or s["power_avg"] is None else s["power_avg"] + (inp.power - s["power_avg"]) / 2.5
    blind = inp.room is None
    if inp.room is None:
        # Act as if the room were right: the heating curve and what the trim has learned so far remain.
        room_avg, err, err_now, trend = None, 0.0, 0.0, 0.0
    else:
        room_avg = inp.room if gap or s["room_avg"] is None else s["room_avg"] + (inp.room - s["room_avg"]) / 15
        err = inp.target - room_avg
        err_now = inp.target - inp.room
        trend = inp.room - room_avg

    active = inp.enabled and inp.reason == ""
    restart = active and t - s["active_ts"] > 900
    active_ts = t if active else s["active_ts"]

    # --- outer loop: room -> target power ------------------------------------------------------
    kp = 350.0 * prof.gain * size
    kp_far = 500.0 * prof.gain * size
    limit = 2200.0 * size
    demand = prof.demand(inp.outdoor)
    boost = 1500.0 * prof.gain * size * max(err - 0.2 - 1.2 * trend, 0.0)
    boosting = boost > 0
    prop = kp * err + (kp_far - kp) * (err - clip(err, -0.2, 0.2))
    raw = demand + prop - 250.0 * prof.gain * size * trend + s["trim"] + boost
    need = clip(raw, 0.0, limit)
    stop_need = raw - prop + kp_far * err

    # Right after switching to the quiet fan, "too cold" would keep the fan fast. Avoid that for
    # up to 10 minutes, unless the room really is cold.
    quiet_ts = t if not quiet_fan else s["quiet_ts"]
    settling = (
        quiet_fan and s["mode"] == QUIET and inp.stage == 3
        and t - quiet_ts <= 600 and err_now < 0.3 and not boosting
    )  # fmt: skip
    # The quiet fan brings less heat into the room for the same power.
    factor = 1.0
    if quiet_fan and s["mode"] != STOPPED and not settling:
        factor = 1 + prof.quiet_extra * clip((450 * size - need) / (200 * size), 0, 1)
    target_power = need * factor
    if inp.may_switch_fan and quiet_fan and s["mode"] != STOPPED:
        target_power = min(target_power, 320.0 * size)

    # --- defrost and restart: hold still for 5 minutes -----------------------------------------
    mode = s["mode"]
    since = t - s["mode_ts"]
    running = mode != STOPPED
    low_stage = inp.stage == 0 or (strong_fan and inp.stage == 1)
    defrost_ts = t if running and low_stage else s["defrost_ts"]
    holding = t - defrost_ts < 300
    strained = running and (
        power_avg > 500 * size
        or (inp.stage == 0 and since >= 180)
        or (mode == STRONG and strong_fan and inp.stage == 1 and since >= 600)
    )
    strain_ts = t if strained else s["strain_ts"]
    off_power = max(40.0, 0.35 * prof.floor_quiet)
    stop_failed = active and mode == STOPPED and s["active"] and since >= 900 and inp.power > off_power
    no_stop_ts = t + 21600 if stop_failed else s["no_stop_ts"]
    may_stop = (
        inp.may_stop and t >= no_stop_ts
        and (mode == STOPPED or t - strain_ts >= 10800 or err_now <= -0.8)
    )  # fmt: skip

    # --- operating mode: throttle first, stop only when the room still gets too warm -----------
    up = (265.0 if inp.day else 215.0) * size
    down = (200.0 if inp.day else 150.0) * size
    wish = STRONG if need >= (up if mode == QUIET else down) else QUIET
    too_warm = may_stop and stop_need <= 20 * size and err_now <= -0.45
    if mode == "" or restart:
        new = STOPPED if too_warm and err_now <= -0.5 else wish
    elif mode == STOPPED:
        if may_stop and err_now < -0.2 and stop_need < 40 * size:
            new = STOPPED
        else:
            new = STRONG if wish == STRONG and err_now >= 0.3 else QUIET
    elif mode == STRONG:
        leave = wish == QUIET and (since >= 1800 or (since >= 600 and err_now <= -0.3))
        new = QUIET if leave else STRONG
    elif (too_warm and since >= 2700) or (may_stop and err_now <= -0.55 and since >= 1200):
        new = STOPPED
    else:
        enter = wish == STRONG and ((since >= 1800 and (err >= 0.1 or blind)) or err_now >= 0.3)
        new = STRONG if enter else QUIET
    changed = new != mode
    mode_ts = t if changed else s["mode_ts"]
    kick_ts = 0 if changed else s["kick_ts"]

    # --- slow trim (integral), frozen at the limits --------------------------------------------
    floor_now = prof.floor_quiet if quiet_fan else prof.floor_strong - 15 * size
    at_floor = err < 0 and target_power < floor_now
    trim = s["trim"]
    if (
        active and not blind and not holding and 0 < raw < limit and abs(err) < 0.6
        and not (new == STOPPED and err < 0) and not at_floor
    ):  # fmt: skip
        trim = clip(trim + kp * err / 240.0, -200 * size, 200 * size)

    # --- inner loop: power -> reported temperature ---------------------------------------------
    bias, carry = s["bias"], s["carry"]
    calm_1 = prof.floor_quiet + 17 * size
    led_1 = (
        new == QUIET and quiet_fan and inp.stage == 1
        and target_power >= prof.floor_quiet + 7 * size
        and power_avg <= max(calm_1, target_power + 25 * size)
    )  # fmt: skip
    led_2 = new == QUIET and quiet_fan and inp.stage >= 2 and target_power >= prof.floor_quiet_2 - 15 * size
    led = new == STRONG or (new == QUIET and not quiet_fan) or led_1 or led_2
    if led_1:
        lowest = prof.floor_quiet
    elif led_2:
        lowest = prof.floor_quiet_2
    else:
        lowest = prof.floor_strong - 15 * size
    goal = max(target_power, lowest)
    speed = prof.slope / REF_SLOPE
    delta = 0.0
    if led and active and s["ramp"] is not None and not holding:
        start = clip(s["ramp"], power_avg - 40 * size, power_avg + 40 * size)
        slowest = -15.0 if power_avg - goal > 100 * size else -4.0
        ramp = start + clip(goal - start, slowest * speed, 5.0 * speed)
        delta = ramp - start
    else:
        ramp = max(power_avg, lowest)

    if led:
        gap = 0.0 if holding else ramp - power_avg
        band = 6 * size
        gap_out = 0.0 if abs(gap) < band else (gap - band if gap > 0 else gap + band)
        calm_from = prof.floor_quiet + 7 * size if led_1 else prof.floor_strong - 5 * size
        if active and not holding and abs(gap) < 25 * size and abs(delta) < speed and power_avg > calm_from:
            bias = clip(bias - 0.0006 / size * gap, -0.4, -0.1)
        if led_1:
            bias = min(bias, -0.22)
        x = clip(
            bias - (gap_out / 8 + delta) / prof.slope,
            -1.0 if target_power - power_avg > 80 * size and not holding else -0.5,
            1.0 if power_avg - goal > 150 * size and not holding else 0.5,
        )
        carry = clip(carry + x, -0.75, 0.75)
        offset = clip(int((carry * 2 + 0.5) // 1) / 2, -1.0, 1.0)
        carry -= offset
        # approach: keep saying "too cold" until close to the goal, only then start pulsing
        if active and not holding and offset > -0.5 and goal - power_avg > band:
            offset, carry = -0.5, 0.0
        # heating up: as long as a lot of power is missing, show the real deviation
        if boosting and inp.stage != 0 and target_power - power_avg > 150 * size:
            offset, carry = -clip(int(err_now * 2 + 0.5) / 2, 1.0, 4.0), 0.0
        # after a defrost come back gently: never "too cold", brake at once
        if holding and err_now < 0.3:
            offset, carry = 0.0, 0.0
            if inp.stage != 0:
                if inp.power > goal + 100 * size:
                    offset = 1.0
                elif inp.power > goal + 40 * size:
                    offset = 0.5
    elif new == QUIET:
        # The quiet fan gets stuck on stage 2 until the unit sees +1.0 K.
        if (
            quiet_fan and inp.stage == 2 and inp.power < prof.floor_quiet_2 + 80 * size
            and target_power < prof.floor_quiet_2 - 15 * size and t - kick_ts >= 1200
        ):  # fmt: skip
            kick_ts = t
        kick = (inp.stage == 2 and t - kick_ts < 720) or (
            quiet_fan and inp.stage == 1
            and power_avg > max(calm_1, target_power + 25 * size) and t - kick_ts < 1200
        )  # fmt: skip
        if kick or power_avg > 400 * size:
            offset = 1.0
        elif (quiet_fan and power_avg > calm_1) or power_avg > prof.floor_quiet_2 + 80 * size:
            offset = 0.5
        else:
            offset = 0.2
        carry = 0.0
    else:
        offset, carry = 2.0, 0.0
    if settling and new == QUIET and offset < 0:
        offset, carry = 0.0, 0.0

    return {
        "room_avg": None if room_avg is None else round(room_avg, 4),
        "power_avg": round(power_avg, 2), "trim": round(trim, 2),
        "bias": round(bias, 4), "carry": round(carry, 4), "ramp": round(ramp, 1),
        "mode": new, "mode_ts": mode_ts, "kick_ts": kick_ts, "defrost_ts": defrost_ts,
        "strain_ts": strain_ts, "no_stop_ts": no_stop_ts, "boosting": boosting, "active": active,
        "ts": t, "active_ts": active_ts, "quiet_ts": quiet_ts,
        "target_power": round(target_power, 1), "demand": round(demand, 1), "factor": round(factor, 3),
        # +0.1: the interface only knows half degrees and some integrations cut off instead of rounding
        "command": round(inp.target + offset + (0.1 if new != STOPPED else 0.0), 2),
        "fan": prof.fan_strong if new == STRONG else prof.fan_quiet,
        "reason": inp.reason,
    }  # fmt: skip


def fan_change_allowed(
    current: str, wanted: str, power: float, stage: int, stage_age: float, mode: str, prof: Profile
) -> bool:
    """Changing the fan under load makes the unit stop, so wait for a calm moment."""
    if current == wanted or current not in (prof.fan_quiet, prof.fan_strong):
        return False
    if power >= (350 if current == prof.fan_quiet else 250) * prof.size or stage_age <= 300 or stage == 0:
        return False
    return current == prof.fan_quiet or stage != 1 or mode == STOPPED
