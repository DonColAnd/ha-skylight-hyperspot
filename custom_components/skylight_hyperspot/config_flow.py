"""Configuration flow for Skylight Hyperspot."""

import voluptuous as vol
from yarl import URL

from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SkylightApiError, SkylightHyperspotApi
from .const import CONF_HOST, CONF_NAME, DOMAIN


def _normalize_host(value: str) -> str:
    """Accept an address or hostname, not a URL, credentials or path."""
    host = value.strip().lower()
    if not host or any(c.isspace() or c in "/?#@" for c in host):
        raise ValueError("Invalid lamp address")
    url = URL(f"http://{host}")
    if not url.raw_host or url.user or url.password or url.path != "/":
        raise ValueError("Invalid lamp address")
    # Accessing port also validates it, and removes an explicit default port.
    port = url.port
    if port is None or not 1 <= port <= 65535:
        raise ValueError("Invalid lamp port")
    hostname = url.raw_host
    if ":" in hostname:
        hostname = f"[{hostname}]"
    return hostname if port == 80 else f"{hostname}:{port}"


class SkylightConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def _abort_duplicate(self, host: str) -> None:
        self._async_abort_entries_match({CONF_HOST: host})
        # Entries created before normalization may contain case/spacing or :80.
        for entry in self._async_current_entries(include_ignore=False):
            try:
                existing = _normalize_host(entry.data[CONF_HOST])
            except (KeyError, ValueError):
                continue
            if existing == host:
                self._async_abort_entries_match({CONF_HOST: entry.data[CONF_HOST]})

    async def async_step_user(self, user_input=None):
        errors = {}

        if user_input is not None:
            try:
                host = _normalize_host(user_input[CONF_HOST])
            except ValueError:
                errors[CONF_HOST] = "cannot_connect"
            else:
                self._abort_duplicate(host)
                api = SkylightHyperspotApi(host, async_get_clientsession(self.hass))
                try:
                    await api.firmware()
                except SkylightApiError:
                    errors["base"] = "cannot_connect"
                else:
                    # Check again after network I/O in case another flow finished.
                    self._abort_duplicate(host)
                    return self.async_create_entry(
                        title=user_input[CONF_NAME],
                        data={**user_input, CONF_HOST: host},
                    )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Required(CONF_HOST): str,
                        vol.Required(CONF_NAME, default="Skylight Hyperspot"): str,
                    }
                ),
                user_input,
            ),
            errors=errors,
        )
