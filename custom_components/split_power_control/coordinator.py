"""Runs the controller once per minute: read the sources, compute, publish, switch the fan."""

from __future__ import annotations

import logging
import math
from collections import deque
from dataclasses import dataclass, field, replace
from datetime import timedelta
from typing import Any

from homeassistant.components.climate import (
    ATTR_CURRENT_TEMPERATURE,
    ATTR_FAN_MODE,
    ATTR_HVAC_ACTION,
    SERVICE_SET_FAN_MODE,
    HVACAction,
    HVACMode,
)
from homeassistant.components.climate import DOMAIN as CLIMATE_DOMAIN
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, ATTR_TEMPERATURE, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import const as c
from .calibration import Calibration, fit_heating_curve
from .controller import STOPPED, Inputs, Profile, clip, fan_change_allowed, new_state, step
from .sources import climate_temperature, same_device, to_celsius, to_stage, to_watts

_LOGGER = logging.getLogger(__name__)

type SplitPowerConfigEntry = ConfigEntry[SplitPowerCoordinator]

STORAGE_VERSION = 1
SAVE_EVERY = 5  # minutes
FAN_RETRY = 300  # seconds
NOT_ACCEPTED_AFTER = 15  # minutes
POWER_ZERO_AFTER = 10  # minutes
SOURCE_MISSING_AFTER = 10  # minutes
GAP_SAMPLES = 120  # minutes, how slowly the difference between two room sensors is learned
NO_VALUE = (None, STATE_UNAVAILABLE, STATE_UNKNOWN)


@dataclass
class Readings:
    """What the sources say in this minute. None means there is no usable value."""

    target: float | None = None
    current: float | None = None
    heating: bool = False
    hvac_action: str | None = None
    fan: str = ""
    room: float | None = None
    outdoor_only: bool = False
    failed: list[str] = field(default_factory=list)
    power: float | None = None
    outdoor: float | None = None
    stage: int = 0
    stage_estimated: bool = False
    day: bool = True
    climate_ok: bool = False


@dataclass
class Result:
    """What the entities show."""

    status: str = c.MONITORING
    readings: Readings = field(default_factory=Readings)
    reported: float | None = None
    state: dict[str, Any] = field(default_factory=dict)
    not_accepted: bool = False


def half_degree(value: float) -> float:
    """Round to the half degrees the unit understands."""
    return math.floor(value * 2 + 0.5) / 2


class SplitPowerCoordinator(DataUpdateCoordinator[Result]):
    """One air conditioner."""

    config_entry: SplitPowerConfigEntry

    def __init__(self, hass: HomeAssistant, entry: SplitPowerConfigEntry) -> None:
        super().__init__(hass, _LOGGER, name=c.DOMAIN, config_entry=entry, update_interval=timedelta(seconds=c.STEP_SECONDS))
        self.store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{c.DOMAIN}.{entry.entry_id}")
        self.enabled = False
        self.state: dict[str, Any] = new_state()
        self.held: dict[str, list[float]] = {}
        self.room_gap: dict[str, Any] = {}
        self.calibration: Calibration | None = None
        self.last_calibration: dict[str, Any] = {}
        self.last_step = 0
        self.ticks = 0
        self.stage = -1
        self.stage_ts = 0
        self.fan_call_ts = 0
        self.zero_minutes = 0
        self.missing: dict[str, int] = {}
        self.failed: dict[str, int] = {}
        self.seen: deque[float] = deque(maxlen=5)
        self.mismatch = 0
        self.log: deque[dict[str, Any]] = deque(maxlen=180)

    # --- configuration, read fresh every time so changes work without a reload ------------------
    # A reload would make the output unavailable for a moment, and the unit would stop.

    @property
    def climate(self) -> str:
        return self.config_entry.data[c.CONF_CLIMATE]

    def option(self, key: str, default: Any = None) -> Any:
        return self.config_entry.options.get(key, default)

    @property
    def profile(self) -> Profile:
        data = dict(self.option(c.CONF_PROFILE, {}))
        data["fan_quiet"] = self.option(c.CONF_FAN_QUIET, "auto")
        data["fan_strong"] = self.option(c.CONF_FAN_STRONG, "medium")
        return Profile.from_dict(data)

    def update_profile(self, values: dict[str, float], **sources: str) -> None:
        """Store new profile values. Takes effect with the next step."""
        options = {**self.config_entry.options, **sources}
        options[c.CONF_PROFILE] = {**self.option(c.CONF_PROFILE, {}), **values}
        self.hass.config_entries.async_update_entry(self.config_entry, options=options)

    # --- storage --------------------------------------------------------------------------------

    async def async_load(self) -> None:
        data = await self.store.async_load() or {}
        self.enabled = bool(data.get("enabled", False))
        self.state = {**new_state(), **data.get("state", {})}
        self.held = data.get("held", {})
        self.room_gap = data.get("room_gap", {})
        self.last_calibration = data.get("last_calibration", {})

    async def async_save(self) -> None:
        await self.store.async_save(
            {
                "enabled": self.enabled,
                "state": self.state,
                "held": self.held,
                "room_gap": self.room_gap,
                "last_calibration": self.last_calibration,
            }
        )

    # --- actions from entities --------------------------------------------------------------------

    async def async_set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        if not enabled and self.calibration and self.calibration.running:
            self._finish_calibration("aborted")
        await self.async_save()
        await self.async_refresh()

    async def async_start_calibration(self) -> None:
        if self.calibration and self.calibration.running:
            return
        r = self.data.readings
        reason = self._reason(r)
        if reason or r.room is None:
            raise ServiceValidationError(translation_domain=c.DOMAIN, translation_key="calibration_not_ready")
        if not self.option(c.CONF_SWITCH_FAN, True):
            raise ServiceValidationError(translation_domain=c.DOMAIN, translation_key="calibration_needs_fan")
        assert r.target is not None and r.outdoor is not None
        if abs(r.room - r.target) > 0.7 or not -3 <= r.outdoor <= 14:
            raise ServiceValidationError(translation_domain=c.DOMAIN, translation_key="calibration_conditions")
        prof = self.profile
        self.calibration = Calibration(prof.fan_quiet, prof.fan_strong)
        self.mismatch = 0
        self.seen.clear()
        await self.async_refresh()

    async def async_abort_calibration(self) -> None:
        if self.calibration and self.calibration.running:
            self._finish_calibration("aborted")
            await self.async_refresh()

    async def async_learn_curve(self) -> None:
        """Fit the heating curve to the recorder's history."""
        from .history import async_points

        try:
            points = await async_points(self.hass, self.option(c.CONF_POWER), self.option(c.CONF_OUTDOOR))
        except KeyError as err:
            raise HomeAssistantError(translation_domain=c.DOMAIN, translation_key="no_history") from err
        prof = self.profile
        curve = fit_heating_curve(points, prof.floor_strong)
        if curve is None:
            raise HomeAssistantError(translation_domain=c.DOMAIN, translation_key="no_history")
        curve["curve_cold"] = max(curve.get("curve_cold", prof.curve_cold), curve["curve_mild"])
        self.update_profile(curve, **{c.CONF_SOURCE_CURVE: c.HISTORY})
        await self.async_refresh()

    # --- reading ----------------------------------------------------------------------------------

    def _state(self, key: str) -> State | None:
        entity_id = self.option(key)
        return self.hass.states.get(entity_id) if entity_id else None

    def _hold(self, name: str, value: float | None, now: int, seconds: int) -> float | None:
        """Bridge short dropouts with the last good value."""
        if value is not None:
            self.held[name] = [value, now]
            return value
        last = self.held.get(name)
        return last[0] if last and now - last[1] <= seconds else None

    def _fresh(self, key: str, now: int, max_age: int) -> bool:
        """Too old? Values from the unit itself are not checked, they are only written on change."""
        state = self._state(key)
        if state is None or same_device(self.hass, self.climate, state.entity_id):
            return state is not None
        return now - state.last_reported.timestamp() <= max_age

    def _read_room_sensor(self, key: str, now: int) -> float | None:
        value = to_celsius(self._state(key)) if self._fresh(key, now, c.ROOM_MAX_AGE) else None
        if value is not None and not 0 < value < 45:
            value = None
        return self._hold(self.option(key), value, now, c.ROOM_HOLD)

    def _read_room(self, now: int) -> tuple[float | None, list[str]]:
        """Room temperature and the sensors that have failed."""
        keys = [key for key in (c.CONF_ROOM, c.CONF_ROOM_2) if self.option(key)]
        values = {key: self._read_room_sensor(key, now) for key in keys}
        failed = [key for key in keys if values[key] is None]
        first, second = values.get(c.CONF_ROOM), values.get(c.CONF_ROOM_2)
        room = first if first is not None else second
        if len(keys) == 2 and room is not None:
            # If one sensor fails, the other one stands in for it, shifted by the usual difference between
            # the two. Otherwise a cooler hallway would look like a sudden drop of the room temperature.
            gap = self._learn_gap(first, second, now)
            if first is None:
                assert second is not None
                first = second + gap
            elif second is None:
                second = first - gap
            share = self.option(c.CONF_ROOM_2_SHARE, c.DEFAULT_SHARE) / 100
            room = (1 - share) * first + share * second
        if room is not None:
            self.held["room"] = [room, now]
        return room, failed

    def _learn_gap(self, first: float | None, second: float | None, now: int) -> float:
        """How much warmer the first room sensor usually is than the second."""
        pair = [self.option(c.CONF_ROOM), self.option(c.CONF_ROOM_2)]
        if self.room_gap.get("pair") != pair:
            self.room_gap = {"pair": pair, "value": 0.0, "count": 0}
        gap = self.room_gap
        # A sensor that is stuck keeps its last value. Do not learn from it until it counts as failed.
        recent = all(self._fresh(key, now, c.ROOM_LEARN_AGE) for key in (c.CONF_ROOM, c.CONF_ROOM_2))
        if first is not None and second is not None and recent:
            gap["count"] = min(gap["count"] + 1, GAP_SAMPLES)
            gap["value"] += (first - second - gap["value"]) / gap["count"]
        return gap["value"]

    def _outdoor_only(self, r: Readings, now: int) -> bool:
        """No room temperature at all: may the unit heat by the outdoor temperature for now?"""
        room, outdoor = self.held.get("room"), self.held.get("outdoor")
        return (
            self.enabled
            and r.room is None
            and room is not None
            and now - room[1] <= c.OUTDOOR_ONLY_MAX
            and outdoor is not None
            and now - outdoor[1] <= c.OUTDOOR_ONLY_AGE
        )

    def _read_power(self, now: int) -> float | None:
        value = to_watts(self._state(c.CONF_POWER))
        if value is not None:
            value = max(value, 0.0)
            if not self._fresh(c.CONF_POWER, now, c.POWER_IDLE_MAX_AGE if value < c.IDLE_POWER else c.POWER_MAX_AGE):
                value = None
        return self._hold("power", value, now, c.POWER_HOLD)

    def _read_outdoor(self, now: int) -> float | None:
        value = to_celsius(self._state(c.CONF_OUTDOOR))
        # Mitsubishi units report -63.5 °C while they are off.
        if value is not None and not -40 < value < 50:
            value = None
        return self._hold("outdoor", value, now, c.OUTDOOR_HOLD)

    def _estimate_stage(self, power: float | None, fan: str) -> int:
        """Without a sensor for the running stage, guess it from the power."""
        prof = self.profile
        if power is None:
            return max(self.stage, 0)
        if power < 25:
            return 0
        if fan != prof.fan_quiet:
            return 3
        middle = (prof.floor_quiet + prof.floor_quiet_2) / 2
        if self.stage in (1, 2) and abs(power - middle) < 0.12 * middle:
            return self.stage
        return 1 if power < middle else 2

    def _read(self, now: int) -> Readings:
        r = Readings(day=not (night := self._state(c.CONF_NIGHT)) or night.state != STATE_ON)
        climate = self.hass.states.get(self.climate)
        if climate is not None and climate.state not in NO_VALUE:
            r.climate_ok = True
            r.heating = climate.state == HVACMode.HEAT
            r.hvac_action = climate.attributes.get(ATTR_HVAC_ACTION)
            r.fan = climate.attributes.get(ATTR_FAN_MODE) or ""
            r.current = climate_temperature(self.hass, climate, ATTR_CURRENT_TEMPERATURE)
            target = climate_temperature(self.hass, climate, ATTR_TEMPERATURE)
            r.target = None if target is None else half_degree(target)
        r.room, r.failed = self._read_room(now)
        r.power, r.outdoor = self._read_power(now), self._read_outdoor(now)
        r.outdoor_only = self._outdoor_only(r, now)
        stage = to_stage(self._state(c.CONF_STAGE))
        r.stage_estimated = stage is None
        r.stage = self._estimate_stage(r.power, r.fan) if stage is None else stage
        if r.stage != self.stage:
            self.stage, self.stage_ts = r.stage, now
        return r

    def _reason(self, r: Readings) -> str:
        """Why the controller cannot regulate, empty if it can."""
        if not r.climate_ok:
            return c.NO_CLIMATE
        if not r.heating or r.target is None:
            return c.NOT_HEATING
        if r.room is None and not r.outdoor_only:
            return c.NO_ROOM
        if r.power is None:
            return c.NO_POWER
        if self.zero_minutes >= POWER_ZERO_AFTER:
            return c.POWER_ZERO
        if r.outdoor is None:
            return c.NO_OUTDOOR
        return ""

    # --- one minute -------------------------------------------------------------------------------

    async def _async_update_data(self) -> Result:
        now = int(dt_util.utcnow().timestamp())
        r = self._read(now)
        # A refresh in between (switch, options) only updates the output. The controller's filters
        # count on one step per minute.
        full = now - self.last_step >= c.STEP_SECONDS - 10
        if full:
            self.last_step = now
            self.ticks += 1
            zero = r.power is not None and r.power < 3 and r.stage >= 1 and r.hvac_action == HVACAction.HEATING
            self.zero_minutes = self.zero_minutes + 1 if zero else 0
        reason = self._reason(r)

        measuring = self.calibration is not None and self.calibration.running
        if measuring:
            status, seen = await self._calibrate(r, reason, now, full)
        else:
            status, seen = await self._regulate(r, reason, now, full)
        if seen is None and r.room is not None:
            seen = half_degree(r.room)

        reported = None
        if seen is not None:
            # +0.1: some integrations cut off to half degrees, others round. Both end up at `seen`.
            # +0.01 now and then: ESPHome only gets values that change and would time out otherwise.
            reported = round(clip(seen, 5.0, 36.0) + 0.1 + 0.01 * (self.ticks // 2 % 2), 2)
        driving = status in (c.REGULATING, c.OUTDOOR_ONLY, c.CALIBRATING)
        if full:
            self._check_accepted(r, seen if driving else None)
            self._update_issues(r)
            self._remember(now, r, status, seen)
            if self.ticks % SAVE_EVERY == 0:
                await self.async_save()
        return Result(status, r, reported, self.state, self.mismatch >= NOT_ACCEPTED_AFTER)

    async def _regulate(self, r: Readings, reason: str, now: int, full: bool) -> tuple[str, float | None]:
        prof = self.profile
        running = c.OUTDOOR_ONLY if r.outdoor_only else c.REGULATING
        complete = None not in (r.target, r.power, r.outdoor) and (r.room is not None or r.outdoor_only)
        if full and r.climate_ok and complete:
            assert r.target is not None and r.power is not None and r.outdoor is not None
            if self.state["mode"] == STOPPED and now - self.state["ts"] > 90:
                # While Home Assistant restarts, the unit uses its own sensor and may start by itself. That does
                # not mean that stopping failed (which would block it for six hours), so begin to wait again.
                self.state["mode_ts"] = now
            self.state = step(
                Inputs(
                    ts=now,
                    target=r.target,
                    room=r.room,
                    power=r.power,
                    stage=r.stage,
                    fan=r.fan,
                    outdoor=r.outdoor,
                    enabled=self.enabled,
                    may_stop=self._may_stop(0.0 if r.room is None else r.room - r.target, r.outdoor),
                    day=r.day,
                    may_switch_fan=self.option(c.CONF_SWITCH_FAN, True),
                    reason=reason,
                ),
                self.state,
                prof,
            )
        if reason == c.NO_CLIMATE and self.enabled and self.state["active"] and now - self.state["ts"] <= c.CLIMATE_HOLD:
            # Restart of Home Assistant or a short dropout: keep the last command, a jump could stop the unit.
            return c.REGULATING, self._commanded()
        if reason:
            return reason, None
        if not self.enabled:
            return c.MONITORING, None
        if not self.state["active"] or "command" not in self.state:
            return running, None  # switched on between two steps
        if full and self.option(c.CONF_SWITCH_FAN, True):
            assert r.power is not None
            wanted = self.state["fan"]
            if fan_change_allowed(r.fan, wanted, r.power, r.stage, now - self.stage_ts, self.state["mode"], prof):
                await self._set_fan(wanted, now)
        return running, self._commanded()

    def _commanded(self) -> float | None:
        """The half degree the unit should see."""
        command = self.state.get("command")
        return None if command is None else math.floor(command * 2 + 1e-6) / 2

    def _may_stop(self, too_warm: float, outdoor: float) -> bool:
        if not self.option(c.CONF_ALLOW_STOP, True):
            return False
        limit = 0.3 if self.state["mode"] == STOPPED else 1.0
        return outdoor >= self.option(c.CONF_STOP_ABOVE, c.DEFAULT_STOP_ABOVE) or too_warm >= limit

    async def _set_fan(self, mode: str, now: int) -> None:
        if now - self.fan_call_ts < FAN_RETRY:
            return
        self.fan_call_ts = now
        try:
            await self.hass.services.async_call(
                CLIMATE_DOMAIN,
                SERVICE_SET_FAN_MODE,
                {ATTR_ENTITY_ID: self.climate, ATTR_FAN_MODE: mode},
                blocking=False,
            )
        except HomeAssistantError as err:
            _LOGGER.warning("Could not set the fan of %s to %s: %s", self.climate, mode, err)

    # --- measurement run --------------------------------------------------------------------------

    async def _calibrate(self, r: Readings, reason: str, now: int, full: bool) -> tuple[str, float | None]:
        cal = self.calibration
        assert cal is not None
        if reason in (c.NO_CLIMATE, c.NOT_HEATING, c.POWER_ZERO):
            self._finish_calibration(reason)
            return reason, None
        if self.mismatch >= NOT_ACCEPTED_AFTER:
            self._finish_calibration("not_accepted")
            return c.MONITORING, None
        if not full:
            return c.CALIBRATING, self.seen[-1] if self.seen else r.target
        offset, fan = cal.tick(r.power, r.stage, r.fan, r.room, r.target)
        if not cal.running:
            self._finish_calibration(cal.error)
            return (c.REGULATING if self.enabled else c.MONITORING), None
        if r.fan != fan and r.power is not None:
            found = cal.found.get("floor_strong")
            prof = replace(self.profile, floor_strong=found) if found else self.profile
            calm = fan_change_allowed(r.fan, fan, r.power, r.stage, now - self.stage_ts, "", prof)
            # The size of the unit is not known yet, so do not wait for a calm moment forever.
            if calm or cal.minutes >= 15:
                await self._set_fan(fan, now)
        return c.CALIBRATING, None if r.target is None else r.target + offset

    def _finish_calibration(self, error: str) -> None:
        cal = self.calibration
        assert cal is not None
        self.last_calibration = {"time": dt_util.utcnow().isoformat(), "error": error}
        if error:
            cal.phase, cal.error = "failed", error
        else:
            result = cal.result()
            self.last_calibration["result"] = result
            self.last_calibration["before"] = {k: getattr(self.profile, k) for k in result}
            self.update_profile(result, **{c.CONF_SOURCE_UNIT: c.MEASURED})
        self.mismatch = 0
        self.seen.clear()

    # --- supervision ------------------------------------------------------------------------------

    def _check_accepted(self, r: Readings, seen: float | None) -> None:
        """The unit shows the temperature it works with. It has to follow what we report."""
        if seen is None:
            self.seen.clear()
            self.mismatch = 0
            return
        self.seen.append(seen)
        if r.current is None or len(self.seen) < 3:
            return
        if min(abs(r.current - value) for value in self.seen) <= 0.6:
            self.mismatch = 0
        else:
            self.mismatch += 1

    def _update_issues(self, r: Readings) -> None:
        self._issue("not_accepted", self.mismatch >= NOT_ACCEPTED_AFTER)
        self._issue("power_zero", self.zero_minutes >= POWER_ZERO_AFTER)
        for key in (c.CONF_POWER, c.CONF_ROOM, c.CONF_OUTDOOR, c.CONF_STAGE, c.CONF_ROOM_2, c.CONF_NIGHT, c.CONF_CLIMATE):
            entity_id = self.climate if key == c.CONF_CLIMATE else self.option(key)
            gone = bool(entity_id) and self.hass.states.get(entity_id) is None
            self.missing[key] = self.missing.get(key, 0) + 1 if gone else 0
            self._issue(
                f"source_missing_{key}", self.missing[key] >= SOURCE_MISSING_AFTER, "source_missing", entity=entity_id or ""
            )
        for key in (c.CONF_ROOM, c.CONF_ROOM_2):
            failed = r.heating and key in r.failed and not self.missing[key]
            self.failed[key] = self.failed.get(key, 0) + 1 if failed else 0
            self._issue(
                f"room_failed_{key}",
                self.failed[key] >= SOURCE_MISSING_AFTER,
                "room_failed",
                entity=self.option(key) or "",
            )

    def _issue(self, name: str, active: bool, translation_key: str | None = None, **placeholders: str) -> None:
        issue_id = f"{name}_{self.config_entry.entry_id}"
        if not active:
            ir.async_delete_issue(self.hass, c.DOMAIN, issue_id)
            return
        ir.async_create_issue(
            self.hass,
            c.DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=translation_key or name,
            translation_placeholders={"name": self.config_entry.title, **placeholders},
        )

    def clear_issues(self) -> None:
        for issue_domain, issue_id in list(ir.async_get(self.hass).issues):
            if issue_domain == c.DOMAIN and issue_id.endswith(self.config_entry.entry_id):
                ir.async_delete_issue(self.hass, c.DOMAIN, issue_id)

    def _remember(self, now: int, r: Readings, status: str, seen: float | None) -> None:
        self.log.append(
            {
                "ts": now,
                "status": status,
                "target": r.target,
                "room": None if r.room is None else round(r.room, 2),
                "failed": r.failed,
                "current": r.current,
                "power": None if r.power is None else round(r.power, 1),
                "stage": r.stage,
                "fan": r.fan,
                "outdoor": r.outdoor,
                "seen": seen,
                "mode": self.state["mode"],
                "target_power": self.state.get("target_power"),
                "trim": self.state["trim"],
            }
        )
