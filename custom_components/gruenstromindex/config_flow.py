"""Config flow for the GrünstromIndex: zip code, optional own token."""

from __future__ import annotations

import logging
import re
from typing import Any

from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    REFERENCE_ZIP,
    GsiClient,
    GsiConnectionError,
    GsiError,
    GsiNoForecastError,
    Prediction,
)
from .const import CONF_CITY, CONF_TOKEN, CONF_ZIP_CODE, DOMAIN
from .coordinator import AutoToken, GsiConfigEntry, async_fetch_prediction

try:
    import probatio as vol
except ImportError:  # pragma: no cover - Home Assistant before 2026.9
    import voluptuous as vol  # type: ignore[no-redef]

_LOGGER = logging.getLogger(__name__)

_ZIP_RE = re.compile(r"^\d{5}$")
_TEXT = TextSelector()
_SECRET = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


async def _async_test(
    hass: HomeAssistant, zip_code: str, own_token: str | None
) -> tuple[Prediction | None, dict[str, str]]:
    """Fetch the forecast once; return it or the form errors."""
    client = GsiClient(async_get_clientsession(hass))
    auto_token = AutoToken(client)
    try:
        try:
            prediction = await async_fetch_prediction(
                client, auto_token, zip_code, own_token
            )
        except GsiNoForecastError:
            # Unknown zip code or outage: the API answers both the same way.
            # A forecast for a zip code known to exist means the former.
            await async_fetch_prediction(client, auto_token, REFERENCE_ZIP, own_token)
            return None, {CONF_ZIP_CODE: "invalid_zip"}
    except GsiNoForecastError:
        return None, {"base": "forecast_unavailable"}
    except GsiConnectionError:
        return None, {"base": "cannot_connect"}
    except GsiError:
        _LOGGER.exception("Unexpected answer from the GrünstromIndex API")
        return None, {"base": "unknown"}
    if own_token and not prediction.token_accepted:
        return None, {CONF_TOKEN: "invalid_token"}
    return prediction, {}


def _clean_token(user_input: dict[str, Any]) -> str | None:
    token = str(user_input.get(CONF_TOKEN) or "").strip()
    return token or None


class GsiConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up the GrünstromIndex for one zip code."""

    VERSION = 1
    MINOR_VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: GsiConfigEntry) -> GsiOptionsFlow:
        """Return the options flow."""
        return GsiOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the zip code (and an optional own token), then test it."""
        errors: dict[str, str] = {}
        if user_input is not None:
            zip_code = str(user_input[CONF_ZIP_CODE]).strip()
            token = _clean_token(user_input)
            if not _ZIP_RE.match(zip_code):
                errors[CONF_ZIP_CODE] = "invalid_zip_format"
            else:
                await self.async_set_unique_id(zip_code)
                self._abort_if_unique_id_configured()
                prediction, errors = await _async_test(self.hass, zip_code, token)
                if prediction is not None:
                    city = prediction.city or zip_code
                    return self.async_create_entry(
                        title=f"{city} ({zip_code})",
                        data={CONF_ZIP_CODE: zip_code, CONF_CITY: city},
                        options={CONF_TOKEN: token} if token else {},
                    )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Required(CONF_ZIP_CODE): _TEXT,
                        vol.Optional(CONF_TOKEN): _SECRET,
                    }
                ),
                user_input,
            ),
            errors=errors,
        )


class GsiOptionsFlow(OptionsFlowWithReload):
    """Change or remove the own API token."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the token; an empty field means: use a free one."""
        errors: dict[str, str] = {}
        if user_input is not None:
            token = _clean_token(user_input)
            if token is None:
                return self.async_create_entry(data={})
            _, errors = await _async_test(
                self.hass, self.config_entry.data[CONF_ZIP_CODE], token
            )
            if CONF_ZIP_CODE in errors:
                # This form has no zip code field to show the error at.
                errors = {"base": errors[CONF_ZIP_CODE]}
            if not errors:
                return self.async_create_entry(data={CONF_TOKEN: token})
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Optional(CONF_TOKEN): _SECRET}),
                user_input if user_input is not None else self.config_entry.options,
            ),
            errors=errors,
        )
