[Deutsch](how-it-works.de.md) · **English**

# How it works

This page explains why controlling a Mitsubishi split unit by temperature alone caused trouble, and what the controller does about each problem. All numbers were measured on one MSZ-LN25 in December 2026 unless noted otherwise. Other units will differ, which is why there is a measurement run.

## The idea in one picture

![Once per minute: room, target and outdoor temperature give a target power, which is compared with the measured power and turned into a reported temperature and a fan stage](images/loop.en.png)

The **outer loop** decides how much power the room needs. The **inner loop** makes the unit deliver it. Both run once per minute.

An example: the room is 0.2 K too cold and it is 6 °C outside. The heating curve says 163 W for this weather, the cold room adds 70 W, so the target is about 230 W. If the unit draws 180 W, the controller reports "0.5 K too cold" and the power climbs by about 6 W per minute. Shortly before 230 W it starts to alternate between "too cold" and "just right", which holds the power there.

![Two and a half hours: measured power follows the target power while the reported temperature switches between half-degree steps](images/at-work.en.png)

## Before and after

![Share of time within 0.2 K of the target: 69 % before, 88 % after](images/result.en.png)

"Before" was not standing still either. Over those weeks it gained smoothing, a trend term, a simple rule for the fan and pauses when the room got too warm. But it only acted on temperatures, not on the power. The gain is largest in mild weather, where the unit's lowest power is the problem.

![Room temperature over one day before and one day after](images/day.en.png)

These are middling days, not the best and the worst. The sharp drop in the upper curve is most likely an open window.

How it was measured: every minute with 5 to 12 °C outside and a target of 21 °C, airing included. 207 hours before, 127 hours after, all in November and December 2026. The room temperature is a weighted average of several sensors. Judged by the value the controller itself works with, the improvement is larger (51 % to 78 %), so we quote the smaller one. The weather was not the same, which is why the chart splits it by outdoor temperature.

## The problems, one by one

We did not solve these in one go. In this section, "before" and "after" refer to the change described there, so "before" can also be an early version of this controller.

### Problem 1: the reported temperature does not set the power

You would expect "0.5 K too cold" to mean "a bit more power". It does not. The difference between setpoint and reported temperature sets how fast the power **changes**. In control terms the unit is an integrator.

![Change of power per minute: +6.3 W at 0.5 K too cold, −5.7 W at the target, −6.3 W at 0.5 K too warm](images/integrator.en.png)

| Unit sees (medium fan) | Power changes by about |
|---|---|
| 0.5 K too cold | +6 W per minute |
| exactly the setpoint | -6 W per minute |
| 0.5 K too warm | -6 to -10 W per minute |

So a room that stays slightly too cold makes the power climb for an hour, long after enough heat is on its way. The room overshoots, and the same happens in the other direction.

**Solution:** measure the power. Once the controller knows the power, it can report "too cold" until the target power is almost reached and then hold it by alternating between the half-degree steps.

### Problem 2: only half-degree steps

The unit only knows steps of 0.5 K. The value that would hold the power steady lies in between, at roughly 0.27 K too cold.

**Solution:** the inner loop adds up the fractions and sends the next step when enough has collected, similar to dimming a lamp by switching it quickly. It slowly learns the holding value.

One detail matters for the connection: some integrations cut the value off to half degrees, others round it. The output is therefore always a half degree plus 0.1. Both get the same result.

### Problem 3: at minimum power it runs on until +1.5 K

With a remote sensor the unit goes down to its lowest power at the setpoint, but it keeps running. It only stops when it sees about 1.5 K too warm. Users of other models [report the same](https://github.com/MitsubishiCN105ESPHome/MitsubishiCN105ESPHome/discussions/354).

**Solution:** the controller stays below that limit while it only wants to throttle: never more than +1.0 K. If it really wants to stop the unit, it reports +2 K.

### Problem 4: the lowest power depends on the fan

This was the most important finding.

![Lowest steady power: auto stage 1 108 W, auto stage 2 180 W, medium 165 W. Needed at 8 °C outside: 141 W](images/minimum.en.png)

On *medium* no reported temperature gets the unit below 165 W. On a mild day the room needs less, so it gets too warm until the unit stops. Then it cools down, and the cycle starts again.

**Solution:** the controller also switches the fan. Little heat needed: *auto*. More heat needed: *medium*. Between the two limits it stays where it is, so it does not flip back and forth.

### Problem 5: stuck on stage 2

After switching to *auto*, the unit stayed on stage 2 at about 180 W, even at 0.5 K too warm. It went down to stage 1 only after it saw +1.0 K. That was the case in 17 of 17 changes.

**Solution:** a push. On stage 2 with little heat needed, the controller reports +1.0 K for a few minutes until stage 1 is reached.

![Stage 1 within 15 minutes: 5 of 14 switches before, 16 of 17 after](images/stuck.en.png)

Two switches after the change are not in the picture because the room needed more heat than stage 1 gives.

### Problem 6: the same power gives less heat on the quiet fan

On *auto* the room cooled down at a power that was enough on *medium*. We estimate 20 to 30 % less effect. The controller did not know this and changed the fan 27 times in one day.

**Solution:** on the quiet fan the target power is raised by a factor (1.3 by default). In simulation, 19 to 28 changes per day became 0 to 8.

![Fan mode over 24 hours: 27 changes before, none after](images/fan-flips.en.png)

In reality there were 0, 2, 8 and 0 changes in the four days after that. The 8 came on a day with several other adjustments.

### Problem 7: changing the fan under load stops the unit

Three of three fan changes at 620 to 1020 W made the unit switch off.

**Solution:** the fan is only changed at low power, not during a defrost and only if the running stage has not changed for five minutes. On the quiet fan the target power is limited, so the unit cannot get stuck above the limit.

### Problem 8: loud for 10 to 14 minutes after switching to quiet

If the unit sees "too cold" right after the change to *auto*, the fan stays on stage 3.

**Solution:** after the change the controller does not report "too cold" until the fan has slowed down, for ten minutes at most. This does not apply when the room really is cold.

### Problem 9: too much power after a defrost

After defrosting, the unit runs up to 600 to 1000 W, especially if it sees "too cold".

**Solution:** for five minutes after a defrost the controller never reports "too cold" and brakes early. After a defrost or high load it also avoids switching off for three hours.

So far only one defrost has been seen with this controller, so this part needs more experience.

![Power after a defrost: three cases before, one after](images/defrost.en.png)

The four cases are not fully comparable. In the longest one the room had cooled down a lot from airing.

### Problem 10: the slow correction ran away

A slow correction ("trim") balances what the heating curve gets wrong. While the unit was already at its lowest power and the room was still too warm, the correction kept counting down. Hours later, power was missing at night.

**Solution:** the correction stops when the unit is at its limit.

### Problem 11: full stops are unpleasant

In the test home, complete stops were felt as uncomfortable.

**Solution:** throttle first and run on the lowest stage for a while. Stop only if the room still gets too warm, normally only above 5 °C outside. Without any stops, though, the room keeps warming up on mild days.

### Problem 12: a room sensor fails

In the first version the reported temperature disappeared as soon as the room sensor failed. The unit then used its own sensor. One night that sensor read about 3 K more than the room, and the unit stopped heating for about twelve minutes. The sensor was not even broken: a template sensor had been chosen, and those do not report an unchanged value again.

**Solution:** a failure is still detected and reported, but the unit is no longer left alone.

- **Failed** means unavailable for 15 minutes or nothing reported for three hours. A stuck sensor and a value that really stays the same look alike from outside, so both are treated the same way.
- **There is a second sensor:** it takes over alone. The controller keeps learning how far the two usually are apart and allows for it. Otherwise a cooler hallway would look like a sudden drop in temperature.
- **There is no room temperature left:** the heating curve and the learned trim set the power, and the trim stops learning meanwhile. In simulation the room stayed within 1 K of the target for twelve hours, even with a heating curve that was 20 % off and weather that changed by 6 K. Sun and open windows are not included. After twelve hours, or if the outdoor temperature has been missing for an hour too, the unit uses its own sensor.

## Where the start values come from

Every home is different, and the test home is a special case. The setup assistant asks for the unit's heating capacity, the heated area, the insulation and other heating. From this it estimates:

- **Lowest power and reaction speed,** scaled with the nominal heating capacity. The measurement run replaces them.
- **Heating curve,** scaled with the estimated heat loss: 0.8, 1.25 or 2.2 W/K per m² for good, average or poor insulation, minus 5 W per m² for people and appliances. It never goes below half of the reference home, because heat also leaves through doors and inner walls. *Heating curve from history* replaces it.
- **Control strength,** lower for a big unit in a small home.

Empty answers count as 3.2 kW, 80 m², average insulation and no other heating. These are rough rules, not measurements. We simulated homes that need 40 % less or 60 % more heat than the reference home, each with all three insulation answers. After a day and a half the room was within 0.4 K of the target at least 85 % of the time. The *Status* sensor shows which values are assumed, measured, learned or set by hand.

## Results so far

- Within ±0.2 K of the target: 69 % → 88 % of the time. A good five days of mild weather, 5 to 12 °C outside, one unit, one home.
- No measurable energy savings.
- The unit's built-in power reading as the only source has only been in use for a short time.
- Not tested in reality: frost, other models.

## Tests

`tests/plant.py` contains a simple model of room and unit based on the measurements above. The tests run the controller and the whole integration against it, including wrong assumptions, defrosts, sun, dropouts and the measurement run. The model is simpler than reality. Passing tests show that the logic works, not that every home will be comfortable.
