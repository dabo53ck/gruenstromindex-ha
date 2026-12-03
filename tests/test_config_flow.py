"""Tests for the config and options flow."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gruenstromindex.api import (
    PREDICTION_URL,
    REFERENCE_ZIP,
    TOKEN_URL,
)
from custom_components.gruenstromindex.const import (
    CONF_CITY,
    CONF_TOKEN,
    CONF_ZIP_CODE,
    DOMAIN,
)

from .conftest import (
    CITY,
    FREE_TOKEN,
    OWN_TOKEN,
    ZIP,
    anonymous_prediction,
    load_fixture,
    prediction_calls,
    token_answer,
)


@pytest.fixture(autouse=True)
def _no_setup() -> Generator[AsyncMock]:
    """Do not set up the created entry."""
    with patch(
        "custom_components.gruenstromindex.async_setup_entry", return_value=True
    ) as mock:
        yield mock


async def _submit(hass: HomeAssistant, user_input: dict[str, Any]) -> Any:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return await hass.config_entries.flow.async_configure(result["flow_id"], user_input)


async def test_user_flow_with_free_token(
    hass: HomeAssistant, mock_api: AiohttpClientMocker
) -> None:
    """Only a zip code: a free token is fetched and used for the test."""
    result = await _submit(hass, {CONF_ZIP_CODE: f" {ZIP} "})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"{CITY} ({ZIP})"
    assert result["data"] == {CONF_ZIP_CODE: ZIP, CONF_CITY: CITY}
    assert result["options"] == {}
    assert result["result"].unique_id == ZIP
    (url,) = prediction_calls(mock_api)
    assert url.query["token"] == FREE_TOKEN


async def test_user_flow_without_token_when_none_available(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """If no free token can be had, the forecast is fetched without one."""
    aioclient_mock.post(TOKEN_URL, status=500)
    aioclient_mock.get(PREDICTION_URL, json=anonymous_prediction())

    result = await _submit(hass, {CONF_ZIP_CODE: ZIP})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    (url,) = prediction_calls(aioclient_mock)
    assert "token" not in url.query


async def test_user_flow_with_own_token(
    hass: HomeAssistant, mock_api: AiohttpClientMocker
) -> None:
    """An own token is tested, stored in the options, and no free one fetched."""
    result = await _submit(hass, {CONF_ZIP_CODE: ZIP, CONF_TOKEN: f" {OWN_TOKEN} "})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"] == {CONF_TOKEN: OWN_TOKEN}
    assert [call[1] for call in mock_api.mock_calls] == prediction_calls(mock_api)
    (url,) = prediction_calls(mock_api)
    assert url.query["token"] == OWN_TOKEN


async def test_user_flow_city_missing(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Without a city in the answer the zip code is the name."""
    data = load_fixture("prediction_10117.json")
    data["location"] = {}
    aioclient_mock.post(TOKEN_URL, json=token_answer())
    aioclient_mock.get(PREDICTION_URL, json=data)

    result = await _submit(hass, {CONF_ZIP_CODE: ZIP})

    assert result["title"] == f"{ZIP} ({ZIP})"
    assert result["data"][CONF_CITY] == ZIP


@pytest.mark.parametrize(
    ("prediction", "user_input", "errors"),
    [
        ({"json": {}}, {CONF_ZIP_CODE: "1011"}, {CONF_ZIP_CODE: "invalid_zip_format"}),
        ({"json": {}}, {CONF_ZIP_CODE: "abcde"}, {CONF_ZIP_CODE: "invalid_zip_format"}),
        ({"status": 500}, {CONF_ZIP_CODE: ZIP}, {"base": "cannot_connect"}),
        ({"json": {"err": True}}, {CONF_ZIP_CODE: ZIP}, {"base": "unknown"}),
        (
            {"json": anonymous_prediction()},
            {CONF_ZIP_CODE: ZIP, CONF_TOKEN: OWN_TOKEN},
            {CONF_TOKEN: "invalid_token"},
        ),
    ],
)
async def test_user_flow_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    prediction: dict[str, Any],
    user_input: dict[str, Any],
    errors: dict[str, str],
) -> None:
    """Errors show on the form, which keeps the input; a retry works."""
    aioclient_mock.post(TOKEN_URL, json=token_answer())
    aioclient_mock.get(PREDICTION_URL, **prediction)

    result = await _submit(hass, user_input)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == errors

    aioclient_mock.clear_requests()
    aioclient_mock.post(TOKEN_URL, json=token_answer())
    aioclient_mock.get(PREDICTION_URL, json=load_fixture("prediction_10117.json"))
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ZIP_CODE: ZIP}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


UNKNOWN_ZIP = "00000"


def _mock_no_forecast(
    aioclient_mock: AiohttpClientMocker, reference: dict[str, Any]
) -> None:
    """No forecast for UNKNOWN_ZIP; ``reference`` answers for REFERENCE_ZIP."""
    aioclient_mock.post(TOKEN_URL, json=token_answer())
    aioclient_mock.get(
        PREDICTION_URL,
        params={"zip": UNKNOWN_ZIP},
        json=load_fixture("unknown_zip.json"),
    )
    aioclient_mock.get(PREDICTION_URL, params={"zip": REFERENCE_ZIP}, **reference)


NO_FORECAST_CASES = [
    ({"json": load_fixture("prediction_10117.json")}, "invalid_zip"),
    ({"json": load_fixture("forecast_unavailable.json")}, "forecast_unavailable"),
    ({"status": 500}, "cannot_connect"),
    ({"json": {"err": True}}, "unknown"),
]


@pytest.mark.usefixtures("frozen")
@pytest.mark.parametrize(("reference", "error"), NO_FORECAST_CASES)
async def test_user_flow_no_forecast(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    reference: dict[str, Any],
    error: str,
) -> None:
    """Without a forecast, a zip code known to exist tells the causes apart.

    The API answers an unknown zip code and an outage the same way.
    """
    _mock_no_forecast(aioclient_mock, reference)

    result = await _submit(hass, {CONF_ZIP_CODE: UNKNOWN_ZIP})

    assert result["type"] is FlowResultType.FORM
    key = CONF_ZIP_CODE if error == "invalid_zip" else "base"
    assert result["errors"] == {key: error}
    calls = prediction_calls(aioclient_mock)
    assert [url.query["zip"] for url in calls] == [UNKNOWN_ZIP, REFERENCE_ZIP]
    # One free token serves both requests (frozen: the token is still valid).
    assert {url.query["token"] for url in calls} == {FREE_TOKEN}
    assert sum(str(call[1]) == TOKEN_URL for call in aioclient_mock.mock_calls) == 1


async def test_user_flow_already_configured(
    hass: HomeAssistant,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """A zip code can be set up only once; nothing is fetched for it."""
    mock_config_entry.add_to_hass(hass)

    result = await _submit(hass, {CONF_ZIP_CODE: ZIP})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert mock_api.call_count == 0


async def test_options_set_token(
    hass: HomeAssistant,
    mock_api: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """An own token is tested and stored."""
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_TOKEN: OWN_TOKEN}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_config_entry.options == {CONF_TOKEN: OWN_TOKEN}
    (url,) = prediction_calls(mock_api)
    assert url.query["token"] == OWN_TOKEN


async def test_options_remove_token(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """An empty field removes the token without any request."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry, options={CONF_TOKEN: OWN_TOKEN}
    )
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_TOKEN: "  "}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_config_entry.options == {}
    assert aioclient_mock.call_count == 0


async def test_options_invalid_token(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
) -> None:
    """A token the API ignores is refused."""
    aioclient_mock.get(PREDICTION_URL, json=anonymous_prediction())
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_TOKEN: OWN_TOKEN}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_TOKEN: "invalid_token"}
    assert mock_config_entry.options == {}


@pytest.mark.parametrize(("reference", "error"), NO_FORECAST_CASES)
async def test_options_no_forecast(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    reference: dict[str, Any],
    error: str,
) -> None:
    """The options form has no zip code field, so all errors show on top."""
    _mock_no_forecast(aioclient_mock, reference)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=UNKNOWN_ZIP,
        unique_id=UNKNOWN_ZIP,
        data={CONF_ZIP_CODE: UNKNOWN_ZIP, CONF_CITY: UNKNOWN_ZIP},
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_TOKEN: OWN_TOKEN}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}
    assert entry.options == {}
