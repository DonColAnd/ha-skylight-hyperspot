"""Temporary, leased manual preview. Never writes schedule data."""
from __future__ import annotations

import asyncio
import logging
import secrets
from time import monotonic

from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from .api import SkylightApiError
from .const import DOMAIN
from .schedule import FIRMWARE

_LOGGER = logging.getLogger(__name__)
LEASE_SECONDS = 20
MIN_UPDATE_SECONDS = .3
MAX_SESSION_SECONDS = 900


def channels(intensity: int, colour: int) -> tuple[int, int]:
    if type(intensity) is not int or type(colour) is not int or not 0 <= intensity <= 100 or not 0 <= colour <= 200:
        raise ValueError("Brightness must be 0–100; colour must be 0–200.")
    return intensity * min(100, 200-colour), intensity * min(100, colour)


class Preview:
    """One owner/session per lamp; expire even if the browser disappears."""

    def __init__(self, hass, entry_id, api):
        self.hass = hass
        self.entry_id = entry_id
        self.api = api
        self.token = None
        self.last = None
        self.last_sent = 0.0
        self.deadline = 0.0
        self.maximum = None
        self.cancel = None

    def store(self):
        return Store(self.hass, 1, f"{DOMAIN}.preview.{self.entry_id}", private=True, atomic_writes=True)

    async def mark(self, active):
        data = {"active": active}
        await self.store().async_save(data)
        if await self.store().async_load() != data:
            raise OSError("Preview recovery marker could not be verified.")

    def arm(self, delay=LEASE_SECONDS):
        if self.cancel:
            self.cancel()
        now = monotonic()
        if self.maximum is not None:
            delay = min(delay, max(0, self.maximum - now))
        self.deadline = now + delay
        self.cancel = async_call_later(self.hass, delay, self.expire)

    def clear_timer(self):
        if self.cancel:
            self.cancel()
        self.cancel = None

    async def recover(self):
        """Recover interrupted preview after HA restart, before exposing controls."""
        data = await self.store().async_load()
        if data and data.get("active") is True:
            self.token = secrets.token_urlsafe(24)
            await self.expire(None)

    async def expire(self, _now):
        async with self.api.command_lock:
            if self.token is None:
                return
            # A previous timer may already have fired when a heartbeat renews it.
            if self.deadline > monotonic():
                self.arm(self.deadline - monotonic())
                return
            try:
                await self.finish()
            except (SkylightApiError, ValueError, OSError, TimeoutError):
                _LOGGER.warning("Skylight live preview could not restore automatic mode; retrying in 20 seconds")
                self.maximum = None
                self.arm()

    async def begin(self, status, expected, actual):
        if self.token is not None:
            raise ValueError("Live preview is already active. Stop it or wait for timeout.")
        if expected != actual:
            raise ValueError("Schedule changed; reload before previewing.")
        if not status.schedule:
            raise ValueError("Resume Auto / Schedule before starting live preview.")
        # Durable marker precedes any manual command. The stored plan is untouched.
        await self.mark(True)
        self.token = secrets.token_urlsafe(24)
        self.last = None
        self.last_sent = 0.0
        self.maximum = monotonic() + MAX_SESSION_SECONDS
        self.arm()
        return self.token

    def check(self, token):
        if self.token is None or not secrets.compare_digest(self.token, token):
            raise ValueError("Live preview ended or belongs to another editor.")

    async def update(self, token, intensity, colour):
        self.check(token)
        target = channels(intensity, colour)
        if self.deadline <= monotonic() or self.maximum is None or self.maximum <= monotonic():
            raise ValueError("Live preview expired.")
        if target != self.last:
            # Server-side throttling as well as browser-side coalescing.
            delay = MIN_UPDATE_SECONDS - (monotonic() - self.last_sent)
            if delay > 0:
                await asyncio.sleep(delay)
            self.last_sent = monotonic()
            await self.api.set_manual(*target)
            for attempt in range(2):
                status = await self.api.status()
                if status is not None and not status.schedule and all(
                    abs(observed - wanted / 10000) <= .005
                    for observed, wanted in zip(status.channels, target)
                ):
                    break
                if attempt == 0:
                    await asyncio.sleep(.2)
            else:
                raise SkylightApiError("Live preview output could not be verified.")
            self.last = target
            if self.api.on_schedule is not None:
                await self.api.on_schedule()
        self.arm()
        return {"active": True, "intensity": intensity, "colour": colour}

    async def finish(self):
        """Caller owns command_lock. Restore native Auto, never re-upload points."""
        if self.token is None:
            return
        if await self.api.firmware() != FIRMWARE:
            raise ValueError("Unsupported firmware; cannot verify automatic mode.")
        status = await self.api.status()
        if status is None:
            raise SkylightApiError("Lamp status unavailable.")
        if not status.schedule:
            if (await self.api.auto()).strip() != "Lamp is turned on.":
                raise SkylightApiError("Controller did not acknowledge Auto.")
            status = await self.api.status()
            if status is None or not status.schedule:
                raise SkylightApiError("Automatic mode not confirmed.")
        await self.mark(False)
        self.clear_timer()
        self.token = None
        self.maximum = None
        self.last = None
        if self.api.on_schedule is not None:
            await self.api.on_schedule()

    async def close(self):
        async with self.api.command_lock:
            self.clear_timer()
            if self.token is not None:
                try:
                    await self.finish()
                except (SkylightApiError, ValueError, OSError, TimeoutError):
                    _LOGGER.warning("Skylight preview recovery pending; restore Auto on next setup")
