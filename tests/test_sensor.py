"""Tests for the sensors."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import (
    ATTR_ATTRIBUTION,
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gruenstromindex.api import PREDICTION_URL, TOKEN_URL
from custom_components.gruenstromindex.const import ATTRIBUTION

from .conftest import (
    NOW,
    entity_id,
    fixture_hour_at,
    fixture_hours,
    load_fixture,
    setup_entry,
    token_answer,
)

pytestmark = pytest.mark.usefixtures("berlin_time")


def _iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, UTC).isoformat()


def _greenest(now: datetime, end: datetime) -> dict[str, Any] | None:
    """The expected greenest fixture hour starting after ``now``, before ``end``."""
    now_ms, end_ms = now.timestamp() * 1000, end.timestamp() * 1000
    hours = [
        hour for hour in fixture_hours() if now_ms < hour["timeframe"]["start"] < end_ms
    ]
    hours.sort(key=lambda hour: hour["timeframe"]["start"])
    return max(hours, key=lambda hour: round(hour["gsi"], 2)) if hours else None


def _same_index(now: datetime, end: datetime, best: dict[str, Any]) -> tuple[int, str]:
    """Expected count and end of the run of hours with the index of ``best``."""
    now_ms, end_ms = now.timestamp() * 1000, end.timestamp() * 1000
    hours = sorted(
        (h for h in fixture_hours() if now_ms < h["timeframe"]["start"] < end_ms),
        key=lambda hour: hour["timeframe"]["start"],
    )
    gsi = round(best["gsi"], 2)
    until = best["timeframe"]["end"]
    for hour in hours:
        if hour["timeframe"]["start"] == until and round(hour["gsi"], 2) == gsi:
            until = hour["timeframe"]["end"]
    return sum(round(hour["gsi"], 2) == gsi for hour in hours), _iso(until)


async def test_current_hour_values(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Index, CO2 and solar sub-index show the current hour of the forecast."""
    await setup_entry(hass, mock_config_entry)
    hour = fixture_hour_at(NOW)

    index = hass.states.get(entity_id(hass, "sensor", "index"))
    assert float(index.state) == round(hour["gsi"], 2)
    assert index.attributes[ATTR_ATTRIBUTION] == ATTRIBUTION
    assert index.attributes["ewind"] == hour["ewind"]
    assert index.attributes["esolar"] == hour["esolar"]
    forecast = index.attributes["forecast"]
    assert forecast[0] == {
        "start": _iso(hour["timeframe"]["start"]),
        "end": _iso(hour["timeframe"]["end"]),
        "gsi": round(hour["gsi"], 2),
        "co2_green": hour["co2_g_oekostrom"],
        "co2_standard": hour["co2_g_standard"],
    }
    # From the current hour on; the fixture starts one hour earlier.
    assert len(forecast) == len(fixture_hours()) - 1

    green = hass.states.get(entity_id(hass, "sensor", "co2_green"))
    assert int(green.state) == hour["co2_g_oekostrom"]
    assert green.attributes[ATTR_UNIT_OF_MEASUREMENT] == "gCO2eq/kWh"
    standard = hass.states.get(entity_id(hass, "sensor", "co2_standard"))
    assert int(standard.state) == hour["co2_g_standard"]
    solar = hass.states.get(entity_id(hass, "sensor", "solar_subindex"))
    assert int(solar.state) == hour["sci"]


async def test_forecast_not_recorded(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """The long forecast attribute is kept out of the database."""
    await setup_entry(hass, mock_config_entry)
    state = hass.states.get(entity_id(hass, "sensor", "index"))
    assert "forecast" in state.attributes
    # How the recorder learns which attributes to skip.
    platform_entity = hass.data["entity_components"]["sensor"].get_entity(
        state.entity_id
    )
    assert "forecast" in platform_entity._unrecorded_attributes


async def test_co2_standard_missing(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """co2_g_standard is null at times: the sensor is unknown then."""
    data = load_fixture("prediction_10117.json")
    for hour in data["forecast"]:
        hour["co2_g_standard"] = None
    aioclient_mock.post(TOKEN_URL, json=token_answer())
    aioclient_mock.get(PREDICTION_URL, json=data)
    await setup_entry(hass, mock_config_entry)

    state = hass.states.get(entity_id(hass, "sensor", "co2_standard"))
    assert state.state == STATE_UNKNOWN


@pytest.mark.parametrize(
    "now",
    [
        NOW,  # 14:30 in Berlin
        datetime(2026, 11, 26, 22, 30, tzinfo=UTC),  # 23:30: no hour left today
        datetime(2026, 11, 27, 6, 5, tzinfo=UTC),
    ],
)
async def test_greenest_hours(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
    now: datetime,
) -> None:
    """Greenest coming hour until local midnight and in the next 24 hours."""
    frozen.move_to(now)
    await setup_entry(hass, mock_config_entry)
    hour_start = now.replace(minute=0, second=0, microsecond=0)
    berlin = ZoneInfo("Europe/Berlin")
    midnight = datetime.combine(
        now.astimezone(berlin).date() + timedelta(days=1), time(), berlin
    )

    for key, end in (
        ("greenest_hour_today", midnight),
        ("greenest_hour_24h", hour_start + timedelta(hours=25)),
    ):
        expected = _greenest(now, end)
        state = hass.states.get(entity_id(hass, "sensor", key))
        if expected is None:
            assert state.state == STATE_UNKNOWN, key
            assert "gsi" not in state.attributes
            continue
        assert state.state == _iso(expected["timeframe"]["start"]), key
        assert state.attributes["gsi"] == round(expected["gsi"], 2)
        assert state.attributes["end"] == _iso(expected["timeframe"]["end"])
        count, until = _same_index(now, end, expected)
        assert state.attributes["same_index_hours"] == count, key
        assert state.attributes["same_index_until"] == until, key


async def test_greenest_hour_plateau(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """The fixture repeats its top index 51.3 for many hours.

    The earliest of them wins; the attributes count all of them in the
    window and give the end of the first unbroken run (14:00 to 17:00 UTC).
    """
    await setup_entry(hass, mock_config_entry)

    for key, count in (("greenest_hour_today", 5), ("greenest_hour_24h", 20)):
        state = hass.states.get(entity_id(hass, "sensor", key))
        assert state.state == "2026-11-26T14:00:00+00:00", key
        assert state.attributes["gsi"] == 51.3
        assert state.attributes["end"] == "2026-11-26T15:00:00+00:00"
        assert state.attributes["same_index_hours"] == count, key
        assert state.attributes["same_index_until"] == "2026-11-26T17:00:00+00:00"


async def test_greenest_hour_moves_on_when_it_starts(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Once the greenest hour starts, the sensor shows the next one.

    A time trigger on the sensor still fires at the start of that hour: the
    sensor moves on one second later.
    """
    greenest = datetime(2026, 11, 26, 18, 0, tzinfo=UTC)
    data = load_fixture("prediction_10117.json")
    for hour in data["forecast"]:
        if hour["timeframe"]["start"] == greenest.timestamp() * 1000:
            hour["gsi"] = 90.0
    aioclient_mock.post(TOKEN_URL, json=token_answer())
    aioclient_mock.get(PREDICTION_URL, json=data)
    await setup_entry(hass, mock_config_entry)
    sensor = entity_id(hass, "sensor", "greenest_hour_24h")
    assert hass.states.get(sensor).state == greenest.isoformat()

    calls = async_mock_service(hass, "test", "automation")
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "triggers": [{"trigger": "time", "at": sensor}],
                "actions": [{"action": "test.automation"}],
            }
        },
    )

    # Step in front of the hour first, so only the trigger is due at 18:00:00.
    for when in (greenest - timedelta(minutes=30), greenest):
        frozen.move_to(when)
        async_fire_time_changed(hass, when)
        await hass.async_block_till_done()
    assert len(calls) == 1
    assert hass.states.get(sensor).state == greenest.isoformat()

    after = greenest + timedelta(seconds=1)
    frozen.move_to(after)
    async_fire_time_changed(hass, after)
    await hass.async_block_till_done()
    expected = _greenest(after, greenest + timedelta(hours=25))
    assert expected is not None
    state = hass.states.get(sensor)
    assert state.state == _iso(expected["timeframe"]["start"])
    assert datetime.fromisoformat(state.state) > after


async def test_unavailable_after_forecast_end(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Past the end of the forecast the hour sensors are unavailable."""
    await setup_entry(hass, mock_config_entry)
    later = NOW + timedelta(days=6)
    frozen.move_to(later)
    async_fire_time_changed(hass, later)
    await hass.async_block_till_done()

    for key in (
        "index",
        "co2_green",
        "co2_standard",
        "solar_subindex",
        "greenest_hour_today",
        "greenest_hour_24h",
    ):
        state = hass.states.get(entity_id(hass, "sensor", key))
        assert state.state == STATE_UNAVAILABLE, key
