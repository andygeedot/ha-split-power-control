**English** · [Deutsch](README.de.md)

# Split Power Control

![A smiling air conditioner keeps a sleeping cat warm while it snows outside](docs/images/banner.png)

[![Release](https://img.shields.io/github/v/release/andygeedot/ha-split-power-control?include_prereleases)](https://github.com/andygeedot/ha-split-power-control/releases)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.10%2B-41BDF5?logo=homeassistant&logoColor=white)](https://www.home-assistant.io)
[![Validate](https://github.com/andygeedot/ha-split-power-control/actions/workflows/validate.yml/badge.svg)](https://github.com/andygeedot/ha-split-power-control/actions/workflows/validate.yml)
[![License](https://img.shields.io/github/license/andygeedot/ha-split-power-control)](LICENSE)

<a href="https://ko-fi.com/andygeedot"><img src="docs/images/coffee.en.png" alt="Treat me to a coffee on Ko-fi" width="200"></a>

**Keeps a room at an even temperature by controlling the heating power of a Mitsubishi split unit, not just its setpoint.** A Home Assistant integration for units connected through [homeassistant-mitsubishi](https://github.com/pymitsubishi/homeassistant-mitsubishi) or [ESPHome CN105](https://github.com/MitsubishiCN105ESPHome/MitsubishiCN105ESPHome).

> [!WARNING]
> **This is a beta.** The control method was developed and tested on **one** unit (MSZ-LN25) in **one** home. It has not been through real frost yet. The integration around it is new. Watch your unit closely for the first days. The switch is off after setup, so you can look at the values first.

## What it does

Mitsubishi units can be told the room temperature from outside ("remote temperature"). If you simply pass on a good room sensor, many units run at minimum power until the room is about 1.5 K too warm, then switch off. On mild days this gives a slow up and down.

This integration works in two steps, once per minute:

![How the controller works](docs/images/loop.en.png)

1. **Room → power.** From room temperature, setpoint and outdoor temperature it works out how many watts are needed right now.
2. **Power → reported temperature.** It compares that with the measured power and reports a slightly higher or lower room temperature, so the unit moves to that power and stays there.

It also **switches the fan** between a quiet and a stronger mode. This turned out to be essential: the lowest power depends on the fan, and temperature alone cannot get below it. [How it works](docs/how-it-works.md) describes the problems we ran into and how each was solved.

**Result on the test unit:** the room was within ±0.2 K of the target 88 % of the time instead of 69 %. This comes from a good five days of mild weather (5 to 12 °C) and is not a promise for other homes. We could **not** measure any energy savings.

![Share of time within 0.2 K of the target, before and after](docs/images/result.en.png)

## What you need

| | |
|---|---|
| Unit | Mitsubishi Electric split unit in **heating** mode, **one indoor unit per outdoor unit**. Multi-split and cooling are not supported. |
| Connection | homeassistant-mitsubishi with *Remote* temperature source, or ESPHome CN105. MELCloud is not enough, it cannot pass on a room temperature. |
| Power | The unit's own reading or a smart plug or meter for the outdoor unit, updated at least once per minute |
| Room temperature | A sensor in the room, away from the air stream. Choose the sensor itself rather than a template sensor. A second sensor is possible and stands in if the first one fails. |
| Outdoor temperature | From the unit or any other sensor |
| Fan stage (recommended) | *Power mode* (homeassistant-mitsubishi) or `stage_sensor` (ESPHome) |
| Home Assistant | 2026.10 or newer |

Some units always report 0 W ([issue 54](https://github.com/pymitsubishi/homeassistant-mitsubishi/issues/54)). They need a smart plug or meter. On the test unit the built-in reading was within 2 % of a plug but about 55 seconds late. The control method was mostly used with the plug. With the built-in reading it has only been running for a short time.

## Installation

1. HACS → three dots → *Custom repositories* → add `https://github.com/andygeedot/ha-split-power-control` as *Integration*.
2. Install **Split Power Control** and restart Home Assistant.
3. *Settings → Devices & services → Add integration → Split Power Control*.

The assistant asks for the air conditioner, suggests the matching sensors and then asks four optional questions about your home: heating capacity of the unit, heated area, insulation and other heating. **You may leave all of them empty.** It then uses assumptions and tells you which ones.

### Connect the output

The integration creates the sensor **Reported temperature**. Your unit has to use it as its room temperature:

- **homeassistant-mitsubishi:** in its options turn on *Enable experimental features* and choose the sensor as *External Temperature Sensor*. Then set the entity *Temperature Source* to *Remote*.
- **ESPHome CN105:**
  ```yaml
  sensor:
    - platform: homeassistant
      id: remote_temp
      entity_id: sensor.YOUR_UNIT_reported_temperature
      internal: true

  climate:
    - platform: cn105
      # ... your settings ...
      remote_temperature_source:
        sensor_id: remote_temp
      remote_temperature_timeout: 30min
  ```

The sensor is always in °C, so no conversion is needed, even on systems set to °F.

While the switch is off, the sensor passes on the real room temperature, rounded to half degrees.

### First days

1. Leave **Control** off for a few hours. *Status* should show "Only calculating", and *Target power* should look plausible.
2. Turn on **Control**.
3. When the room is near its target and it is between -3 and 14 °C outside, press **Start measurement run**. It takes up to four hours, measures the lowest power and the reaction of your unit and replaces the assumptions. It never reports more than 1 K too warm. **It also changes the fan while the control switch is off.** Do not start it while another automation controls the unit.
4. After a week or more, press **Heating curve from history**. It needs outdoor temperatures that vary by at least 5 K.

## Entities

| Entity | Meaning |
|---|---|
| Control (switch) | Hands the unit over to the controller. Off after setup. |
| Reported temperature | The temperature your unit should use |
| Target power, Operating mode | What the controller wants right now |
| Status | Regulating, heating by outdoor temperature only, only calculating or why it cannot regulate. Attributes show whether values are assumed or measured. |
| Problem | On when a reading is missing, a room sensor has failed or the unit does not follow the reported temperature |
| Start / Abort measurement run, Heating curve from history | See above |
| Control strength, Power needed at 4 °C | For fine-tuning. Lower the strength if the room swings. |

Fan modes, switching off when too warm, a night entity and all measured values are in the options. Changes work without a restart.

## Good to know

- **If you choose a different fan mode by hand** (for example *high*), the integration leaves the fan alone until you go back to one of its two modes.
- **Switching off:** it throttles first. Only if the room still gets about 0.5 K too warm does it stop the unit, normally only above 5 °C outside. You can turn this off, but then the room can keep warming up on mild or sunny days.
- **If a room sensor fails,** this is reported as a problem. It counts as failed when it is unavailable for 15 minutes or has not reported anything for three hours. If there is a second sensor, it takes over alone. Without any room temperature the unit keeps heating by the outdoor temperature for up to twelve hours, after that it uses its own sensor. During this time nothing makes up for sun or open windows.
- **Template sensors** do not report an unchanged value again. If the temperature stays the same for three hours, that looks like a failure. So choose the sensor itself.
- **If Home Assistant fails,** homeassistant-mitsubishi leaves the unit with the last reported temperature. In the worst case it stays off or keeps heating until Home Assistant is back. ESPHome returns to the internal sensor after `remote_temperature_timeout`.
- **Restarting Home Assistant** can make the unit stop for a few minutes, because it briefly uses its internal sensor.
- **The Wi-Fi adapter can hang** for 20 minutes or longer when remote temperature is used ([issue 47](https://github.com/pymitsubishi/homeassistant-mitsubishi/issues/47)). The integration reports this as a problem but cannot fix it.
- **Disable the MELCloud integration.** While it was running next to homeassistant-mitsubishi, the unit kept dropping the remote temperature for a moment and using its internal sensor, which also made it stop. All 35 cases in six days came 90 to 120 seconds after a MELCloud poll. After the integration was disabled, there were none in the checks that followed. The unit's own connection to the MELCloud app could stay.

## Help and feedback

Reports from other units and homes are very welcome, also if it does not work. Please open an [issue](https://github.com/andygeedot/ha-split-power-control/issues) and attach the diagnostics file (device page → three dots → *Download diagnostics*). It contains no entity names.

Do you use an AI agent for Home Assistant? Give it the [setup guide for agents](docs/agent-setup.md).

## Related projects

- [ha-heatpump-pid](https://github.com/bencatkinson/ha-heatpump-pid) is the closest. Its "effort strategy" also controls by measured power, but moves the setpoint.
- [Climate Cruise PID](https://github.com/ThomasRobertFr/homeassistant_climate_cruise_pid), [SteadyRoom](https://github.com/b80k/steadyroom) and [Climate Optimizer](https://github.com/jasongill/ha-climate-optimizer) work with an external room sensor and other brands too.

## License

[MIT](LICENSE). Not affiliated with Mitsubishi Electric. Use at your own risk.
