from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ColorMode,
    LightEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.restore_state import ExtraStoredData, RestoreEntity

from .api import LampStatus, SkylightApiError, SkylightHyperspotApi
from .const import (
    CONF_NAME,
    DEFAULT_BRIGHTNESS,
    DEFAULT_KELVIN,
    DOMAIN,
    MAX_KELVIN,
    MIN_KELVIN,
    POLL_INTERVAL_SECONDS,
)
from .entity import SkylightEntity

SCAN_INTERVAL = timedelta(seconds=POLL_INTERVAL_SECONDS)
# Short, read-only follow-up after returning to Auto; ordinary polling remains 60 s.
AUTO_SETTLE_DELAYS = (0.5, 1, 2, 4, 8)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    api: SkylightHyperspotApi = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([SkylightHyperspotLight(api, entry)], update_before_add=True)


@dataclass
class SkylightLightStoredData(ExtraStoredData):
    """Persist the last successful command, including during an outage."""

    is_on: bool | None
    brightness: int
    kelvin: int
    mode: str | None = None
    had_readback: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "is_on": self.is_on,
            ATTR_BRIGHTNESS: self.brightness,
            ATTR_COLOR_TEMP_KELVIN: self.kelvin,
            "mode": self.mode,
            "had_readback": self.had_readback,
        }


class SkylightHyperspotLight(SkylightEntity, LightEntity, RestoreEntity):
    """Skylight Hyperspot light entity."""

    _attr_has_entity_name = True
    _attr_assumed_state = True
    _attr_should_poll = True
    _attr_name = None
    _attr_supported_color_modes = {ColorMode.COLOR_TEMP}
    _attr_color_mode = ColorMode.COLOR_TEMP
    _attr_min_color_temp_kelvin = MIN_KELVIN
    _attr_max_color_temp_kelvin = MAX_KELVIN

    def __init__(self, api: SkylightHyperspotApi, entry: ConfigEntry) -> None:
        super().__init__(api)
        self.entry = entry

        name = entry.data[CONF_NAME]

        self._attr_unique_id = f"{entry.entry_id}_light"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": name,
            "manufacturer": "Skylight",
            "model": "Hyperspot",
        }

        self._attr_is_on = None
        self._attr_brightness = DEFAULT_BRIGHTNESS
        self._attr_color_temp_kelvin = DEFAULT_KELVIN
        self._manual_brightness = DEFAULT_BRIGHTNESS
        self._manual_kelvin = DEFAULT_KELVIN
        self._mode: str | None = None
        self._had_readback = False
        self._live_readback = False
        self._settle_cancel = None
        self._settle_generation = 0

    @staticmethod
    def _valid_int(value: Any, minimum: int, maximum: int, default: int) -> int:
        if type(value) is int and minimum <= value <= maximum:
            return value
        return default

    async def async_added_to_hass(self) -> None:
        """Restore HA's last known settings without sending any lamp command."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        extra = await self.async_get_last_extra_data()
        values = extra.as_dict() if extra is not None else {}
        attributes = last.attributes if last is not None else {}
        self._manual_brightness = self._valid_int(
            values.get(ATTR_BRIGHTNESS, attributes.get(ATTR_BRIGHTNESS)),
            1, 255, DEFAULT_BRIGHTNESS,
        )
        self._manual_kelvin = self._valid_int(
            values.get(ATTR_COLOR_TEMP_KELVIN, attributes.get(ATTR_COLOR_TEMP_KELVIN)),
            MIN_KELVIN, MAX_KELVIN, DEFAULT_KELVIN,
        )
        self._had_readback = self._had_readback or values.get("had_readback") is True
        if not self._live_readback:
            self._mode = values.get("mode") if values.get("mode") in ("manual", "schedule") else None
            self._attr_brightness = self._manual_brightness
            self._attr_color_temp_kelvin = self._manual_kelvin
            # A restored manual value is not a measurement of a running schedule.
            if self._mode == "schedule" or self._had_readback:
                self._attr_is_on = None
            elif type(values.get("is_on")) is bool:
                self._attr_is_on = values["is_on"]
            elif last is not None and last.state in (STATE_ON, STATE_OFF):
                self._attr_is_on = last.state == STATE_ON
        self.api.on_schedule = self._async_schedule_activated
        self.api.on_preview = self._async_preview_changed
        self.async_on_remove(self._remove_schedule_listener)

    def _remove_schedule_listener(self) -> None:
        self._cancel_settle()
        if self.api.on_schedule == self._async_schedule_activated:
            self.api.on_schedule = None
        if self.api.on_preview == self._async_preview_changed:
            self.api.on_preview = None

    def _cancel_settle(self):
        self._settle_generation += 1
        if self._settle_cancel is not None:
            self._settle_cancel()
            self._settle_cancel = None

    def _schedule_settle(self, generation, index=0):
        """Poll observed output briefly without delaying a service response."""
        if index >= len(AUTO_SETTLE_DELAYS):
            return

        async def followup(_now):
            if generation != self._settle_generation:
                return
            async with self._command_lock:
                if generation != self._settle_generation:
                    return
                self._settle_cancel = None
                if not await self._read_actual_status():
                    # Existing regular polling handles recovery. Do not invent output.
                    self._mode = "schedule"
                    self._attr_is_on = None
                self.async_write_ha_state()
                if generation == self._settle_generation:
                    self._schedule_settle(generation, index + 1)

        self._settle_cancel = async_call_later(self.hass, AUTO_SETTLE_DELAYS[index], followup)

    @property
    def extra_restore_state_data(self) -> ExtraStoredData:
        return SkylightLightStoredData(
            self._attr_is_on, self._manual_brightness, self._manual_kelvin,
            self._mode, self._had_readback,
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "operating_mode": self._mode or "unknown",
            "state_source": "reported_pwm" if self._live_readback else (
                "assumed" if self._attr_is_on is not None else "unknown"
            ),
        }

    def _apply_status(self, status: LampStatus) -> None:
        self._had_readback = self._live_readback = True
        self._attr_assumed_state = False
        self._attr_available = True
        self._mode = "schedule" if status.schedule else "manual"
        self._attr_is_on = bool(status.cold_pwm or status.warm_pwm)
        if not self._attr_is_on:
            # Keep the last manual preference, not the schedule's zero output.
            self._attr_brightness = self._manual_brightness
            self._attr_color_temp_kelvin = self._manual_kelvin
            return
        cold, warm = status.channels
        intensity = max(cold, warm)
        self._attr_brightness = max(1, round(255 * intensity))
        if intensity > 0:
            mix = 50 * warm / cold if cold >= warm else 100 - 50 * cold / warm
            self._attr_color_temp_kelvin = round(MAX_KELVIN - mix / 100 * (MAX_KELVIN - MIN_KELVIN))

    async def _read_actual_status(self) -> bool:
        """Called under the shared command lock; never expose raw g7 fields."""
        try:
            status = await self.api.status()
        except SkylightApiError:
            status = None
        if status is not None:
            self._apply_status(status)
            return True
        self._live_readback = False
        self._attr_assumed_state = True
        if self._mode == "schedule" or self._had_readback:
            self._attr_is_on = None
        return False

    async def async_update(self) -> None:
        """Poll actual output, with firmware-only recovery on unknown models."""
        async with self._command_lock:
            if not await self._read_actual_status():
                try:
                    await self.api.firmware()
                except SkylightApiError:
                    self._attr_available = False
                else:
                    self._attr_available = True

    async def _async_schedule_activated(self) -> None:
        """The button owns the shared lock; invalidate old manual output now."""
        self._cancel_settle()
        self._mode = "schedule"
        self._attr_is_on = None
        self._attr_available = True
        await self._read_actual_status()
        self.async_write_ha_state()
        # The controller can acknowledge Auto before its PWM has settled.
        # An immediately reported manual level may be stale; keep checking briefly.
        self._schedule_settle(self._settle_generation)

    async def _async_preview_changed(self) -> None:
        """A preview command is manual, not a request to resume the schedule."""
        self._cancel_settle()
        self._mode = "manual"
        self._attr_available = True
        await self._read_actual_status()
        self.async_write_ha_state()

    def _kelvin_to_mix(self, kelvin: int) -> int:
        """Map Kelvin to the app-like mix slider.

        0 = cold, 50 = both 100%, 100 = warm.
        Low Kelvin should be warm, high Kelvin should be cold.
        """
        kelvin = max(MIN_KELVIN, min(MAX_KELVIN, kelvin))

        # MIN_KELVIN -> 100 warm
        # MAX_KELVIN -> 0 cold
        return round(
            (MAX_KELVIN - kelvin)
            / (MAX_KELVIN - MIN_KELVIN)
            * 100
        )

    def _calculate_values(self, brightness: int, kelvin: int) -> tuple[int, int]:
        intensity = brightness / 255
        mix = self._kelvin_to_mix(kelvin)

        if mix <= 50:
            cold_percent = 100
            warm_percent = round((mix / 50) * 100)
        else:
            cold_percent = round(((100 - mix) / 50) * 100)
            warm_percent = 100

        cold = round(cold_percent / 100 * 10000 * intensity)
        warm = round(warm_percent / 100 * 10000 * intensity)

        return cold, warm

    async def async_turn_on(self, **kwargs: Any) -> None:
        # Keep commands awaited so failures reach Home Assistant's service caller.
        # Commit assumed state only once the lamp acknowledges the command.
        async with self._command_lock:
            self._cancel_settle()
            brightness = kwargs.get(ATTR_BRIGHTNESS, self._attr_brightness if self._attr_is_on else self._manual_brightness)
            kelvin = kwargs.get(ATTR_COLOR_TEMP_KELVIN, self._attr_color_temp_kelvin if self._attr_is_on else self._manual_kelvin)
            cold, warm = self._calculate_values(brightness, kelvin)
            await self._async_command(
                lambda: self.api.set_manual(cold, warm),
                "Could not set the Skylight Hyperspot light. Check the connection.",
            )
            self._mode = "manual"
            self._attr_is_on = True
            self._manual_brightness = self._attr_brightness = brightness
            self._manual_kelvin = self._attr_color_temp_kelvin = kelvin
            await self._read_actual_status()
            self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        async with self._command_lock:
            self._cancel_settle()
            await self._async_command(
                self.api.turn_off,
                "Could not turn off the Skylight Hyperspot light. Check the connection.",
            )
            self._mode = "manual"
            self._attr_is_on = False
            await self._read_actual_status()
            self.async_write_ha_state()
