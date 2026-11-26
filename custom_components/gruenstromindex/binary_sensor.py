"""Binary sensor of the GrünstromIndex: is the current hour green?"""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import GsiConfigEntry, GsiCoordinator
from .entity import GsiEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GsiConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the binary sensor of one zip code."""
    async_add_entities([GsiGreenNowSensor(entry.runtime_data.coordinator)])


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
