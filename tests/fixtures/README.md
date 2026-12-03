# Test fixtures

Real answers of the GrünstromIndex API (`api.corrently.io/v2.0/gsi/prediction`),
fetched for the public example zip code 10117 (Berlin-Mitte) and for the
unknown zip code 00000. Signatures and `iat` were removed to keep the files
small.

- `prediction_10117.json`: forecast fetched with an accepted token (2026-11-26).
- `provisioning_anonymous.json`: the `provisioning` block of an anonymous answer
  (no or invalid token).
- `unknown_zip.json`: answer for the unknown zip code 00000 (2026-11-26).
- `forecast_unavailable.json`: anonymous answer for 10117 during an outage of
  the forecast (2026-12-03). It looks like `unknown_zip.json`: the API answers
  an unknown zip code and an outage the same way.

The data: GrünstromIndex by STROMDAO GmbH (corrently.io), licensed
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).
