"""Tests for the API client (no Home Assistant parts involved)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gruenstromindex.api import (
    PREDICTION_URL,
    TOKEN_URL,
    GsiClient,
    GsiConnectionError,
    GsiNoForecastError,
    GsiResponseError,
    parse_prediction,
)

from .conftest import (
    FREE_TOKEN,
    NOW,
    ZIP,
    anonymous_prediction,
    load_fixture,
    token_answer,
)


def _hour(**changes: Any) -> dict[str, Any]:
    item: dict[str, Any] = dict(load_fixture("prediction_10117.json")["forecast"][0])
    item.update(changes)
    return item


def test_parse_real_answer() -> None:
    """The real answer gives a sorted forecast with the documented fields."""
    prediction = parse_prediction(
        ZIP, load_fixture("prediction_10117.json"), token_sent=True
    )
    assert prediction.city == "Berlin"
    assert prediction.zip_code == ZIP
    assert prediction.token_accepted is True
    assert len(prediction.hours) == 107
    starts = [hour.start for hour in prediction.hours]
    assert starts == sorted(starts)
    hour = prediction.hour_at(NOW)
    assert hour is not None
    assert hour.start == datetime(2026, 11, 26, 13, tzinfo=UTC)
    assert hour.end == hour.start + timedelta(hours=1)
    assert 0 <= hour.gsi <= 100
    assert hour.co2_green is not None
    assert prediction.hours_from(NOW)[0] == hour
    assert prediction.hour_at(NOW + timedelta(days=30)) is None


def test_token_accepted_only_when_sent_and_verified() -> None:
    """An anonymous answer, or no token sent, means not accepted."""
    assert not parse_prediction(
        ZIP, anonymous_prediction(), token_sent=True
    ).token_accepted
    assert not parse_prediction(
        ZIP, load_fixture("prediction_10117.json"), token_sent=False
    ).token_accepted


@pytest.mark.parametrize(
    ("name", "zip_code"),
    [("unknown_zip.json", "00000"), ("forecast_unavailable.json", ZIP)],
)
def test_parse_no_forecast(name: str, zip_code: str) -> None:
    """An unknown zip code and an outage give the same answer with a reason."""
    with pytest.raises(
        GsiNoForecastError, match=r"\(gsi_forecast_unavailable\)"
    ) as err:
        parse_prediction(zip_code, load_fixture(name), token_sent=False)
    assert err.value.reason == "gsi_forecast_unavailable"


@pytest.mark.parametrize("reason", [None, "", 42])
def test_parse_no_forecast_without_reason(reason: Any) -> None:
    """A missing or odd reason is not passed on."""
    with pytest.raises(GsiNoForecastError, match="no reason given") as err:
        parse_prediction(ZIP, {"forecast": [], "reason": reason}, token_sent=False)
    assert err.value.reason is None


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"err": True, "message": "Rate limit"},
        {"location": {"city": "Berlin"}},
        {"forecast": ["no object"]},
        {"forecast": [_hour(gsi=None)]},
        {"forecast": [_hour(gsi=True)]},
        {"forecast": [_hour(timeframe=None, timeStamp=None)]},
    ],
)
def test_parse_bad_answers(data: Any) -> None:
    """Answers of the wrong shape raise GsiResponseError."""
    with pytest.raises(GsiResponseError):
        parse_prediction(ZIP, data, token_sent=False)


def test_parse_field_variants() -> None:
    """Missing, null, float and bool values are handled."""
    start_ms = 1795708800000
    prediction = parse_prediction(
        ZIP,
        {
            "forecast": [
                _hour(
                    timeframe=None,
                    timeStamp=start_ms,
                    co2_g_standard=None,
                    sci=42.6,
                    ewind=True,
                    gsi=43.699999999999996,
                )
            ],
            "location": "odd",
        },
        token_sent=True,
    )
    (hour,) = prediction.hours
    assert hour.start == datetime.fromtimestamp(start_ms / 1000, UTC)
    assert hour.end == hour.start + timedelta(hours=1)
    assert hour.co2_standard is None
    assert hour.solar_subindex == 43
    assert hour.ewind is None
    assert hour.gsi == 43.7
    assert prediction.city is None
    assert prediction.token_accepted is False


async def test_get_prediction_sends_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The token goes into the query; without one there is no token param."""
    aioclient_mock.get(PREDICTION_URL, json=load_fixture("prediction_10117.json"))
    client = GsiClient(async_get_clientsession(hass))

    assert (await client.get_prediction(ZIP, FREE_TOKEN)).token_accepted
    assert (await client.get_prediction(ZIP)).token_accepted is False
    first, second = (call[1] for call in aioclient_mock.mock_calls)
    assert first.query == {"zip": ZIP, "token": FREE_TOKEN}
    assert second.query == {"zip": ZIP}


async def test_request_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The token endpoint gives a token and its expiry."""
    aioclient_mock.post(TOKEN_URL, json=token_answer())
    token = await GsiClient(async_get_clientsession(hass)).request_token()
    assert token.token == FREE_TOKEN
    assert token.expires == NOW + timedelta(days=7)


@pytest.mark.parametrize(
    "answer",
    [[], {"expires": 1}, {"token": "", "expires": 1}, {"token": "x"}],
)
async def test_request_token_bad_answer(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, answer: Any
) -> None:
    """Token answers of the wrong shape raise GsiResponseError."""
    aioclient_mock.post(TOKEN_URL, json=answer)
    with pytest.raises(GsiResponseError):
        await GsiClient(async_get_clientsession(hass)).request_token()


@pytest.mark.parametrize(
    ("mock", "error"),
    [
        ({"status": 500}, GsiConnectionError),
        ({"status": 429}, GsiConnectionError),
        ({"exc": TimeoutError()}, GsiConnectionError),
        ({"exc": aiohttp.ClientError()}, GsiConnectionError),
        ({"text": "<html>"}, GsiResponseError),
    ],
)
async def test_request_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock: dict[str, Any],
    error: type[Exception],
) -> None:
    """Transport errors and non-JSON answers map to client errors."""
    aioclient_mock.get(PREDICTION_URL, **mock)
    with pytest.raises(error) as info:
        await GsiClient(async_get_clientsession(hass)).get_prediction(ZIP, "secret")
    assert "secret" not in str(info.value)
