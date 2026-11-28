"""Binary sensors of the GrünstromIndex: is the current hour green, the greenest?"""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import GsiConfigEntry, GsiCoordinator
from .entity import GsiEntity, end_of_next_24h

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GsiConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the binary sensors of one zip code."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        [GsiGreenNowSensor(coordinator), GsiGreenestNowSensor(coordinator)]
    )


class GsiGreenNowSensor(GsiEntity, BinarySensorEntity):
    """On while the index of the current hour reaches the threshold."""

    def __init__(self, coordinator: GsiCoordinator) -> None:
        """Set up the binary sensor."""
        super().__init__(coordinator, "green_now")

    @property
    def _threshold(self) -> float:
        return self.coordinator.config_entry.runtime_data.threshold

    @property
    def available(self) -> bool:
        """Unavailable when the forecast does not cover the current hour."""
        return super().available and self.current_hour is not None

    @property
    def is_on(self) -> bool | None:
        """True when the index is at least the threshold."""
        hour = self.current_hour
        return None if hour is None else hour.gsi >= self._threshold

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Index and threshold the state is based on."""
        hour = self.current_hour
        return {
            "gsi": None if hour is None else hour.gsi,
            "threshold": self._threshold,
        }


class GsiGreenestNowSensor(GsiEntity, BinarySensorEntity):
    """On while no hour of the next 24 hours is greener than the current one.

    The answer to "start now or wait?": the greenest-hour sensors only look
    at hours that have not started yet, so when the API repeats its top value
    for hours, they always name the next hour although now is just as green.
    """

    def __init__(self, coordinator: GsiCoordinator) -> None:
        """Set up the binary sensor."""
        super().__init__(coordinator, "greenest_now")

    def _best_ahead(self) -> float | None:
        now = dt_util.utcnow()
        hours = self.coordinator.data.hours_ahead(now, end_of_next_24h(now))
        return max((hour.gsi for hour in hours), default=None)

    @property
    def available(self) -> bool:
        """Unavailable when the forecast does not cover the current hour."""
        return super().available and self.current_hour is not None

    @property
    def is_on(self) -> bool | None:
        """True when the index now is at least the best of the next 24 hours.

        Unknown in the last hour of the forecast, with nothing to compare.
        """
        hour, best = self.current_hour, self._best_ahead()
        return None if hour is None or best is None else hour.gsi >= best

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Index now and the best index of the next 24 hours."""
        hour = self.current_hour
        return {
            "gsi": None if hour is None else hour.gsi,
            "best_gsi_24h": self._best_ahead(),
        }
