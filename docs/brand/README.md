# Brand assets

The mark: a green house (Home Assistant) with a white leaf (green power) and a
lightning bolt cut out of the leaf. It is an original drawing, neither the
Home Assistant logo nor a STROMDAO logo. The house shape is the same as in
[patchmon-hass](https://github.com/dabo53ck/patchmon-hass).

| Light | Dark | |
| --- | --- | --- |
| `icon.png` (256) / `icon@2x.png` (512) | `dark_icon.png` / `dark_icon@2x.png` | Square app icon |
| `logo.png` / `logo@2x.png` | `dark_logo.png` / `dark_logo@2x.png` | Wordmark ("GrünstromIndex-HA" + "Green power forecast for Home Assistant") |

Colours: house `#2BA84A` (dark variant `#3CC761`, brighter for dark
backgrounds), leaf `#FFFFFF`, bolt in the house colour. Wordmark text
`#1B2B45` / `#64748B` (dark variant `#E2E8F0` / `#94A3B8`).

The PNGs live in
[`custom_components/gruenstromindex/brand/`](../../custom_components/gruenstromindex/brand/):
Home Assistant (2026.3 and newer) loads them directly from there and picks
the `dark_*` variant in dark mode; no `home-assistant/brands` PR is needed.
This folder holds the matching `*.svg` sources, kept out of the integration
folder because Home Assistant does not use them.

The text in the logo SVGs is converted to outlines (Liberation Sans Bold and
Regular), so it renders the same everywhere. The PNGs are rendered from the
SVGs with [CairoSVG](https://cairosvg.org/).
