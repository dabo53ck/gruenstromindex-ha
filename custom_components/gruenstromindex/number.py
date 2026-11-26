"""Number entity of the GrünstromIndex: threshold for "green now"."""

from __future__ import annotations

from homeassistant.components.number import NumberMode, RestoreNumber
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DEFAULT_THRESHOLD
from .coordinator import GsiConfigEntry, GsiCoordinator
from .entity import GsiEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GsiConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the threshold of one zip code."""
    async_add_entities([GsiThresholdNumber(entry.runtime_data.coordinator)])


class GsiThresholdNumber(GsiEntity, RestoreNumber):
    """Index from which the binary sensor "green now" is on.

    Kept across restarts; changing it updates the binary sensor at once.
    """

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.SLIDER
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1

    def __init__(self, coordinator: GsiCoordinator) -> None:
        """Set up the threshold."""
        super().__init__(coordinator, "threshold")
        self._attr_native_value = DEFAULT_THRESHOLD

    @property
    def available(self) -> bool:
        """A setting: stays available while the API is unreachable."""
        return True

    async def async_added_to_hass(self) -> None:
        """Restore the threshold from before the restart."""
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if last is not None and last.native_value is not None:
            self._apply(last.native_value)

    async def async_set_native_value(self, value: float) -> None:
        """Store a new threshold and update the binary sensor."""
        self._apply(value)
        self.async_write_ha_state()

    def _apply(self, value: float) -> None:
        self._attr_native_value = value
        self.coordinator.config_entry.runtime_data.threshold = value
        self.coordinator.async_update_listeners()
