"""The GrünstromIndex integration (green power forecast by zip code)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.storage import Store

from .api import GsiClient
from .coordinator import (
    STORAGE_VERSION,
    GsiConfigEntry,
    GsiCoordinator,
    GsiRuntimeData,
    storage_key,
)

PLATFORMS = [Platform.BINARY_SENSOR, Platform.NUMBER, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: GsiConfigEntry) -> bool:
    """Set up one zip code from a config entry."""
    coordinator = GsiCoordinator(hass, entry, GsiClient(async_get_clientsession(hass)))
    await coordinator.async_load_stored_forecast()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = GsiRuntimeData(coordinator=coordinator)

    @callback
    def _async_new_hour(now: datetime) -> None:
        # The values of the current hour come from the stored forecast:
        # refresh the entities on the hour, between the hourly fetches.
        coordinator.async_update_listeners()

    # One second past the hour: a time trigger on a greenest-hour sensor
    # fires at hh:00:00 first, before the sensor moves on to a later hour
    # (a state change would cancel the pending trigger).
    entry.async_on_unload(
        async_track_time_change(hass, _async_new_hour, minute=0, second=1)
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GsiConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: GsiConfigEntry) -> None:
    """Delete the stored forecast of a removed entry."""
    await Store[dict[str, Any]](
        hass, STORAGE_VERSION, storage_key(entry.entry_id)
    ).async_remove()
