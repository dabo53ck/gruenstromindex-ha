"""Constants for the GrünstromIndex integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "gruenstromindex"

CONF_ZIP_CODE: Final = "zip_code"
CONF_CITY: Final = "city"
# Own API token (options); without one the integration fetches a free one.
CONF_TOKEN: Final = "token"

# Fair use: one request per hour is what STROMDAO asks for.
UPDATE_INTERVAL: Final = timedelta(hours=1)

DEFAULT_THRESHOLD: Final = 50.0

ATTRIBUTION: Final = (
    "Data: GrünstromIndex by STROMDAO GmbH (corrently.io), CC BY-NC-SA 4.0"
)
DOCUMENTATION_URL: Final = "https://corrently.io/books/grunstromindex"
