"""Tests for the binary sensors "green now" (with its threshold) and "greenest now"."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.number import (
    ATTR_VALUE,
    SERVICE_SET_VALUE,
)
from homeassistant.components.number import (
    DOMAIN as NUMBER_DOMAIN,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant, State
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    mock_restore_cache_with_extra_data,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from .conftest import NOW, entity_id, fixture_hour_at, setup_entry


async def test_green_now_follows_threshold(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """On from the threshold on; a new threshold applies at once."""
    await setup_entry(hass, mock_config_entry)
    gsi = round(fixture_hour_at(NOW)["gsi"], 2)
    green = entity_id(hass, "binary_sensor", "green_now")
    threshold = entity_id(hass, "number", "threshold")

    assert hass.states.get(threshold).state == "50.0"
    state = hass.states.get(green)
    assert state.state == (STATE_ON if gsi >= 50 else STATE_OFF)
    assert state.attributes["gsi"] == gsi
    assert state.attributes["threshold"] == 50

    for value, expected in ((gsi + 1, STATE_OFF), (gsi, STATE_ON), (0, STATE_ON)):
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {ATTR_ENTITY_ID: threshold, ATTR_VALUE: value},
            blocking=True,
        )
        state = hass.states.get(green)
        assert state.state == expected, value
        assert state.attributes["threshold"] == value
        assert float(hass.states.get(threshold).state) == value


async def test_threshold_restored(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """The threshold survives a restart and the binary sensor uses it."""
    threshold = "number.grunstromindex_berlin_green_threshold"
    mock_restore_cache_with_extra_data(
        hass,
        (
            (
                State(threshold, "100.0"),
                {
                    "native_value": 100.0,
                    "native_min_value": 0,
                    "native_max_value": 100,
                    "native_step": 1,
                    "native_unit_of_measurement": None,
                },
            ),
        ),
    )
    await setup_entry(hass, mock_config_entry)

    assert entity_id(hass, "number", "threshold") == threshold
    assert hass.states.get(threshold).state == "100.0"
    state = hass.states.get(entity_id(hass, "binary_sensor", "green_now"))
    assert state.state == STATE_OFF
    assert state.attributes["threshold"] == 100


async def test_unavailable_after_forecast_end(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Without the current hour the binary sensor is unavailable.

    The threshold is a setting and stays available.
    """
    await setup_entry(hass, mock_config_entry)
    later = NOW + timedelta(days=6)
    frozen.move_to(later)
    async_fire_time_changed(hass, later)
    await hass.async_block_till_done()

    for key in ("green_now", "greenest_now"):
        state = hass.states.get(entity_id(hass, "binary_sensor", key))
        assert state.state == STATE_UNAVAILABLE, key
    assert hass.states.get(entity_id(hass, "number", "threshold")).state == "50.0"


async def _move_to(
    hass: HomeAssistant, frozen: FrozenDateTimeFactory, when: datetime
) -> None:
    frozen.move_to(when)
    async_fire_time_changed(hass, when)
    await hass.async_block_till_done()


async def test_greenest_now(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """On while no hour of the next 24 hours beats the current one.

    In the fixture 13:00 to 17:00 UTC share the top index 51.3; 17:00 has
    36.1 and the top value comes back at 21:00. The switch to the new hour
    happens one second past the hour, with the other sensors.
    """
    await setup_entry(hass, mock_config_entry)
    greenest = entity_id(hass, "binary_sensor", "greenest_now")
    state = hass.states.get(greenest)
    assert state.state == STATE_ON
    assert state.attributes["gsi"] == 51.3
    assert state.attributes["best_gsi_24h"] == 51.3

    await _move_to(hass, frozen, datetime(2026, 11, 26, 16, 59, tzinfo=UTC))
    assert hass.states.get(greenest).state == STATE_ON

    await _move_to(hass, frozen, datetime(2026, 11, 26, 17, 0, 1, tzinfo=UTC))
    state = hass.states.get(greenest)
    assert state.state == STATE_OFF
    assert state.attributes["gsi"] == 36.1
    assert state.attributes["best_gsi_24h"] == 51.3


async def test_greenest_now_unknown_in_last_hour(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """In the last hour of the forecast there is nothing to compare with."""
    await setup_entry(hass, mock_config_entry)
    await _move_to(hass, frozen, datetime(2026, 11, 30, 22, 30, tzinfo=UTC))

    state = hass.states.get(entity_id(hass, "binary_sensor", "greenest_now"))
    assert state.state == STATE_UNKNOWN
    assert state.attributes["gsi"] is not None
    assert state.attributes["best_gsi_24h"] is None
