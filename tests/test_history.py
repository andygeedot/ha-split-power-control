"""Heating curve from recorded values."""

from datetime import timedelta

import pytest
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

from custom_components.split_power_control.controller import Profile

from .helpers import OUTDOOR, POWER, STATUS, FakeUnit, setup


async def test_curve_from_history(recorder_mock, hass, freezer):
    freezer.move_to("2026-12-20 12:00:00+00:00")
    unit = FakeUnit(hass, freezer)
    entry = await setup(hass, unit)
    real = Profile(curve_at_4=300, curve_mild=20, curve_cold=60)
    start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0) - timedelta(days=20)
    hours = [(start + timedelta(hours=h), -4 + (h // 6) % 14) for h in range(19 * 24)]
    for entity_id, unit_name, kind, get in (
        (POWER, "W", "power", real.demand),
        (OUTDOOR, "°C", "temperature", float),
    ):
        async_import_statistics(
            hass,
            {
                "statistic_id": entity_id, "source": "recorder", "name": None, "unit_of_measurement": unit_name,
                "unit_class": kind, "has_sum": False, "mean_type": StatisticMeanType.ARITHMETIC,
            },
            [{"start": ts, "mean": get(t), "min": get(t), "max": get(t)} for ts, t in hours],
        )  # fmt: skip
    await async_wait_recording_done(hass)
    await hass.services.async_call("button", "press", {"entity_id": "button.ac_heating_curve_from_history"}, blocking=True)
    await hass.async_block_till_done()
    profile = entry.runtime_data.profile
    assert profile.curve_at_4 == pytest.approx(300, rel=0.05)
    assert profile.curve_mild == pytest.approx(20, rel=0.1)
    assert profile.curve_cold == pytest.approx(60, rel=0.1)
    assert hass.states.get(STATUS).attributes["heating_curve"] == "history"
