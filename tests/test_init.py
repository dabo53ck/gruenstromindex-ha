"""Tests for setting up and unloading an entry, and the hourly refresh."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gruenstromindex.api import PREDICTION_URL, TOKEN_URL
from custom_components.gruenstromindex.const import DOMAIN

from .conftest import (
    NOW,
    ZIP,
    entity_id,
    fixture_hour_at,
    prediction_calls,
    setup_entry,
    token_answer,
)


async def test_setup_and_unload(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """One service device with all entities; unloading works."""
    await setup_entry(hass, mock_config_entry)
    assert mock_config_entry.state is ConfigEntryState.LOADED

    (device,) = dr.async_entries_for_config_entry(
        dr.async_get(hass), mock_config_entry.entry_id
    )
    assert device.identifiers == {(DOMAIN, ZIP)}
    assert device.name == "GrünstromIndex Berlin"
    assert device.manufacturer == "STROMDAO GmbH"
    assert device.entry_type is dr.DeviceEntryType.SERVICE
    entities = er.async_entries_for_config_entry(
        er.async_get(hass), mock_config_entry.entry_id
    )
    assert sorted(entity.unique_id for entity in entities) == sorted(
        f"{ZIP}_{key}"
        for key in (
            "index",
            "co2_green",
            "co2_standard",
            "solar_subindex",
            "greenest_hour_today",
            "greenest_hour_24h",
            "green_now",
            "greenest_now",
            "threshold",
            "forecast_changed",
        )
    )
    assert all(entity.device_id == device.id for entity in entities)

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED


async def test_setup_retry_when_api_down(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Without a first forecast the setup is retried later."""
    aioclient_mock.post(TOKEN_URL, json=token_answer())
    aioclient_mock.get(PREDICTION_URL, status=503)

    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_values_follow_the_hour_without_fetching(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """On the full hour the entities show the next hour of the forecast."""
    # 16:00-17:00 UTC and 17:00-18:00 UTC differ in the fixture.
    before = NOW.replace(hour=16, minute=30)
    frozen.move_to(before)
    await setup_entry(hass, mock_config_entry)
    index = entity_id(hass, "sensor", "index")
    assert float(hass.states.get(index).state) == fixture_hour_at(before)["gsi"]

    # The entities switch one second past the hour (17:00:01), before the
    # next hourly fetch (17:30).
    on_the_hour = before + timedelta(minutes=30)
    frozen.move_to(on_the_hour)
    async_fire_time_changed(hass, on_the_hour)
    await hass.async_block_till_done()
    assert float(hass.states.get(index).state) == fixture_hour_at(before)["gsi"]

    next_hour = on_the_hour + timedelta(seconds=1)
    frozen.move_to(next_hour)
    async_fire_time_changed(hass, next_hour)
    await hass.async_block_till_done()

    new = float(hass.states.get(index).state)
    assert new == round(fixture_hour_at(next_hour)["gsi"], 2)
    assert new != fixture_hour_at(before)["gsi"]
    assert len(prediction_calls(mock_api)) == 1
