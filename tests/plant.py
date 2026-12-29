"""Simple model of a room and a Mitsubishi split unit, good enough to test the control loop.

The behaviour of the unit follows measurements on an MSZ-LN25 (December 2026): the reported temperature sets how
fast the power moves, there is a lowest power per fan stage, and from +1.5 K the unit switches off.
"""

import random

from custom_components.split_power_control.controller import Profile

# Measured on the MSZ-LN25 (medium fan): reported deviation in K -> W/min and the power where the rise ends.
# There is little data from -2 K on, those values are estimates.
RISE = {
    -0.5: (6.0, 640),
    -1.0: (8.5, 620),
    -1.5: (10.5, 960),
    -2.0: (13.0, 1150),
    -2.5: (16.0, 1300),
    -3.0: (20.0, 1450),
    -4.0: (25.0, 1700),
}
FALL = {0.0: -6.0, 0.5: -10.0}


def power_rate(seen, power):
    """W/min for the deviation the unit sees, at the size of the MSZ-LN25."""
    if seen < 0:
        up, end = RISE[min(RISE, key=lambda x: abs(x - seen))]
        if power < end - 8:
            return up
        return 0.0 if power < end + 15 else -8.0
    return FALL.get(seen, -14.0) - (4.0 if power > 450 else 0.0)


class Plant:
    def __init__(
        self,
        size=1.0,
        outdoor=lambda m: 8.0,
        room=21.0,
        power=None,
        seed=0,
        lag=1,
        quiet_loss=0.15,
        house=1.0,
        reaction=1.0,
        gains=lambda m: 0.0,
        defrosts=(),
    ):
        self.size, self.outdoor, self.room, self.wall = size, outdoor, room, room
        self.power = power if power is not None else 177.0 * size
        self.base, self.warm, self.fan, self.stage = self.power, self.power, "medium", 3
        self.rng, self.quiet_loss, self.house, self.reaction = random.Random(seed), quiet_loss, house, reaction
        self.gains, self.defrosts, self.off, self.minute, self.high = gains, defrosts, False, 0, 0
        self.history, self.lag, self.stage_age = [self.power] * (lag + 1), lag, 9
        self.reading = room

    def need(self, t):
        return Profile().demand(t) * self.size * self.house

    def tick(self, offset, fan):
        m, s = self.minute, self.size
        seen = int((offset * 2 + 1e-6) // 1) / 2
        defrost = any(d <= m < d + 6 for d in self.defrosts)
        before = self.stage
        if fan != self.fan:
            self.fan, self.stage = fan, 2 if fan == "auto" else 3
        if self.fan == "auto":
            if self.stage == 2 and seen >= 1 and self.power < 200 * s:
                self.stage = 1
            elif self.stage == 1:
                self.high = self.high + 1 if self.power > 200 * s else 0
                if self.high > 4:
                    self.stage, self.high = 2, 0
        self.stage_age = 0 if self.stage != before else self.stage_age + 1
        floor = {1: 108.0, 2: 180.0, 3: 165.0}[self.stage] * s
        if seen >= 1.5:
            self.off = True
        elif self.off and seen <= 0.5:
            self.off = False
            self.base = 60.0 * s
        if defrost:
            self.power = 100.0 * s
            self.base = 500.0 * s
        elif self.off:
            self.power, self.base = 13.0, floor
        else:
            rate = power_rate(seen, self.base / s)
            rate *= s * self.reaction
            self.base = min(max(self.base + rate, floor), 2000 * s) if self.base >= floor else min(self.base + 12 * s, floor)
            self.power = max(self.base + self.rng.gauss(0, 2.5 * s), 0)
        heat = 0 if defrost else self.power * (1 if self.fan == "medium" else 1 - self.quiet_loss)
        self.warm += (heat - self.warm) / 8
        t = self.outdoor(m)
        self.room += (
            ((self.warm - self.need(t)) / s * 0.0088)
            - (self.room - 21) * 0.05
            - (self.room - self.wall) * 1.2
            + self.gains(m)
        ) / 60
        self.wall += (self.room - self.wall) * 0.12 / 60
        if m % 5 == 0:
            self.reading = round(self.room + self.rng.gauss(0, 0.03), 1)
        self.history.append(self.power)
        self.minute += 1
        self.now_stage = 0 if (defrost or self.off) else self.stage
        return self.history[-1 - self.lag]
