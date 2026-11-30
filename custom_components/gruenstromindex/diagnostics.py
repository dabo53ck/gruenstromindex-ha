"""Diagnostics for the GrünstromIndex integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import CONF_CITY, CONF_TOKEN, CONF_ZIP_CODE
from .coordinator import GsiConfigEntry

# The zip code and city tell where the user lives.
TO_REDACT = {CONF_CITY, CONF_TOKEN, CONF_ZIP_CODE}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: GsiConfigEntry
) -> dict[str, Any]:
    """Settings (redacted), token state and a summary of the forecast."""
    coordinator = entry.runtime_data.coordinator
    prediction = coordinator.data
    current = prediction.hour_at(dt_util.utcnow())
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": async_redact_data(dict(entry.options), TO_REDACT),
        },
        "own_token": coordinator.own_token is not None,
        "token_accepted": prediction.token_accepted,
        "last_update_success": coordinator.last_update_success,
        "using_previous_forecast": coordinator.using_previous_forecast,
        "threshold": entry.runtime_data.threshold,
        "forecast": {
            "changed": None
            if coordinator.forecast_changed is None
            else coordinator.forecast_changed.isoformat(),
            "hours": len(prediction.hours),
            "first_start": prediction.hours[0].start.isoformat(),
            "last_end": prediction.hours[-1].end.isoformat(),
            "current_hour": None
            if current is None
            else {
                "start": current.start.isoformat(),
                "gsi": current.gsi,
                "solar_subindex": current.solar_subindex,
                "co2_green": current.co2_green,
                "co2_standard": current.co2_standard,
                "ewind": current.ewind,
                "esolar": current.esolar,
            },
        },
    }
