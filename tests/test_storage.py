"""Tests for the forecast kept in .storage across restarts."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gruenstromindex.api import (
    PREDICTION_URL,
    TOKEN_URL,
    parse_prediction,
)
from custom_components.gruenstromindex.coordinator import (
    STORAGE_SAVE_DELAY,
    STORAGE_VERSION,
    _to_stored,
    storage_key,
)

from .conftest import (
    FREE_TOKEN,
    NOW,
    ZIP,
    entity_id,
    fixture_hour_at,
    load_fixture,
    setup_entry,
    token_answer,
)


def _stored_fixture(forecast_changed: datetime | None = None) -> dict[str, Any]:
    """The fixture forecast as the integration stores it."""
    prediction = parse_prediction(
        ZIP, load_fixture("prediction_10117.json"), token_sent=True
    )
    return _to_stored(prediction, forecast_changed)


def _put(hass_storage: dict[str, Any], entry: MockConfigEntry, data: Any) -> None:
    key = storage_key(entry.entry_id)
    hass_storage[key] = {"version": STORAGE_VERSION, "key": key, "data": data}


def _answer_from_next_hour() -> dict[str, Any]:
    """An answer whose forecast only starts with the next hour."""
    data = load_fixture("prediction_10117.json")
    next_hour_ms = (NOW.replace(minute=0) + timedelta(hours=1)).timestamp() * 1000
    data["forecast"] = [
        hour for hour in data["forecast"] if hour["timeframe"]["start"] >= next_hour_ms
    ]
    return data


async def _flush_store(hass: HomeAssistant, frozen: FrozenDateTimeFactory) -> None:
    frozen.tick(timedelta(seconds=STORAGE_SAVE_DELAY + 1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_forecast_is_stored(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
    hass_storage: dict[str, Any],
) -> None:
    """Each fetched forecast is written to .storage, without any token."""
    await setup_entry(hass, mock_config_entry)
    await _flush_store(hass, frozen)

    stored = hass_storage[storage_key(mock_config_entry.entry_id)]["data"]
    assert stored == _stored_fixture(NOW)
    assert FREE_TOKEN not in json.dumps(stored)


async def test_restart_fills_current_hour_from_storage(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """After a restart a forecast without the current hour costs no values."""
    caplog.set_level(logging.DEBUG)
    _put(hass_storage, mock_config_entry, _stored_fixture())
    aioclient_mock.post(TOKEN_URL, json=token_answer())
    aioclient_mock.get(PREDICTION_URL, json=_answer_from_next_hour())
    await setup_entry(hass, mock_config_entry)

    state = hass.states.get(entity_id(hass, "sensor", "index"))
    assert float(state.state) == round(fixture_hour_at(NOW)["gsi"], 2)
    assert "Loaded the stored forecast" in caplog.text
    assert "keeping 1 hour(s) of the previous forecast" in caplog.text


async def test_stored_forecast_while_api_is_down(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
    hass_storage: dict[str, Any],
) -> None:
    """The stored forecast is shown when the API fails at startup."""
    _put(hass_storage, mock_config_entry, _stored_fixture())
    aioclient_mock.post(TOKEN_URL, json=token_answer())
    aioclient_mock.get(PREDICTION_URL, status=500)
    await setup_entry(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert mock_config_entry.runtime_data.coordinator.using_previous_forecast
    state = hass.states.get(entity_id(hass, "sensor", "index"))
    assert float(state.state) == round(fixture_hour_at(NOW)["gsi"], 2)


async def test_forecast_changed_survives_a_restart(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
    hass_storage: dict[str, Any],
) -> None:
    """The same forecast after a restart keeps the stored time of change."""
    earlier = NOW - timedelta(hours=5)
    _put(hass_storage, mock_config_entry, _stored_fixture(earlier))
    await setup_entry(hass, mock_config_entry)

    state = hass.states.get(entity_id(hass, "sensor", "forecast_changed"))
    assert state.state == earlier.isoformat()


@pytest.mark.parametrize(
    "value",
    [None, "not a time", "2026-11-26T08:30:00", 5, "missing"],
)
async def test_unknown_forecast_changed_after_a_restart(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
    hass_storage: dict[str, Any],
    value: Any,
) -> None:
    """Without a readable stored time (0.1.0-rc.2 stores none) it stays unknown.

    It stays unknown until the forecast changes, as the time of the last
    change is not known.
    """
    stored = _stored_fixture()
    if value == "missing":
        del stored["forecast_changed"]
    else:
        stored["forecast_changed"] = value
    _put(hass_storage, mock_config_entry, stored)
    await setup_entry(hass, mock_config_entry)

    state = hass.states.get(entity_id(hass, "sensor", "forecast_changed"))
    assert state.state == STATE_UNKNOWN
    assert mock_config_entry.runtime_data.coordinator.forecast_changed is None


@pytest.mark.parametrize(
    "data",
    [
        {"hours": []},
        {"zip_code": ZIP},
        {**_stored_fixture(), "hours": [{"start": "not a time"}]},
        {**_stored_fixture(), "hours": None},
    ],
)
async def test_broken_stored_forecast_is_ignored(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
    data: dict[str, Any],
) -> None:
    """Unreadable stored data is skipped and the forecast fetched as usual."""
    caplog.set_level(logging.DEBUG)
    _put(hass_storage, mock_config_entry, data)
    await setup_entry(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert "Ignoring the stored forecast" in caplog.text


async def test_removing_the_entry_deletes_the_stored_forecast(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
    hass_storage: dict[str, Any],
) -> None:
    """Nothing of a removed entry stays in .storage."""
    await setup_entry(hass, mock_config_entry)
    await _flush_store(hass, frozen)
    key = storage_key(mock_config_entry.entry_id)
    assert key in hass_storage

    await hass.config_entries.async_remove(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert key not in hass_storage
