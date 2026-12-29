"""Guided measurement run: finds the unit's lowest power per fan and how fast it reacts.

Pure Python. Call `Calibration.tick` once per minute; it returns the temperature offset and the fan to
use. It never reports more than +1.0 K, because these units switch off from about +1.5 K.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from statistics import median
from typing import Any

from .controller import REF_QUIET, REF_QUIET_2, REF_SLOPE, Profile, clip

STRONG_FLOOR = "strong_floor"
RISE = "rise"
HOLD = "hold"
COOL_DOWN = "cool_down"
QUIET_FLOOR = "quiet_floor"
DONE = "done"
FAILED = "failed"

ORDER = [STRONG_FLOOR, RISE, HOLD, COOL_DOWN, QUIET_FLOOR]
MAX_MINUTES = {STRONG_FLOOR: 60, RISE: 25, HOLD: 15, COOL_DOWN: 40, QUIET_FLOOR: 45}


def slope_per_minute(values: list[float]) -> float:
    """Least-squares slope of values taken once per minute."""
    n = len(values)
    if n < 3:
        return 0.0
    mean_x = (n - 1) / 2
    mean_y = sum(values) / n
    top = sum((i - mean_x) * (v - mean_y) for i, v in enumerate(values))
    return top / sum((i - mean_x) ** 2 for i in range(n))


def steady(values: list[float], minutes: int = 12) -> bool:
    """True when the power has settled over the last minutes."""
    if len(values) < minutes:
        return False
    last = values[-minutes:]
    middle = median(last)
    return abs(slope_per_minute(last)) * minutes < max(8.0, 0.05 * middle)


@dataclass
class Calibration:
    fan_quiet: str
    fan_strong: str
    use_quiet: bool = True
    phase: str = STRONG_FLOOR
    error: str = ""
    minutes: int = 0
    total: int = 0
    gaps: int = 0
    disturbed: int = 0
    powers: list[float] = field(default_factory=list)
    stage_2: list[float] = field(default_factory=list)
    found: dict[str, float] = field(default_factory=dict)

    @property
    def running(self) -> bool:
        return self.phase not in (DONE, FAILED)

    @property
    def progress(self) -> int:
        if self.phase == DONE:
            return 100
        if self.phase == FAILED:
            return 0
        done = sum(MAX_MINUTES[p] for p in ORDER[: ORDER.index(self.phase)])
        return int(100 * (done + min(self.minutes, MAX_MINUTES[self.phase])) / sum(MAX_MINUTES.values()))

    def _next(self, phase: str) -> None:
        self.phase, self.minutes, self.powers, self.gaps = phase, 0, [], 0

    def _fail(self, why: str) -> None:
        self.phase, self.error = FAILED, why

    def tick(self, power: float | None, stage: int, fan: str, room: float | None, target: float | None) -> tuple[float, str]:
        """One minute. Returns (offset in K, wanted fan)."""
        if not self.running:
            return 0.0, self.fan_strong
        self.total += 1
        if power is None or room is None or target is None:
            self.gaps += 1
            if self.gaps >= 5:
                self._fail("no_data")
            return 0.0, self._fan()
        self.gaps = 0
        if room < target - 1.0:
            self._fail("room_too_cold")
        elif room > target + 1.2:
            self._fail("room_too_warm")
        elif self.total > 240:
            self._fail("took_too_long")
        if not self.running:
            return 0.0, self.fan_strong

        # Defrost or an unexpected stop: wait, then start the phase again.
        if stage == 0 or power < 25:
            self.disturbed += 1
            self.minutes, self.powers = 0, []
            if self.disturbed > 45:
                self._fail("unit_stopped")
            return 0.0, self._fan()

        # Waiting for the fan to change does not count as measuring.
        if fan != self._fan():
            self.minutes += 1
            if self.minutes > MAX_MINUTES[self.phase]:
                self._fail("fan_not_changed")
            return (0.5 if self.phase != RISE else 0.0), self._fan()

        self.minutes += 1
        self.powers.append(power)
        getattr(self, f"_{self.phase}")(power, stage)
        return self._offset(), self._fan()

    def _fan(self) -> str:
        return self.fan_quiet if self.phase == QUIET_FLOOR else self.fan_strong

    def _offset(self) -> float:
        return {STRONG_FLOOR: 0.5, RISE: -0.5, HOLD: 0.0, COOL_DOWN: 0.5, QUIET_FLOOR: 1.0}.get(self.phase, 0.0)

    def _strong_floor(self, power: float, stage: int) -> None:
        if self.minutes >= 20 and steady(self.powers):
            self.found["floor_strong"] = median(self.powers[-10:])
            self._next(RISE)
        elif self.minutes >= MAX_MINUTES[STRONG_FLOOR]:
            self._fail("not_steady")

    def _rise(self, power: float, stage: int) -> None:
        floor = self.found["floor_strong"]
        if (self.minutes >= 10 and power > floor * 1.6) or self.minutes >= MAX_MINUTES[RISE]:
            self.found["rise"] = slope_per_minute(self.powers[2:])
            if self.found["rise"] < 0.005 * floor:
                self._fail("no_reaction")
            else:
                self._next(HOLD)

    def _hold(self, power: float, stage: int) -> None:
        floor = self.found["floor_strong"]
        if self.minutes >= MAX_MINUTES[HOLD] or (self.minutes >= 8 and power < floor * 1.1):
            self.found["fall"] = -slope_per_minute(self.powers[1:])
            self._next(COOL_DOWN)

    def _cool_down(self, power: float, stage: int) -> None:
        floor = self.found["floor_strong"]
        if power < floor * 1.25 or self.minutes >= MAX_MINUTES[COOL_DOWN]:
            self._next(QUIET_FLOOR if self.use_quiet else DONE)

    def _quiet_floor(self, power: float, stage: int) -> None:
        if stage == 2 and self.minutes > 5:
            self.stage_2.append(power)
        if self.minutes >= 20 and steady(self.powers):
            self.found["floor_quiet"] = median(self.powers[-10:])
            if stage == 1 and len(self.stage_2) >= 5:
                self.found["floor_quiet_2"] = median(self.stage_2[-5:])
            self._next(DONE)
        elif self.minutes >= MAX_MINUTES[QUIET_FLOOR]:
            self._fail("not_steady")

    def result(self) -> dict[str, Any]:
        """Profile values found. Only valid after DONE."""
        strong = self.found["floor_strong"]
        quiet = min(self.found.get("floor_quiet", strong), strong)
        second = self.found.get("floor_quiet_2", quiet * REF_QUIET_2 / REF_QUIET)
        slope = (self.found["rise"] + max(self.found["fall"], 0.0)) / 0.5
        size = strong / Profile().floor_strong
        return {
            "floor_strong": round(strong, 1),
            "floor_quiet": round(quiet, 1),
            "floor_quiet_2": round(clip(second, quiet, 1.4 * strong), 1),
            "slope": round(clip(slope, 0.4 * REF_SLOPE * size, 3 * REF_SLOPE * size), 1),
        }


def fit_heating_curve(points: list[tuple[float, float]], floor: float) -> dict[str, float] | None:
    """Fit the heating curve to (outdoor °C, mean W) points of several hours each.

    Points at the unit's lowest power say little about the need, so the line is fitted above it.
    Returns None if the data does not cover enough.
    """
    usable = [(t, p) for t, p in points if -20 <= t <= 14 and p > 0.6 * floor]
    if len(usable) < 24:
        return None
    temps = [t for t, _ in usable]
    if max(temps) - min(temps) < 5:
        return None
    bins: dict[int, list[float]] = {}
    for t, p in usable:
        bins.setdefault(round(t), []).append(p)
    middle = {t: median(v) for t, v in bins.items() if len(v) >= 2}

    def line(items: list[tuple[int, float]]) -> tuple[float, float] | None:
        weights = [len(bins[t]) for t, _ in items]
        if len(items) < 3:
            return None
        total = sum(weights)
        mean_t = sum(w * t for w, (t, _) in zip(weights, items, strict=True)) / total
        mean_p = sum(w * p for w, (_, p) in zip(weights, items, strict=True)) / total
        den = sum(w * (t - mean_t) ** 2 for w, (t, _) in zip(weights, items, strict=True))
        k = sum(w * (t - mean_t) * (p - mean_p) for w, (t, p) in zip(weights, items, strict=True)) / den
        return -k, mean_p - k * mean_t

    ref = Profile()
    size = floor / ref.floor_strong
    mild = line([(t, p) for t, p in middle.items() if t >= 3])
    cold = line([(t, p) for t, p in middle.items() if t <= 3])
    if mild is None:
        return None
    slope_mild = clip(mild[0], 2 * size, 60 * size)
    at_4 = clip(mild[1] - mild[0] * 4, 60 * size, 800 * size)
    result = {"curve_at_4": round(at_4, 1), "curve_mild": round(slope_mild, 1)}
    if cold is not None:
        result["curve_cold"] = round(clip(cold[0], slope_mild, 150 * size), 1)
    return result
