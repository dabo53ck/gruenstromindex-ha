"""Shared fixtures for the GrünstromIndex tests."""

from __future__ import annotations

import json
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gruenstromindex.api import PREDICTION_URL, TOKEN_URL
from custom_components.gruenstromindex.const import CONF_CITY, CONF_ZIP_CODE, DOMAIN

FIXTURES = Path(__file__).parent / "fixtures"

ZIP = "10117"
CITY = "Berlin"
ENTRY_ID = "01JGRUENSTROMINDEXTEST0000"
FREE_TOKEN = "free-test-token"
OWN_TOKEN = "own-test-token"
# Inside the forecast of prediction_10117.json (12:00 UTC to 4.5 days later).
NOW = datetime(2026, 11, 26, 13, 30, tzinfo=UTC)


def load_fixture(name: str) -> Any:
    """Return a JSON fixture (real API answers, see fixtures/README.md)."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def anonymous_prediction() -> dict[str, Any]:
    """The forecast as the API sends it when it ignores the token."""
    data: dict[str, Any] = load_fixture("prediction_10117.json")
    data["provisioning"] = load_fixture("provisioning_anonymous.json")["provisioning"]
    return data


def token_answer(expires: datetime = NOW + timedelta(days=7)) -> dict[str, Any]:
    """Answer of the token endpoint."""
    return {"token": FREE_TOKEN, "expires": int(expires.timestamp() * 1000)}


@pytest.fixture(autouse=True)
def _auto_enable_custom_integrations(
    enable_custom_integrations: None,
) -> Generator[None]:
    """Enable loading of the custom component in every test."""
    yield


@pytest.fixture
def frozen(freezer: FrozenDateTimeFactory) -> FrozenDateTimeFactory:
    """Freeze the time at NOW, inside the fixture forecast."""
    freezer.move_to(NOW)
    return freezer


@pytest.fixture
async def berlin_time(hass: HomeAssistant) -> None:
    """Use the time zone of the zip codes (tests default to US/Pacific)."""
    await hass.config.async_set_time_zone("Europe/Berlin")


@pytest.fixture
def mock_api(aioclient_mock: AiohttpClientMocker) -> AiohttpClientMocker:
    """Answer the token and the prediction endpoint with real answers."""
    aioclient_mock.post(TOKEN_URL, json=token_answer())
    aioclient_mock.get(PREDICTION_URL, json=load_fixture("prediction_10117.json"))
    return aioclient_mock


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """A config entry for zip code 10117."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=f"{CITY} ({ZIP})",
        unique_id=ZIP,
        data={CONF_ZIP_CODE: ZIP, CONF_CITY: CITY},
        entry_id=ENTRY_ID,
    )


async def setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Add (unless already added) and set up a config entry."""
    if hass.config_entries.async_get_entry(entry.entry_id) is None:
        entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def prediction_calls(aioclient_mock: AiohttpClientMocker) -> list[Any]:
    """URLs of the prediction requests made so far."""
    return [
        call[1]
        for call in aioclient_mock.mock_calls
        if str(call[1]).startswith(PREDICTION_URL)
    ]


def entity_id(hass: HomeAssistant, platform: str, key: str) -> str:
    """Entity ID of the entity ``key`` (looked up by its unique ID)."""
    result = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{ZIP}_{key}")
    assert result is not None, f"{platform} {key} not registered"
    return result


def fixture_hours() -> list[dict[str, Any]]:
    """The hours of prediction_10117.json as sent by the API."""
    return list(load_fixture("prediction_10117.json")["forecast"])


def fixture_hour_at(when: datetime) -> dict[str, Any]:
    """The fixture hour that contains ``when``."""
    ms = when.timestamp() * 1000
    (hour,) = (
        item
        for item in fixture_hours()
        if item["timeframe"]["start"] <= ms < item["timeframe"]["end"]
    )
    return hour
