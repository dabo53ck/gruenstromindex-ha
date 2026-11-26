"""Tests for the binary sensor "green now" and its threshold."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.number import (
    ATTR_VALUE,
    SERVICE_SET_VALUE,
)
from homeassistant.components.number import (
    DOMAIN as NUMBER_DOMAIN,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON, STATE_UNAVAILABLE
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

    green = hass.states.get(entity_id(hass, "binary_sensor", "green_now"))
    assert green.state == STATE_UNAVAILABLE
    assert hass.states.get(entity_id(hass, "number", "threshold")).state == "50.0"
