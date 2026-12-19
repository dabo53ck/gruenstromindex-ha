<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="custom_components/gruenstromindex/brand/dark_logo.png">
    <img src="custom_components/gruenstromindex/brand/logo.png" alt="GrünstromIndex for Home Assistant" height="96">
  </picture>
</p>

# GrünstromIndex for Home Assistant

[![Release](https://img.shields.io/github/v/release/dabo53ck/gruenstromindex-ha?include_prereleases&label=release)](https://github.com/dabo53ck/gruenstromindex-ha/releases)
[![Marketplace (HACS)](https://img.shields.io/badge/Marketplace%20%28HACS%29-Custom-orange.svg)](https://www.home-assistant.io/integrations/marketplace/)
[![Validate](https://github.com/dabo53ck/gruenstromindex-ha/actions/workflows/validate.yml/badge.svg)](https://github.com/dabo53ck/gruenstromindex-ha/actions/workflows/validate.yml)
[![Tests](https://github.com/dabo53ck/gruenstromindex-ha/actions/workflows/tests.yml/badge.svg)](https://github.com/dabo53ck/gruenstromindex-ha/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

An unofficial Home Assistant integration for the
[GrünstromIndex](https://corrently.io/books/grunstromindex) (green power index)
by STROMDAO GmbH: how much of the power near a German zip code comes from
local renewables, hour by hour, with a forecast for the next four to five
days. Use it to see when power is green, and to move flexible consumption
(dishwasher, washing machine, car charging) into the greenest hours.

> [!WARNING]
> **This project is archived and not maintained.** In checks during November
> and December 2026, the forecasts of the GrünstromIndex API did not match the
> actual share of renewable power: the index mostly followed the time of day,
> and it was often lowest on the windiest days. The integration itself works,
> but its values are not a reliable guide to green power at the moment. The
> maintainer may check the data again later and reopen the project.

> [!NOTE]
> **Not affiliated** with or endorsed by STROMDAO GmbH.
>
> This integration was written with [Claude](https://claude.ai) (AI-assisted)
> and is reviewed and tested by the maintainer on a live Home Assistant instance.

*Kurzfassung auf Deutsch: [unten](#kurzfassung-auf-deutsch).*

## Requirements

- Home Assistant 2026.3.0 or newer
- A German zip code (Postleitzahl)
- Internet access from Home Assistant to `api.corrently.io`

No account is needed: the integration fetches a free API token by itself.

## Installation

### Marketplace (HACS), recommended

[![Open in the Marketplace (HACS)](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=dabo53ck&repository=gruenstromindex-ha&category=integration)

1. Open the link above, or go to **Settings → Marketplace** and search for **GrünstromIndex**.
2. Select **Install**. If Home Assistant asks for a restart, restart it, then
   continue with [Setup](#setup).

If the search finds nothing, select **Add from link** in the upper-right
corner of **Settings → Marketplace** and enter `dabo53ck/gruenstromindex-ha`.

On Home Assistant before 2026.11, the link opens the older Marketplace (HACS)
from the sidebar: select **Download**, then restart Home Assistant.

### Manual

1. Copy `custom_components/gruenstromindex` into `/config/custom_components/`.
2. Restart Home Assistant.

## Setup

[![Add integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=gruenstromindex)

1. **Settings → Devices & services → Add integration → GrünstromIndex**.
2. Enter a five-digit German zip code. The integration fetches the forecast
   once to check it and names the entry after the city, for example
   *Berlin (10117)*.
3. Leave **Own API token (optional)** empty. Only if you have a token from
   [console.corrently.io](https://console.corrently.io/), for example one
   with a higher rate limit, enter it here, or later under **Configure**.
   Clear the field to go back to the free token.

Each zip code is its own entry; add more for other places.

## Entities

Each zip code gets one service device, *GrünstromIndex &lt;city&gt;*, with
these entities:

| Entity | Type | What it shows |
| --- | --- | --- |
| **Index** | sensor | GrünstromIndex of the current hour, 0-100. Higher means more local renewable power. Has the forecast as an attribute, see below. |
| **CO₂ green power** | sensor | Grams CO₂ per kWh for green power in the current hour (`gCO2eq/kWh`). |
| **CO₂ standard mix** | sensor | Grams CO₂ per kWh for the standard power mix. The API leaves this value out at times; the sensor is *unknown* then. |
| **Solar sub-index** | sensor | Sub-index for solar power alone, 0-100. |
| **Greenest hour today** | sensor (timestamp) | Start of the coming hour with the highest index until midnight. *Unknown* in the last hour of the day. Attributes: `gsi`, `end`, `same_index_hours`, `same_index_until` (see below). |
| **Greenest hour next 24 h** | sensor (timestamp) | The same for the next 24 full hours. |
| **Green now** | binary sensor | On while the index of the current hour is at least the threshold. Attributes: `gsi`, `threshold`. |
| **Greenest now** | binary sensor | On while no hour of the next 24 full hours has a higher index than the current one: starting now is as green as waiting. *Unknown* in the last hour of the forecast. Attributes: `gsi`, `best_gsi_24h`. |
| **Green threshold** | number (setting) | Threshold for *Green now*, 0-100, default 50. Kept across restarts. |
| **Forecast changed** | sensor (timestamp, diagnostic) | When a fetch last brought other forecast values, see below. Attribute: `forecast_end`, the end of the forecast. |

The greenest-hour sensors only count hours that have not started yet, so
their time always lies ahead. Once the greenest hour starts, they move on to
the next one; whether the current hour is green is what **Index** and
**Green now** show, and whether it is as green as it gets is what
**Greenest now** shows. Of several hours with the same index, the earliest
counts as the greenest.

The API often gives the same top index for many hours in a row, sometimes
for most of the forecast. The greenest-hour sensors then name the next hour,
every hour, although the current hour is just as green. Two attributes show
such a plateau: `same_index_hours` counts the hours of the sensor's window
with the greenest index, and `same_index_until` is the end of the unbroken
run of them that starts with the greenest hour. In that case **Greenest now**
is on, and there is no point in waiting.

### Forecast attribute

The **Index** sensor has an attribute `forecast`: a list with one item per
hour, from the current hour to the end of the forecast.

```yaml
forecast:
  - start: "2026-11-26T13:00:00+00:00"
    end: "2026-11-26T14:00:00+00:00"
    gsi: 51.3
    co2_green: 34
    co2_standard: 178
  - ...
```

It is not stored in the recorder database. Two more attributes, `ewind` and
`esolar`, pass on raw values of the API for the current hour. STROMDAO does
not document them; they are **not** percentages of the power mix.

### When values change

The forecast is fetched once per hour, as STROMDAO's fair use policy asks.
On the full hour the entities switch to the next hour of the stored forecast,
without a new request. They switch one second past the hour, so that a time
trigger on a greenest-hour sensor fires before the sensor moves on.

If a fetch fails, the entities keep showing the last forecast as long as it
covers the current hour, and become unavailable only after that. At times the
API sends a forecast that only starts with the next hour; the current hour
then comes from the previous forecast. The last forecast is kept in Home
Assistant's `.storage` folder, so both also work right after a restart.

The API at times keeps sending the same forecast for days, although every
fetch works. **Forecast changed** shows when a fetch last brought other
values; hours that are over and drop out of the forecast do not count.
Normally the values change several times a day, so more than about six
hours without a change points to stale data at the API. Answers can also
come from a cache in front of the API for up to four hours. After an update
from 0.1.0-rc.2 the sensor is *unknown* until the forecast changes for the
first time.

## Examples

The entity IDs below are those of an English installation for Berlin; yours
follow your city and language. Look them up under
**Settings → Devices & services → GrünstromIndex**.

Start the dishwasher when the power gets green:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.grunstromindex_berlin_green_now
    to: "on"
conditions:
  - condition: state
    entity_id: input_boolean.dishwasher_ready
    state: "on"
actions:
  - action: switch.turn_on
    target:
      entity_id: switch.dishwasher
```

Start at the greenest hour of the next 24 hours (the time trigger fires at
the start of that hour and follows the sensor when the forecast changes):

```yaml
triggers:
  - trigger: time
    at: sensor.grunstromindex_berlin_greenest_hour_next_24_h
```

Start the dishwasher once it is ready and no coming hour is greener. The
second trigger covers a dishwasher that gets ready while the sensor is
already on:

```yaml
triggers:
  - trigger: state
    entity_id:
      - binary_sensor.grunstromindex_berlin_greenest_now
      - input_boolean.dishwasher_ready
    to: "on"
conditions:
  - condition: state
    entity_id: binary_sensor.grunstromindex_berlin_greenest_now
    state: "on"
  - condition: state
    entity_id: input_boolean.dishwasher_ready
    state: "on"
actions:
  - action: switch.turn_on
    target:
      entity_id: switch.dishwasher
```

Average index of the next three hours, as a template:

```jinja
{% set hours = state_attr('sensor.grunstromindex_berlin_index', 'forecast')[:3] %}
{{ (hours | map(attribute='gsi') | sum / hours | count) | round(1) }}
```

Get a notification when the forecast has not changed for six hours (the
template is checked every minute and stays off while the sensor is
*unknown*):

```yaml
triggers:
  - trigger: template
    value_template: >
      {% set changed = states('sensor.grunstromindex_berlin_forecast_changed')
         | as_datetime(none) %}
      {{ changed is not none and now() - changed > timedelta(hours=6) }}
actions:
  - action: persistent_notification.create
    data:
      title: GrünstromIndex
      message: The forecast has not changed for six hours.
```

## Energy dashboard

The CO₂ card of the Home Assistant energy dashboard only works with the
[Electricity Maps](https://www.home-assistant.io/integrations/co2signal/)
integration. This integration does not pretend to be it, so its CO₂ sensors
do not show up there. Use them in your own cards and automations.

## Fair use, token and stored data

- **Fair use:** one request per hour and zip code, as asked in STROMDAO's
  [fair use policy](https://corrently.io/books/stromdao-gmbh/page/fair-use-policy).
- **Token:** use without a token is marked as deprecated by the API. The
  integration therefore fetches a free token (no account, valid for seven
  days) and renews it a day before it expires. The token is sent as a query
  parameter, because the API ignores it in a header. The free token is kept
  in memory only; no token is ever written to the log or to `.storage`.
- **Stored data:** the last forecast (zip code, city, the hourly values and
  when they last changed) is kept in `.storage/gruenstromindex.<entry id>`
  and deleted with the entry.
- **Data licence:** see [License](#license).

## Troubleshooting

- **"The API has no forecast for this zip code":** the zip code is unknown to
  the API. Only German zip codes work.
- **"The GrünstromIndex API has no forecast for any zip code at the
  moment":** the API answers, but has no forecast at all. This is an outage
  at STROMDAO; try again later.
- **Log warning "Update failed, keeping the previous forecast: The API sent
  no forecast (gsi_forecast_unavailable)":** the same outage, after setup.
  The entities keep the last forecast while it covers the current hour. The
  log says "Updates work again" once the API has a forecast again.
- **Entities unavailable:** the API could not be reached for longer than the
  stored forecast lasts. Check the log for `gruenstromindex`.
- **Entities unavailable right after setting up, until the full hour:** the
  API sent a forecast that starts with the next hour, and a new entry has no
  previous forecast to fill in. The values come back on the full hour; a
  debug log line says so ("no data for the current hour").
- **Forecast changed is hours old:** the API keeps sending the same
  forecast. The integration still fetches every hour and shows new values
  as soon as the API has them.
- **Log warning about the token:** the API did not accept your own token and
  answered anonymously. Check it, or clear it under **Configure**.
- **Diagnostics:** the integration entry offers **Download diagnostics**.
  Zip code, city and tokens are removed from the file.
- **Debug logging:** enable it on the integration entry, or add
  `custom_components.gruenstromindex: debug` under `logger:` → `logs:` in
  `configuration.yaml`. The log shows each fetch, the token handling and
  the stored forecast. It names the entry by its ID, not by the zip code,
  and never contains a token, so it can be shared as it is.

## Removal

1. **Settings → Devices & services → GrünstromIndex** → three-dot menu of the
   entry → **Delete**. This also deletes its stored forecast.
2. Optional: **Settings → Marketplace** → **GrünstromIndex** → three-dot menu
   → **Uninstall**, then restart Home Assistant. After a manual installation,
   delete the folder `custom_components/gruenstromindex` instead.
3. Nothing else to clean up: the free token expires after seven days.

## Kurzfassung auf Deutsch

**Archiviert:** Bei Prüfungen im November und Dezember 2026 passten die
Prognosen der API nicht zum tatsächlichen Ökostromanteil. Die Integration
funktioniert, ihre Werte taugen derzeit aber nicht als Hinweis auf grünen
Strom. Das Projekt wird später vielleicht neu geprüft.

Inoffizielle Integration für den
[GrünstromIndex](https://corrently.io/books/grunstromindex) von STROMDAO: Anteil
lokaler erneuerbarer Energie an einer deutschen Postleitzahl, stündlich, mit
Prognose für die nächsten vier bis fünf Tage.

- **Installation:** über den Marketplace (HACS) unter
  **Einstellungen → Marketplace**. Findet die Suche nichts, die Integration
  dort über einen Link mit `dabo53ck/gruenstromindex-ha` hinzufügen.
- **Einrichtung:** **Einstellungen → Geräte & Dienste → Integration
  hinzufügen → GrünstromIndex**, dann nur die Postleitzahl. Ein kostenloser
  API-Token wird automatisch geholt; ein eigener Token ist optional.
- **Entitäten:** Index, CO₂ Ökostrom, CO₂ Standardmix, Solar-Teilindex,
  grünste Stunde heute und in den nächsten 24 h (nur kommende Stunden, der
  Wert liegt immer in der Zukunft), Binärsensor „Gerade grün“ mit
  einstellbarem Schwellwert (Standard 50) und Binärsensor „Jetzt am
  grünsten“ (keine Stunde der nächsten 24 h ist grüner als die aktuelle).
  Die Stundenprognose steht im Attribut `forecast` des Index-Sensors.
- **Gleichstand:** Die API liefert oft viele Stunden mit demselben
  Höchstwert. Dann nennen die Grünste-Stunde-Sensoren jede Stunde die
  nächste; die Attribute `same_index_hours` und `same_index_until` zeigen
  das Plateau, und „Jetzt am grünsten“ ist an.
- **Abruf:** einmal pro Stunde (Fair Use). Zur vollen Stunde wechseln die Werte
  ohne neuen Abruf auf die nächste Prognosestunde.
- **Aktualität:** Der Diagnose-Sensor „Prognose geändert“ zeigt, wann ein
  Abruf zuletzt andere Werte gebracht hat, das Attribut `forecast_end` das
  Ende der Prognose. Mehr als etwa sechs Stunden ohne Änderung deuten auf
  veraltete Daten bei der API hin.
- **Daten:** STROMDAO GmbH, Lizenz CC BY-NC-SA 4.0, nur nichtkommerzielle
  Nutzung. Kein offizielles Projekt von STROMDAO.

## License

[MIT](LICENSE)

The data: GrünstromIndex by [STROMDAO GmbH](https://corrently.io/), licensed
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).
Non-commercial use only. Every entity carries this attribution.
