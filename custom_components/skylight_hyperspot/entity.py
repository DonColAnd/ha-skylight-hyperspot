"""Shared reachability polling for the Skylight lamp entities."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import Entity

from .api import SkylightApiError, SkylightHyperspotApi


class SkylightEntity(Entity):
    """Poll only reachability: the API cannot read current lighting settings."""

    _attr_should_poll = True
    _attr_available = False

    def __init__(self, api: SkylightHyperspotApi) -> None:
        self.api = api
        self._command_lock = asyncio.Lock()

    async def async_update(self) -> None:
        """Keep probing even when unavailable, and recover without a reload."""
        async with self._command_lock:
            try:
                await self.api.firmware()
            except SkylightApiError:
                self._attr_available = False
            else:
                self._attr_available = True

    async def _async_command(
        self, command: Callable[[], Awaitable[str]], error_message: str
    ) -> None:
        """Execute a command while the caller owns the entity lock."""
        try:
            await command()
        except SkylightApiError as err:
            self._attr_available = False
            self.async_write_ha_state()
            raise HomeAssistantError(error_message) from err
        self._attr_available = True
