# Setup guide for AI agents

For agents with access to a user's Home Assistant (REST, WebSocket or MCP). Background: [how it works](how-it-works.md).

## Rules

- This controls a real heating system. **Ask the user before each of these:** installing, restarting Home Assistant, changing the climate integration's temperature source, turning on the control switch, starting the measurement run.
- A restart can stop the unit for a few minutes.
- Do not invent answers about the house. Ask, or leave the field empty.
- Do not promise energy savings. None were measured.
- Never change the control switch and the temperature source at the same time. One step, then check.

## 1. Check the requirements

Stop and explain if one of these fails:

| Check | How |
|---|---|
| Home Assistant ≥ 2026.10 | configuration |
| Mitsubishi unit through `mitsubishi` (homeassistant-mitsubishi) or ESPHome CN105 | integration of the `climate` entity |
| One indoor unit per outdoor unit | ask the user |
| State `heat` is used | `climate` state. `cool`, `auto` and `heat_cool` are not supported |
| `fan_modes` contains a quiet and a stronger mode | attribute, tested with `auto` and `medium` |
| Power is above 0 W while heating | history of the power sensor. Always 0 W: the user needs a smart plug or meter |
| Power updates at least once per minute | history |
| Room sensor is not the unit's own | ask the user where it is |
| Room sensor reports unchanged values again | `last_reported` keeps moving. Template sensors do not do this and count as failed after three hours, so use the sensor behind them |

Is another automation already writing a remote temperature, moving the setpoint or switching the fan? It has to be turned off first, with the user's consent. The same applies to a loaded MELCloud integration (`melcloud`, `melcloud_home`, `melcloudhome`): its polling made the test unit drop the remote temperature and stop.

## 2. Install and set up

1. HACS custom repository `https://github.com/andygeedot/ha-split-power-control`, category *Integration*. Restart.
2. Start the config flow for `split_power_control`:

| Step | Fields |
|---|---|
| `user` | `climate_entity` |
| `sources` | `power_entity`, `room_entity`, `outdoor_entity`, `fan_quiet`, `fan_strong`; optional `stage_entity`, `room_2_entity`, `room_2_share` (%), `night_entity` |
| `house` | all optional: `capacity_kw`, `heated_area` (m²), `insulation` (`good`, `average`, `poor`), `other_heating` (`none`, `some`, `most`) |
| `check` | none. Show the user the warnings and assumptions from the placeholders before confirming |

`stage_entity` is the stage that is really running: *Power mode* (0 to 5) or the ESPHome `stage_sensor` (`IDLE`, `LOW`, …). Not the selected fan mode.

## 3. Observe

Leave `switch.*_control` off. Entity IDs depend on the language of Home Assistant, so find them through the device. After at least ten minutes:

- `status` is `monitoring`. Otherwise its state names the reason, such as `no_power`.
- `target_power` is plausible for the weather. With a room near its target it should be close to what the unit uses on average at this outdoor temperature.
- `reported_temperature` is the room temperature in half degrees plus about 0.1.

## 4. Connect and switch on

1. Connect the output as described in the [README](../README.md#connect-the-output). In homeassistant-mitsubishi: options → experimental features → *External Temperature Sensor*, then *Temperature Source* = `Remote`.
2. Check that `current_temperature` of the climate entity follows `reported_temperature` within about a minute.
3. With the user's consent turn on the control switch. `status` becomes `regulating`.
4. Check again after 15 minutes: the `problem` sensor is off and there is no repair issue.

## 5. Later

- **Measurement run:** button `start_calibration`. Conditions: unit is heating, room within 0.7 K of the target, -3 to 14 °C outside, up to four hours, nobody changes setpoint or fan. It changes the fan even while the control switch is off. The result is in the attributes of the `calibration` sensor.
- **Heating curve:** button `learn_curve` after at least a week with outdoor temperatures that vary by 5 K or more.
- **`status` is `outdoor_only`:** no room temperature. The unit heats by the outdoor temperature for up to twelve hours. `failed_room_sensors` of the `problem` sensor names the cause.
- **Room swings slowly:** lower *Control strength* in steps of 10 to 20 %.
- **Always slightly too cold or too warm for hours:** adjust *Power needed at 4 °C* or learn the curve.

## Undo

Turn off the switch. The sensor then passes on the real room temperature. To remove everything, first set the temperature source back to `Internal` (or remove the source in ESPHome), then delete the integration.
