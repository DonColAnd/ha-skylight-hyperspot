from __future__ import annotations

from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SkylightHyperspotApi
from .const import CONF_HOST, DOMAIN

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PLATFORMS: list[Platform] = [Platform.LIGHT, Platform.BUTTON]


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register local admin-only editor API and panel once."""
    from .schedule_ws import register
    register(hass)
    if getattr(hass, "http", None) is not None:
        from homeassistant.components.http import StaticPathConfig
        from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL, add_extra_js_url
        from homeassistant.components.panel_custom import async_register_panel
        path = "/skylight_hyperspot/schedule-editor.js"
        await hass.http.async_register_static_paths([
            StaticPathConfig(path, str(Path(__file__).parent / "schedule-editor.js"), False)
        ])
        if DATA_EXTRA_MODULE_URL in hass.data:
            url = path + "?v=0.3.5"
            add_extra_js_url(hass, url)
            await async_register_panel(
                hass, frontend_url_path="skylight-schedule",
                webcomponent_name="skylight-schedule-panel",
                sidebar_title="Skylight", sidebar_icon="mdi:weather-sunset",
                module_url=url, require_admin=True,
            )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Skylight Hyperspot from a config entry."""
    session = async_get_clientsession(hass)
    api = SkylightHyperspotApi(entry.data[CONF_HOST], session)

    from .preview import Preview
    api.preview = Preview(hass, entry.entry_id, api)
    await api.preview.recover()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = api
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        api = hass.data[DOMAIN].pop(entry.entry_id, None)
        if api is not None and api.preview is not None:
            await api.preview.close()
    return unload_ok
