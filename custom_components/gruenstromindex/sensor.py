"""Sensors of the GrünstromIndex: values of the current hour, greenest hours."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .api import HourForecast
from .coordinator import GsiConfigEntry, GsiCoordinator
from .entity import GsiEntity

PARALLEL_UPDATES = 0

# Same unit as the CO2 signal integration (Electricity Maps).
UNIT_CO2_INTENSITY = "gCO2eq/kWh"


@dataclass(frozen=True, kw_only=True)
class GsiHourSensorDescription(SensorEntityDescription):
    """A value of the current hour."""

    value_fn: Callable[[HourForecast], float | int | None]


HOUR_SENSORS: tuple[GsiHourSensorDescription, ...] = (
    GsiHourSensorDescription(
        key="co2_green",
        native_unit_of_measurement=UNIT_CO2_INTENSITY,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda hour: hour.co2_green,
    ),
    GsiHourSensorDescription(
        key="co2_standard",
        native_unit_of_measurement=UNIT_CO2_INTENSITY,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda hour: hour.co2_standard,
    ),
    GsiHourSensorDescription(
        key="solar_subindex",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda hour: hour.solar_subindex,
    ),
)


def _end_of_today(now: datetime) -> datetime:
    """Next local midnight."""
    return dt_util.start_of_local_day(dt_util.as_local(now).date() + timedelta(days=1))


def _end_of_next_24h(now: datetime) -> datetime:
    """The 24 full hours after the current one."""
    return now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=25)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GsiConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors of one zip code."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        [
            GsiIndexSensor(coordinator),
            *(GsiHourSensor(coordinator, description) for description in HOUR_SENSORS),
            GsiGreenestHourSensor(coordinator, "greenest_hour_today", _end_of_today),
            GsiGreenestHourSensor(coordinator, "greenest_hour_24h", _end_of_next_24h),
        ]
    )


class GsiHourSensor(GsiEntity, SensorEntity):
    """A value of the current hour from the forecast."""

    entity_description: GsiHourSensorDescription

    def __init__(
        self, coordinator: GsiCoordinator, description: GsiHourSensorDescription
    ) -> None:
        """Set up the sensor for ``description``."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        """Unavailable when the forecast does not cover the current hour."""
        return super().available and self.current_hour is not None

    @property
    def native_value(self) -> float | int | None:
        """The value of the current hour."""
        hour = self.current_hour
        return None if hour is None else self.entity_description.value_fn(hour)


class GsiIndexSensor(GsiEntity, SensorEntity):
    """The GrünstromIndex of the current hour, with the forecast."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0
    # About 100 hours: too big and too repetitive for the database.
    _unrecorded_attributes = frozenset({"forecast"})

    def __init__(self, coordinator: GsiCoordinator) -> None:
        """Set up the index sensor."""
        super().__init__(coordinator, "index")

    @property
    def available(self) -> bool:
        """Unavailable when the forecast does not cover the current hour."""
        return super().available and self.current_hour is not None

    @property
    def native_value(self) -> float | None:
        """The index of the current hour."""
        hour = self.current_hour
        return None if hour is None else hour.gsi

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Hourly forecast from the current hour on, plus raw wind/solar."""
        hour = self.current_hour
        return {
            "forecast": [
                {
                    "start": item.start.isoformat(),
                    "end": item.end.isoformat(),
                    "gsi": item.gsi,
                    "co2_green": item.co2_green,
                    "co2_standard": item.co2_standard,
                }
                for item in self.coordinator.data.hours_from(dt_util.utcnow())
            ],
            "ewind": None if hour is None else hour.ewind,
            "esolar": None if hour is None else hour.esolar,
        }


class GsiGreenestHourSensor(GsiEntity, SensorEntity):
    """Start of the hour with the highest index in a time window.

    Only hours that have not started yet count, so the value always lies
    ahead (and a time trigger on it can still fire); the current hour is
    what the index and "green now" show. Of several hours with the same
    index, the earliest wins.
    """

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(
        self,
        coordinator: GsiCoordinator,
        key: str,
        window_end: Callable[[datetime], datetime],
    ) -> None:
        """Set up the sensor ``key`` for the window up to ``window_end``."""
        super().__init__(coordinator, key)
        self._window_end = window_end

    def _best(self) -> HourForecast | None:
        now = dt_util.utcnow()
        end = self._window_end(now)
        hours = [
            hour
            for hour in self.coordinator.data.hours_from(now)
            if now < hour.start < end
        ]
        return max(hours, key=lambda hour: hour.gsi) if hours else None

    @property
    def available(self) -> bool:
        """Unavailable when the forecast does not cover the current hour."""
        return super().available and self.current_hour is not None

    @property
    def native_value(self) -> datetime | None:
        """Start of the greenest hour; unknown when no hour is left."""
        best = self._best()
        return None if best is None else best.start

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Index and end of the greenest hour."""
        best = self._best()
        return {} if best is None else {"gsi": best.gsi, "end": best.end.isoformat()}
