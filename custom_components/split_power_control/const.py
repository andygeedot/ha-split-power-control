"""Constants for Split Power Control."""

from __future__ import annotations

DOMAIN = "split_power_control"
VERSION = "0.1.2"

CONF_CLIMATE = "climate_entity"
CONF_POWER = "power_entity"
CONF_OUTDOOR = "outdoor_entity"
CONF_STAGE = "stage_entity"
CONF_ROOM = "room_entity"
CONF_ROOM_2 = "room_2_entity"
CONF_ROOM_2_SHARE = "room_2_share"
CONF_NIGHT = "night_entity"
CONF_FAN_QUIET = "fan_quiet"
CONF_FAN_STRONG = "fan_strong"
CONF_SWITCH_FAN = "switch_fan"
CONF_ALLOW_STOP = "allow_stop"
CONF_STOP_ABOVE = "stop_above"
CONF_PROFILE = "profile"
CONF_SOURCE_UNIT = "source_unit"
CONF_SOURCE_CURVE = "source_curve"

# Questions about the house, all optional
CONF_CAPACITY = "capacity_kw"
CONF_AREA = "heated_area"
CONF_INSULATION = "insulation"
CONF_OTHER_HEATING = "other_heating"

ASSUMED = "assumed"
MEASURED = "measured"
HISTORY = "history"
MANUAL = "manual"

DEFAULT_STOP_ABOVE = 5.0
DEFAULT_SHARE = 20

STEP_SECONDS = 60

# How old a value from another device may be, and how long the last value bridges a dropout (seconds)
POWER_MAX_AGE = 600
POWER_IDLE_MAX_AGE = 3600  # many plugs only report changes, and an idle unit does not change
IDLE_POWER = 40.0
ROOM_MAX_AGE = 3 * 3600
ROOM_LEARN_AGE = 3600  # only learn the difference between two room sensors from values this recent
OUTDOOR_ONLY_MAX = 12 * 3600  # how long to heat by the outdoor temperature without any room temperature
OUTDOOR_ONLY_AGE = 3600  # and how old the outdoor temperature may be meanwhile
POWER_HOLD = 180
ROOM_HOLD = 900
CLIMATE_HOLD = 600
OUTDOOR_HOLD = 12 * 3600

# Reasons for not regulating, also states of the status sensor
REGULATING = "regulating"
OUTDOOR_ONLY = "outdoor_only"
MONITORING = "monitoring"
CALIBRATING = "calibrating"
NO_CLIMATE = "no_climate"
NOT_HEATING = "not_heating"
NO_ROOM = "no_room"
NO_POWER = "no_power"
POWER_ZERO = "power_zero"
NO_OUTDOOR = "no_outdoor"
STATUS = [
    REGULATING, OUTDOOR_ONLY, MONITORING, CALIBRATING, NO_CLIMATE, NOT_HEATING, NO_ROOM, NO_POWER, POWER_ZERO, NO_OUTDOOR,
]  # fmt: skip
