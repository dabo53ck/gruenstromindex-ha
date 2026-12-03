# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versions follow
[SemVer](https://semver.org/) with release candidates such as `v0.1.0-rc.1`.

## [Unreleased]

## [v0.1.0-rc.4] - 2026-12-03

### Changed

- Tests and CI: the tests also run against the latest Home Assistant with its
  own test package, and every Monday.

### Fixed

- **An outage of the API no longer looks like an unknown zip code.** The API
  answers both the same way. Setup now checks a zip code known to exist and
  then says that the API has no forecast at the moment; the log names the
  reason the API gives.

## [v0.1.0-rc.3] - 2026-11-30

### Added

- **Diagnostic sensor "Forecast changed".** It shows when a fetch last
  brought other forecast values, kept across restarts, with the end of the
  forecast as the attribute `forecast_end`. The API at times sends the same
  forecast for days; this makes it visible (#1).

## [v0.1.0-rc.2] - 2026-11-28

### Added

- **Binary sensor "Greenest now".** On while no hour of the next 24 hours has
  a higher index than the current one.
- **Index plateaus on the greenest-hour sensors.** The attributes
  `same_index_hours` and `same_index_until` show how many hours share the top
  index and until when it lasts, as the API often repeats its top value for
  many hours.

## [v0.1.0-rc.1] - 2026-11-26

### Added

- **Config flow with only a German zip code.** The zip code is checked with
  one request and the entry is named after the city. Optional own API token,
  at setup or later in the options.
- **Free API token.** The integration fetches it, renews it a day before it
  expires, and fetches a new one when the API stops accepting it.
- **Hourly forecast fetch (fair use).** Entities switch to the next forecast
  hour on the full hour without a new request. A failed fetch keeps the last
  forecast while it covers the current hour, and so does a new forecast that
  only starts after the current hour (the API sends one at times). The last
  forecast is kept in `.storage` (without any token), so this also works
  right after a restart; it is deleted with the entry.
- **Sensors.** Index, CO₂ green power, CO₂ standard mix, solar sub-index,
  greenest hour today and greenest hour next 24 h (coming hours only, so a
  time trigger on them fires at the start of that hour). The index sensor has
  the hourly forecast as an attribute (not recorded) and the raw `ewind` and
  `esolar` values.
- **Binary sensor "Green now"** with a threshold number entity (0-100,
  default 50, restored after a restart).
- Diagnostics without zip code, city or tokens; log lines name the entry by
  its ID, not by the zip code.
- Marketplace (HACS): shown for Germany (`country: DE`); manifest with the
  category `energy` and connectivity `cloud`.
- English and German translations.
