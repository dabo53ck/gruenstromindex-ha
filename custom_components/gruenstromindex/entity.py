"""Base entity for the GrünstromIndex integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .api import HourForecast
from .const import ATTRIBUTION, CONF_CITY, CONF_ZIP_CODE, DOCUMENTATION_URL, DOMAIN
from .coordinator import GsiCoordinator


class GsiEntity(CoordinatorEntity[GsiCoordinator]):
    """An entity of one zip code; all of them share one service device."""

    _attr_has_entity_name = True
    _attr_attribution = ATTRIBUTION

    def __init__(self, coordinator: GsiCoordinator, key: str) -> None:
        """Set up the entity ``key`` of the coordinator's zip code."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        zip_code: str = entry.data[CONF_ZIP_CODE]
        self._attr_translation_key = key
        self._attr_unique_id = f"{zip_code}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, zip_code)},
            name=f"GrünstromIndex {entry.data.get(CONF_CITY) or zip_code}",
            manufacturer="STROMDAO GmbH",
            model="GrünstromIndex",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=DOCUMENTATION_URL,
        )

    @property
    def current_hour(self) -> HourForecast | None:
        """The forecast of the hour that is running now."""
        return self.coordinator.data.hour_at(dt_util.utcnow())
