# How it works

This page explains why controlling a Mitsubishi split unit by temperature alone caused trouble, and what the controller does about each problem. All numbers were measured on one MSZ-LN25 in December 2026 unless noted otherwise. Other units will differ, which is why there is a measurement run.

## The idea in one picture

```
 setpoint ─┐
 room ─────┼─► outer loop ──► target power ─┐
 outdoor ──┘   (slow)          in watts     ├─► inner loop ──► reported temperature ──► unit
                          measured power ───┘   (fast)
                                            └─► fan mode ─────────────────────────────► unit
```

The **outer loop** decides how much power the room needs. The **inner loop** makes the unit deliver it. Both run once per minute.

## Problem 1: the reported temperature does not set the power

You would expect "0.5 K too cold" to mean "a bit more power". It does not. The difference between setpoint and reported temperature sets how fast the power **changes**. In control terms the unit is an integrator.

| Unit sees (medium fan) | Power changes by about |
|---|---|
| 0.5 K too cold | +6 W per minute |
| exactly the setpoint | -6 W per minute |
| 0.5 K too warm | -6 to -10 W per minute |

So a room that stays slightly too cold makes the power climb for an hour, long after enough heat is on its way. The room overshoots, and the same happens in the other direction.

**Solution:** measure the power. Once the controller knows the power, it can report "too cold" until the target power is almost reached and then hold it by alternating between the half-degree steps.

## Problem 2: only half-degree steps

The unit only knows steps of 0.5 K. The value that would hold the power steady lies in between, at roughly 0.27 K too cold.

**Solution:** the inner loop adds up the fractions and sends the next step when enough has collected, similar to dimming a lamp by switching it quickly. It slowly learns the holding value.

One detail matters for the connection: some integrations cut the value off to half degrees, others round it. The output is therefore always a half degree plus 0.1. Both get the same result.

## Problem 3: at minimum power it runs on until +1.5 K

With a remote sensor the unit goes down to its lowest power at the setpoint, but it keeps running. It only stops when it sees about 1.5 K too warm. Users of other models [report the same](https://github.com/MitsubishiCN105ESPHome/MitsubishiCN105ESPHome/discussions/354).

**Solution:** the controller stays below that limit while it only wants to throttle: never more than +1.0 K. If it really wants to stop the unit, it reports +2 K.

## Problem 4: the lowest power depends on the fan

This was the most important finding.

| Fan mode | Running stage | Lowest steady power |
|---|---|---|
| auto | 1 | 108 W |
| auto | 2 | about 180 W |
| medium | 3 | about 165 W |

On *medium* no reported temperature gets the unit below 165 W. On a mild day the room needs less, so it gets too warm until the unit stops. Then it cools down, and the cycle starts again.

**Solution:** the controller also switches the fan. Little heat needed: *auto*. More heat needed: *medium*. Between the two limits it stays where it is, so it does not flip back and forth.

## Problem 5: stuck on stage 2

After switching to *auto*, the unit stayed on stage 2 at about 180 W, even at 0.5 K too warm. It went down to stage 1 only after it saw +1.0 K. That was the case in 17 of 17 changes.

**Solution:** a push. On stage 2 with little heat needed, the controller reports +1.0 K for a few minutes until stage 1 is reached.

## Problem 6: the same power gives less heat on the quiet fan

On *auto* the room cooled down at a power that was enough on *medium*. We estimate 20 to 30 % less effect. The controller did not know this and changed the fan 27 times in one day.

**Solution:** on the quiet fan the target power is raised by a factor (1.3 by default). In simulation, 19 to 28 changes per day became 0 to 8.

## Problem 7: changing the fan under load stops the unit

Three of three fan changes at 620 to 1020 W made the unit switch off.

**Solution:** the fan is only changed at low power, not during a defrost and only if the running stage has not changed for five minutes. On the quiet fan the target power is limited, so the unit cannot get stuck above the limit.

## Problem 8: loud for 10 to 14 minutes after switching to quiet

If the unit sees "too cold" right after the change to *auto*, the fan stays on stage 3.

**Solution:** after the change the controller does not report "too cold" until the fan has slowed down, for ten minutes at most. This does not apply when the room really is cold.

## Problem 9: too much power after a defrost

After defrosting, the unit runs up to 600 to 1000 W, especially if it sees "too cold".

**Solution:** for five minutes after a defrost the controller never reports "too cold" and brakes early. After a defrost or high load it also avoids switching off for three hours.

So far only one defrost has been seen with this controller, so this part needs more experience.

## Problem 10: the slow correction ran away

A slow correction ("trim") balances what the heating curve gets wrong. While the unit was already at its lowest power and the room was still too warm, the correction kept counting down. Hours later, power was missing at night.

**Solution:** the correction stops when the unit is at its limit.

## Problem 11: full stops are unpleasant

In the test home, complete stops were felt as uncomfortable.

**Solution:** throttle first and run on the lowest stage for a while. Stop only if the room still gets too warm, normally only above 5 °C outside. Without any stops, though, the room keeps warming up on mild days.

## Where the start values come from

Every home is different, and the test home is a special case. The setup assistant asks for the unit's heating capacity, the heated area, the insulation and other heating. From this it estimates:

- **Lowest power and reaction speed,** scaled with the nominal heating capacity. The measurement run replaces them.
- **Heating curve,** scaled with the estimated heat loss: 0.8, 1.25 or 2.2 W/K per m² for good, average or poor insulation, minus 5 W per m² for people and appliances. *Heating curve from history* replaces it.
- **Control strength,** lower for a big unit in a small home.

Empty answers count as 3.2 kW, 80 m², average insulation and no other heating. These are rough rules, not measurements. We simulated homes that need 40 % less or 60 % more heat than the reference home, each with all three insulation answers. After a day and a half the room was within 0.4 K of the target at least 85 % of the time. The *Status* sensor shows which values are assumed, measured, learned or set by hand.

## Results so far

- Within ±0.2 K of the target: 67 % → 88 % of the time. Four mild days, 5 to 12 °C outside, without airing, one unit, one home.
- No measurable energy savings.
- Not tested in reality: frost, the unit's built-in power reading as the only source, other models.

## Tests

`tests/plant.py` contains a simple model of room and unit based on the measurements above. The tests run the controller and the whole integration against it, including wrong assumptions, defrosts, sun, dropouts and the measurement run. The model is simpler than reality. Passing tests show that the logic works, not that every home will be comfortable.
