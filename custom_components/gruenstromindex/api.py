"""Client for the GrünstromIndex API of STROMDAO (Corrently).

Kept free of Home Assistant imports. Two endpoints are used:

* ``GET https://api.corrently.io/v2.0/gsi/prediction?zip=<zip>&token=<token>``
  returns an hourly forecast (about 4.5 days) for a German zip code.
* ``POST https://console.corrently.io/v2.0/auth/requestToken`` hands out a
  free token without an account, valid for seven days.

Use without a token is marked as deprecated by the API. A token only counts
when it is sent as the ``token`` query parameter; an ``Authorization`` header
is ignored. An invalid or expired token is not rejected: the API answers
anonymously, which shows in ``provisioning.source``.

The data is licensed CC BY-NC-SA 4.0 (non-commercial use only).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import aiohttp

PREDICTION_URL = "https://api.corrently.io/v2.0/gsi/prediction"
TOKEN_URL = "https://console.corrently.io/v2.0/auth/requestToken"
DEFAULT_TIMEOUT = 20
# Berlin-Mitte, the example zip code of the API documentation. Used to tell
# an unknown zip code from an outage, which the API answers the same way.
REFERENCE_ZIP = "10117"

# provisioning.source when the API accepted the token.
_TOKEN_ACCEPTED_SOURCE = "TokenVerification"


class GsiError(Exception):
    """Base class for all client errors."""


class GsiConnectionError(GsiError):
    """API unreachable, timed out or answered with an HTTP error."""


class GsiNoForecastError(GsiError):
    """The API sent no forecast.

    It answers an unknown zip code and an outage of its forecast the same
    way ("degraded", reason "gsi_forecast_unavailable", no location), so
    only a request for a zip code known to exist can tell them apart.
    """

    def __init__(self, reason: str | None) -> None:
        """Keep the reason the API gave, if any."""
        self.reason = reason
        super().__init__(f"The API sent no forecast ({reason or 'no reason given'})")


class GsiResponseError(GsiError):
    """The answer does not look like a GrünstromIndex forecast."""


@dataclass(frozen=True, slots=True)
class HourForecast:
    """One hour of the forecast."""

    start: datetime
    end: datetime
    # GrünstromIndex, 0-100: share of local renewable power.
    gsi: float
    # Sub-index for solar power only (``sci``), 0-100.
    solar_subindex: int | None
    # Grams CO2 per kWh for green power and for the standard power mix.
    # ``co2_g_standard`` has been missing (null) at times since mid-2026.
    co2_green: int | None
    co2_standard: int | None
    # Undocumented raw values, passed on as they come.
    ewind: int | None
    esolar: int | None


@dataclass(frozen=True, slots=True)
class Prediction:
    """The forecast for one zip code."""

    zip_code: str
    city: str | None
    hours: tuple[HourForecast, ...]
    # False when the API answered anonymously although a token was sent.
    token_accepted: bool

    def hour_at(self, when: datetime) -> HourForecast | None:
        """The hour that contains ``when``, or None when not in the forecast."""
        for hour in self.hours:
            if hour.start <= when < hour.end:
                return hour
        return None

    def hours_from(self, when: datetime) -> tuple[HourForecast, ...]:
        """The hour containing ``when`` and all later hours."""
        return tuple(hour for hour in self.hours if hour.end > when)

    def hours_ahead(self, now: datetime, end: datetime) -> tuple[HourForecast, ...]:
        """The hours that start after ``now`` and before ``end``, in order."""
        return tuple(hour for hour in self.hours if now < hour.start < end)


@dataclass(frozen=True, slots=True)
class ApiToken:
    """A token from the API and when it expires."""

    token: str
    expires: datetime


def _opt_int(data: Mapping[str, Any], key: str) -> int | None:
    value = data.get(key)
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return round(value)
    return None


def _from_ms(value: Any) -> datetime:
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise GsiResponseError("Missing timestamp in forecast")
    return datetime.fromtimestamp(value / 1000, UTC)


def _parse_hour(item: Any) -> HourForecast:
    if not isinstance(item, Mapping):
        raise GsiResponseError("Forecast entry is not an object")
    timeframe = item.get("timeframe")
    if isinstance(timeframe, Mapping):
        start = _from_ms(timeframe.get("start"))
        end = _from_ms(timeframe.get("end"))
    else:
        start = _from_ms(item.get("timeStamp"))
        end = start + timedelta(hours=1)
    gsi = item.get("gsi")
    if not isinstance(gsi, int | float) or isinstance(gsi, bool):
        raise GsiResponseError("Missing gsi in forecast")
    return HourForecast(
        start=start,
        end=end,
        gsi=round(float(gsi), 2),
        solar_subindex=_opt_int(item, "sci"),
        co2_green=_opt_int(item, "co2_g_oekostrom"),
        co2_standard=_opt_int(item, "co2_g_standard"),
        ewind=_opt_int(item, "ewind"),
        esolar=_opt_int(item, "esolar"),
    )


def parse_prediction(zip_code: str, data: Any, *, token_sent: bool) -> Prediction:
    """Turn the JSON answer of the prediction endpoint into a Prediction.

    Raises ``GsiNoForecastError`` when the answer has no forecast and
    ``GsiResponseError`` when it has an unexpected shape.
    """
    if not isinstance(data, Mapping):
        raise GsiResponseError("Answer is not an object")
    if data.get("err"):
        raise GsiResponseError(str(data.get("message") or "API reported an error"))
    forecast = data.get("forecast")
    if not isinstance(forecast, list):
        raise GsiResponseError("Answer has no forecast")
    if not forecast:
        reason = data.get("reason")
        raise GsiNoForecastError(reason if isinstance(reason, str) and reason else None)
    location = data.get("location")
    city = location.get("city") if isinstance(location, Mapping) else None
    hours = tuple(sorted((_parse_hour(item) for item in forecast), key=_start))
    provisioning = data.get("provisioning")
    source = provisioning.get("source") if isinstance(provisioning, Mapping) else None
    return Prediction(
        zip_code=zip_code,
        city=city if isinstance(city, str) and city else None,
        hours=hours,
        token_accepted=token_sent and source == _TOKEN_ACCEPTED_SOURCE,
    )


def _start(hour: HourForecast) -> datetime:
    return hour.start


class GsiClient:
    """Fetches forecasts and tokens."""

    def __init__(
        self, session: aiohttp.ClientSession, timeout: float = DEFAULT_TIMEOUT
    ) -> None:
        """Use ``session`` for all requests."""
        self._session = session
        self._timeout = aiohttp.ClientTimeout(total=timeout)

    async def get_prediction(
        self, zip_code: str, token: str | None = None
    ) -> Prediction:
        """Fetch the forecast for ``zip_code``, with ``token`` if given."""
        params = {"zip": zip_code}
        if token:
            params["token"] = token
        data = await self._request("GET", PREDICTION_URL, params=params)
        return parse_prediction(zip_code, data, token_sent=bool(token))

    async def request_token(self) -> ApiToken:
        """Get a free token (no account needed, valid for seven days)."""
        data = await self._request("POST", TOKEN_URL, json={})
        if not isinstance(data, Mapping):
            raise GsiResponseError("Token answer is not an object")
        token = data.get("token")
        expires = data.get("expires")
        if not isinstance(token, str) or not token:
            raise GsiResponseError("Token answer has no token")
        return ApiToken(token=token, expires=_from_ms(expires))

    async def _request(self, method: str, url: str, **kwargs: Any) -> Any:
        # The token travels in ``params``; error texts only name the bare URL.
        try:
            async with self._session.request(
                method, url, timeout=self._timeout, **kwargs
            ) as response:
                if response.status >= 400:
                    raise GsiConnectionError(
                        f"{method} {url} answered HTTP {response.status}"
                    )
                try:
                    return await response.json(content_type=None)
                except ValueError as err:
                    raise GsiResponseError("Answer is not valid JSON") from err
        except TimeoutError as err:
            raise GsiConnectionError(f"{method} {url} timed out") from err
        except aiohttp.ClientError as err:
            raise GsiConnectionError(
                f"{method} {url} failed: {type(err).__name__}"
            ) from err
