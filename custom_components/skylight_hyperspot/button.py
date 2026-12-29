from __future__ import annotations

from datetime import timedelta

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import SkylightHyperspotApi
from .const import CONF_NAME, DOMAIN, POLL_INTERVAL_SECONDS
from .entity import SkylightEntity

SCAN_INTERVAL = timedelta(seconds=POLL_INTERVAL_SECONDS)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    api: SkylightHyperspotApi = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([SkylightHyperspotAutoButton(api, entry)], update_before_add=True)


class SkylightHyperspotAutoButton(SkylightEntity, ButtonEntity):
    """Button to send the currently known auto/resume command."""

    _attr_has_entity_name = True
    _attr_should_poll = True
    _attr_name = "Auto / Schedule"

    def __init__(
        self,
        api: SkylightHyperspotApi,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(api)
        self.entry = entry

        name = entry.data[CONF_NAME]

        self._attr_unique_id = f"{entry.entry_id}_auto_button"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": name,
            "manufacturer": "Skylight",
            "model": "Hyperspot",
        }

    async def async_press(self) -> None:
        async with self._command_lock:
            await self._async_command(
                self.api.auto,
                "Could not resume the Skylight Hyperspot schedule. Check the connection.",
            )
            if self.api.on_schedule is not None:
                await self.api.on_schedule()
            self.async_write_ha_state()
