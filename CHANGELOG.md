# Changelog

All notable changes to this project are documented here. The format loosely
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The project
follows SemVer, including pre-release identifiers such as `0.1.0-rc.1`.

## [Unreleased]

### Added

- Config flow with only a German zip code; the zip code is checked with one
  request and the entry is named after the city. Optional own API token, at
  setup or later in the options.
- Free API token, fetched by the integration and renewed a day before it
  expires; dropped and fetched again when the API stops accepting it.
- Hourly forecast fetch (fair use). Entities switch to the next forecast hour
  on the full hour without a new request; a failed fetch keeps the last
  forecast while it covers the current hour, and so does a new forecast
  that only starts after the current hour (the API sends one at times).
  The last forecast is kept in `.storage` (without any token), so this
  also works right after a restart; it is deleted with the entry.
- Sensors: index, CO₂ green power, CO₂ standard mix, solar sub-index,
  greenest hour today, greenest hour next 24 h (coming hours only, so a
  time trigger on them fires at the start of that hour). The index sensor has the
  hourly forecast as an attribute (not recorded) and the raw `ewind` /
  `esolar` values. The greenest-hour sensors show with `same_index_hours`
  and `same_index_until` how many hours share the top index and until when
  it lasts, as the API often repeats its top value for many hours.
- Binary sensor "Green now" with a threshold number entity (0–100, default
  50, restored after a restart).
- Binary sensor "Greenest now": on while no hour of the next 24 hours has a
  higher index than the current one.
- Diagnostic sensor "Forecast changed": when a fetch last brought other
  forecast values, kept across restarts, with the end of the forecast as
  the attribute `forecast_end`. The API at times sends the same forecast
  for days; this makes it visible.
- Diagnostics without zip code, city or tokens; log lines name the entry by
  its ID, not by the zip code.
- HACS: shown for Germany (`country: DE`); manifest with the category
  `energy` and connectivity `cloud`.
- English and German translations.

### Fixed

- **An outage of the API no longer looks like an unknown zip code.** The API
  answers both the same way. Setup now checks a zip code known to exist and
  then says that the API has no forecast at the moment; the log names the
  reason the API gives.
