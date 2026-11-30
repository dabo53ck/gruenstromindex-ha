"""Data update coordinator for the GrünstromIndex integration."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import ApiToken, GsiClient, GsiError, HourForecast, Prediction
from .const import (
    CONF_TOKEN,
    CONF_ZIP_CODE,
    DEFAULT_THRESHOLD,
    DOMAIN,
    UPDATE_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

# Get a new free token this long before the old one expires.
TOKEN_RENEW_BEFORE = timedelta(days=1)

# The last forecast is kept in .storage, so that after a restart the current
# hour is known even when the API answers with a forecast that starts later.
STORAGE_VERSION = 1
# Seconds between a fetch and writing it; a pending write is done when Home
# Assistant stops.
STORAGE_SAVE_DELAY = 10


def storage_key(entry_id: str) -> str:
    """The .storage key of the forecast of one config entry."""
    return f"{DOMAIN}.{entry_id}"


def _to_stored(
    prediction: Prediction, forecast_changed: datetime | None
) -> dict[str, Any]:
    return {
        "forecast_changed": (
            None if forecast_changed is None else forecast_changed.isoformat()
        ),
        "zip_code": prediction.zip_code,
        "city": prediction.city,
        "token_accepted": prediction.token_accepted,
        "hours": [
            {
                "start": hour.start.isoformat(),
                "end": hour.end.isoformat(),
                "gsi": hour.gsi,
                "solar_subindex": hour.solar_subindex,
                "co2_green": hour.co2_green,
                "co2_standard": hour.co2_standard,
                "ewind": hour.ewind,
                "esolar": hour.esolar,
            }
            for hour in prediction.hours
        ],
    }


def _from_stored(data: Mapping[str, Any]) -> Prediction:
    """Rebuild a stored forecast; raises KeyError/TypeError/ValueError."""
    hours = tuple(
        HourForecast(
            start=datetime.fromisoformat(hour["start"]),
            end=datetime.fromisoformat(hour["end"]),
            gsi=float(hour["gsi"]),
            solar_subindex=hour["solar_subindex"],
            co2_green=hour["co2_green"],
            co2_standard=hour["co2_standard"],
            ewind=hour["ewind"],
            esolar=hour["esolar"],
        )
        for hour in data["hours"]
    )
    if not hours:
        raise ValueError("no hours")
    return Prediction(
        zip_code=str(data["zip_code"]),
        city=data["city"],
        hours=hours,
        token_accepted=bool(data["token_accepted"]),
    )


def _changed_from_stored(data: Mapping[str, Any]) -> datetime | None:
    """When the stored forecast last changed; None when unknown or unreadable.

    Stores written by 0.1.0-rc.2 and earlier do not have it.
    """
    value = data.get("forecast_changed")
    if not isinstance(value, str):
        return None
    changed = dt_util.parse_datetime(value)
    return changed if changed is not None and changed.tzinfo is not None else None


def forecast_differs(old: Prediction | None, new: Prediction) -> bool:
    """True when ``new`` brings other values than ``old`` or ends at another time.

    Hours of ``old`` that ``new`` no longer has because they are over do
    not count: an unchanged forecast loses its first hour every hour.
    """
    if old is None or new.hours[-1].end != old.hours[-1].end:
        return True
    old_hours = {hour.start: hour for hour in old.hours}
    return any(old_hours.get(hour.start) != hour for hour in new.hours)


@dataclass(slots=True)
class GsiRuntimeData:
    """Objects that live as long as the config entry is loaded."""

    coordinator: GsiCoordinator
    # "Green now" is on from this index on; set by the number entity.
    threshold: float = DEFAULT_THRESHOLD


type GsiConfigEntry = ConfigEntry[GsiRuntimeData]


class AutoToken:
    """A free API token, fetched when needed and renewed before it expires."""

    def __init__(self, client: GsiClient) -> None:
        """Fetch tokens with ``client``."""
        self._client = client
        self._token: ApiToken | None = None

    async def async_get(self, now: datetime) -> str | None:
        """A valid token, or None when none can be had right now.

        Without a token the API still answers (for now), so a failed token
        request does not stop the update.
        """
        if self._token is None or self._token.expires - now < TOKEN_RENEW_BEFORE:
            try:
                self._token = await self._client.request_token()
            except GsiError as err:
                _LOGGER.debug("Could not get a free API token: %s", err)
                self._token = None
                return None
            _LOGGER.debug("Got a free API token valid until %s", self._token.expires)
        return self._token.token

    def invalidate(self) -> None:
        """Forget the token; the next call fetches a new one."""
        self._token = None


async def async_fetch_prediction(
    client: GsiClient, auto_token: AutoToken, zip_code: str, own_token: str | None
) -> Prediction:
    """Fetch the forecast with the own token, else with a free one.

    A free token the API no longer accepts is dropped, so the next fetch
    gets a new one.
    """
    token = own_token or await auto_token.async_get(dt_util.utcnow())
    prediction = await client.get_prediction(zip_code, token)
    if token and not prediction.token_accepted and not own_token:
        auto_token.invalidate()
    return prediction


class GsiCoordinator(DataUpdateCoordinator[Prediction]):
    """Fetches the forecast of one zip code once per hour."""

    config_entry: GsiConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: GsiConfigEntry, client: GsiClient
    ) -> None:
        """Set up the coordinator for ``entry``."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            # The entry ID, not the zip code: users paste their logs into
            # issues, and the zip code tells where they live.
            name=f"{DOMAIN} {entry.entry_id}",
            update_interval=UPDATE_INTERVAL,
        )
        self._client = client
        self._auto_token = AutoToken(client)
        self._failing = False
        self._own_token_warned = False
        self._forecast_changed: datetime | None = None
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, storage_key(entry.entry_id)
        )

    async def async_load_stored_forecast(self) -> None:
        """Start from the forecast stored before the last restart.

        Call before the first refresh: it fills in the current hour when the
        first answer leaves it out, and is shown while the API cannot be
        reached and it still covers the current hour.
        """
        stored = await self._store.async_load()
        if stored is None:
            return
        try:
            self.data = _from_stored(stored)
        except (KeyError, TypeError, ValueError) as err:
            _LOGGER.debug("Ignoring the stored forecast: %r", err)
            return
        self._forecast_changed = _changed_from_stored(stored)
        _LOGGER.debug(
            "Loaded the stored forecast (%s to %s)",
            self.data.hours[0].start,
            self.data.hours[-1].end,
        )

    @property
    def using_previous_forecast(self) -> bool:
        """True while updates fail and the last forecast is still shown."""
        return self._failing

    @property
    def forecast_changed(self) -> datetime | None:
        """When an update last brought other values; None when not known.

        The API at times answers with the same forecast for days. An update
        with the same values does not count, so this shows how old the
        values really are.
        """
        return self._forecast_changed

    @property
    def own_token(self) -> str | None:
        """The token from the options, if any."""
        token = self.config_entry.options.get(CONF_TOKEN)
        return token if isinstance(token, str) and token else None

    async def _async_update_data(self) -> Prediction:
        try:
            prediction = await async_fetch_prediction(
                self._client,
                self._auto_token,
                self.config_entry.data[CONF_ZIP_CODE],
                self.own_token,
            )
        except GsiError as err:
            # The forecast covers days: keep showing the last one while it
            # still has the current hour, instead of going unavailable for
            # an hour after one failed request.
            if (
                self.data is not None
                and self.data.hour_at(dt_util.utcnow()) is not None
            ):
                if not self._failing:
                    _LOGGER.warning(
                        "Update failed, keeping the previous forecast: %s", err
                    )
                self._failing = True
                return self.data
            raise UpdateFailed(f"Could not fetch the forecast: {err}") from err
        if self._failing:
            _LOGGER.info("Updates work again")
            self._failing = False
        if self.own_token and not prediction.token_accepted:
            if not self._own_token_warned:
                _LOGGER.warning(
                    "The API did not accept the token from the options and "
                    "answered anonymously; check the token"
                )
            self._own_token_warned = True
        else:
            self._own_token_warned = False
        if forecast_differs(self.data, prediction):
            self._forecast_changed = dt_util.utcnow()
        prediction = self._fill_current_hour(prediction)
        self._store.async_delay_save(
            lambda: _to_stored(prediction, self._forecast_changed), STORAGE_SAVE_DELAY
        )
        return prediction

    def _fill_current_hour(self, prediction: Prediction) -> Prediction:
        """Put back hours of the previous forecast the new one leaves out.

        At times the API answers with a forecast that only starts after the
        current hour. The previous forecast still has that hour, so it is
        kept up to the start of the new one; otherwise the entities would be
        unavailable until then.
        """
        now = dt_util.utcnow()
        if prediction.hour_at(now) is not None:
            return prediction
        first = prediction.hours[0].start
        kept = (
            ()
            if self.data is None
            else tuple(hour for hour in self.data.hours_from(now) if hour.start < first)
        )
        _LOGGER.debug(
            "The new forecast has no data for the current hour (it covers %s to "
            "%s); keeping %d hour(s) of the previous forecast",
            first,
            prediction.hours[-1].end,
            len(kept),
        )
        return (
            replace(prediction, hours=kept + prediction.hours) if kept else prediction
        )
