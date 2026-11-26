"""Tests for fetching: free and own token, failures, keeping the forecast."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gruenstromindex.api import PREDICTION_URL, TOKEN_URL
from custom_components.gruenstromindex.const import CONF_TOKEN, UPDATE_INTERVAL

from .conftest import (
    FREE_TOKEN,
    NOW,
    OWN_TOKEN,
    ZIP,
    anonymous_prediction,
    entity_id,
    fixture_hour_at,
    load_fixture,
    prediction_calls,
    setup_entry,
    token_answer,
)


def _token_calls(aioclient_mock: AiohttpClientMocker) -> int:
    return sum(1 for call in aioclient_mock.mock_calls if str(call[1]) == TOKEN_URL)


async def _next_update(hass: HomeAssistant, frozen: FrozenDateTimeFactory) -> None:
    frozen.tick(UPDATE_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def _forecast_from(start: datetime) -> dict[str, Any]:
    """The fixture answer without the hours before ``start``."""
    data = load_fixture("prediction_10117.json")
    data["forecast"] = [
        hour
        for hour in data["forecast"]
        if hour["timeframe"]["start"] >= start.timestamp() * 1000
    ]
    return data


async def test_free_token_is_reused(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """One free token serves all hourly fetches until shortly before expiry."""
    await setup_entry(hass, mock_config_entry)
    await _next_update(hass, frozen)

    assert _token_calls(mock_api) == 1
    assert [url.query["token"] for url in prediction_calls(mock_api)] == [
        FREE_TOKEN,
        FREE_TOKEN,
    ]


async def test_free_token_renewed_before_expiry(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """A token that expires within a day is replaced."""
    aioclient_mock.post(TOKEN_URL, json=token_answer(NOW + timedelta(hours=20)))
    aioclient_mock.get(PREDICTION_URL, json=load_fixture("prediction_10117.json"))
    await setup_entry(hass, mock_config_entry)
    await _next_update(hass, frozen)

    assert _token_calls(aioclient_mock) == 2


async def test_free_token_dropped_when_ignored(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """If the API answers anonymously, the next fetch gets a new token."""
    aioclient_mock.post(TOKEN_URL, json=token_answer())
    aioclient_mock.get(PREDICTION_URL, json=anonymous_prediction())
    await setup_entry(hass, mock_config_entry)
    await _next_update(hass, frozen)

    assert _token_calls(aioclient_mock) == 2


async def test_no_free_token_fetches_anonymously(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """A failing token request does not stop the update."""
    aioclient_mock.post(TOKEN_URL, status=500)
    aioclient_mock.get(PREDICTION_URL, json=anonymous_prediction())
    await setup_entry(hass, mock_config_entry)

    (url,) = prediction_calls(aioclient_mock)
    assert "token" not in url.query
    assert hass.states.get(entity_id(hass, "sensor", "index")).state != (
        STATE_UNAVAILABLE
    )


async def test_own_token(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The own token is used and no free one is fetched."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry, options={CONF_TOKEN: OWN_TOKEN}
    )
    await setup_entry(hass, mock_config_entry)

    assert _token_calls(mock_api) == 0
    (url,) = prediction_calls(mock_api)
    assert url.query["token"] == OWN_TOKEN
    assert "did not accept the token" not in caplog.text


async def test_own_token_ignored_warns_once(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An own token the API ignores is logged once, not every hour."""
    aioclient_mock.get(PREDICTION_URL, json=anonymous_prediction())
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry, options={CONF_TOKEN: OWN_TOKEN}
    )
    await setup_entry(hass, mock_config_entry)
    await _next_update(hass, frozen)

    assert caplog.text.count("did not accept the token") == 1

    # Accepted again: a later rejection is reported again.
    aioclient_mock.clear_requests()
    aioclient_mock.get(PREDICTION_URL, json=load_fixture("prediction_10117.json"))
    await _next_update(hass, frozen)
    aioclient_mock.clear_requests()
    aioclient_mock.get(PREDICTION_URL, json=anonymous_prediction())
    await _next_update(hass, frozen)

    assert caplog.text.count("did not accept the token") == 2


async def test_failed_update_keeps_forecast(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """While the old forecast covers the hour, failures keep the values."""
    caplog.set_level(logging.INFO)
    await setup_entry(hass, mock_config_entry)
    coordinator = mock_config_entry.runtime_data.coordinator
    index = entity_id(hass, "sensor", "index")

    mock_api.clear_requests()
    mock_api.get(PREDICTION_URL, status=500)
    await _next_update(hass, frozen)
    await _next_update(hass, frozen)

    assert hass.states.get(index).state != STATE_UNAVAILABLE
    assert coordinator.using_previous_forecast
    assert caplog.text.count("keeping the previous forecast") == 1

    mock_api.clear_requests()
    mock_api.get(PREDICTION_URL, json=load_fixture("prediction_10117.json"))
    await _next_update(hass, frozen)

    assert not coordinator.using_previous_forecast
    assert "Updates work again" in caplog.text


async def test_failed_update_without_usable_forecast(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Past the end of the old forecast a failure makes entities unavailable."""
    await setup_entry(hass, mock_config_entry)
    mock_api.clear_requests()
    mock_api.get(PREDICTION_URL, status=500)

    frozen.tick(timedelta(days=6))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert not mock_config_entry.runtime_data.coordinator.last_update_success
    assert hass.states.get(entity_id(hass, "sensor", "index")).state == (
        STATE_UNAVAILABLE
    )


async def test_forecast_without_current_hour_keeps_previous_hour(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A new forecast that starts after the current hour costs no values.

    The current hour comes from the previous forecast until the new one
    starts.
    """
    caplog.set_level(logging.DEBUG)
    await setup_entry(hass, mock_config_entry)
    index = entity_id(hass, "sensor", "index")

    # The next fetch runs at 14:30 and gets a forecast from 15:00 on.
    fetch_time = NOW + UPDATE_INTERVAL
    new_start = fetch_time.replace(minute=0) + timedelta(hours=1)
    mock_api.clear_requests()
    mock_api.get(PREDICTION_URL, json=_forecast_from(new_start))
    await _next_update(hass, frozen)

    state = hass.states.get(index)
    assert float(state.state) == round(fixture_hour_at(fetch_time)["gsi"], 2)
    assert "keeping 1 hour(s) of the previous forecast" in caplog.text
    hours = mock_config_entry.runtime_data.coordinator.data.hours
    assert [hour.start for hour in hours[:2]] == [
        fetch_time.replace(minute=0),
        new_start,
    ]


async def test_first_forecast_without_current_hour(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Without a previous forecast the values come when the new one starts."""
    caplog.set_level(logging.DEBUG)
    new_start = NOW.replace(minute=0) + timedelta(hours=1)
    aioclient_mock.post(TOKEN_URL, json=token_answer())
    aioclient_mock.get(PREDICTION_URL, json=_forecast_from(new_start))
    await setup_entry(hass, mock_config_entry)
    index = entity_id(hass, "sensor", "index")

    assert hass.states.get(index).state == STATE_UNAVAILABLE
    assert "keeping 0 hour(s) of the previous forecast" in caplog.text

    tick = new_start + timedelta(seconds=1)
    frozen.move_to(tick)
    async_fire_time_changed(hass, tick)
    await hass.async_block_till_done()

    state = hass.states.get(index)
    assert float(state.state) == round(fixture_hour_at(tick)["gsi"], 2)


async def test_log_does_not_name_the_zip_code(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Log lines name the entry, not the zip code: users paste logs into issues."""
    caplog.set_level(logging.DEBUG)
    aioclient_mock.post(TOKEN_URL, json=token_answer())
    aioclient_mock.get(PREDICTION_URL, json=load_fixture("prediction_10117.json"))
    await setup_entry(hass, mock_config_entry)
    aioclient_mock.clear_requests()
    aioclient_mock.get(PREDICTION_URL, json=load_fixture("unknown_zip.json"))
    await _next_update(hass, frozen)

    ours = [
        record.getMessage()
        for record in caplog.records
        if record.name.startswith("custom_components.gruenstromindex")
    ]
    assert any("Update failed" in line for line in ours)
    assert any(mock_config_entry.entry_id in line for line in ours)
    assert not [line for line in ours if ZIP in line]
