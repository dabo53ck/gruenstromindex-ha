"""Tests for the diagnostics download."""

from __future__ import annotations

import json
from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.gruenstromindex.const import CONF_TOKEN
from custom_components.gruenstromindex.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import CITY, FREE_TOKEN, NOW, OWN_TOKEN, ZIP, setup_entry


async def test_diagnostics_redacts_location_and_token(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    hass_client: ClientSessionGenerator,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Zip code, city and tokens never appear; the summary does."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry, options={CONF_TOKEN: OWN_TOKEN}
    )
    await setup_entry(hass, mock_config_entry)

    result = await get_diagnostics_for_config_entry(
        hass, hass_client, mock_config_entry
    )

    text = json.dumps(result)
    for secret in (ZIP, CITY, OWN_TOKEN, FREE_TOKEN):
        assert secret not in text
    assert result["own_token"] is True
    assert result["token_accepted"] is True
    assert result["last_update_success"] is True
    assert result["using_previous_forecast"] is False
    assert result["threshold"] == 50
    assert result["forecast"]["hours"] == 107
    assert result["forecast"]["changed"] == NOW.isoformat()
    assert result["forecast"]["current_hour"]["start"] == (
        NOW.replace(minute=0).isoformat()
    )


async def test_diagnostics_without_current_hour(
    hass: HomeAssistant,
    frozen: FrozenDateTimeFactory,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Past the end of the forecast there is no current hour."""
    await setup_entry(hass, mock_config_entry)
    frozen.move_to(NOW + timedelta(days=6))

    # Called directly: the HTTP login of hass_client expires after 30 minutes.
    result = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    assert result["own_token"] is False
    assert result["forecast"]["current_hour"] is None
