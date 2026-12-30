from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from urllib.parse import quote
from yarl import URL

from aiohttp import ClientError, ClientSession

from .const import AUTO_COMMAND, DEFAULT_TIMEOUT


class SkylightApiError(Exception):
    """Raised when the Skylight Hyperspot cannot be reached."""


@dataclass(frozen=True)
class LampStatus:
    """AQCT-3 actual PWM output, not the last commanded setting."""

    schedule: bool
    cold_pwm: int
    warm_pwm: int

    @staticmethod
    def _channel(pwm: int) -> float:
        # AQCT-3 firmware 1.6.5.U.0: nonzero 0–10000 input maps to
        # 22 + 978 * fraction, with integer rounding. Zero is exactly off.
        return 0.0 if pwm == 0 else max(0.0, min(1.0, (pwm - 22) / 978))

    @property
    def channels(self) -> tuple[float, float]:
        return self._channel(self.cold_pwm), self._channel(self.warm_pwm)


def parse_status(body: str) -> LampStatus | None:
    """Recognize the observed AQCT-3 g7 response; discard all private fields.

    Device/network metadata can vary in length and must never be logged.
    The fixed trailing block is stable in the two observed layouts.
    Unknown models/formats deliberately return no status.
    """
    fields = body.strip("\r\n").rstrip("\t").split("\t")
    if len(fields) not in (22, 24):
        return None
    try:
        model = bytes.fromhex(fields[1]).decode("utf-16-le")
    except (ValueError, UnicodeError):
        return None
    if model != "AQCT-3" or not re.fullmatch(r"[0-9A-Fa-f]{12}", fields[2]):
        return None
    mode, marker, scale, cold, warm = fields[-16:-11]
    if mode not in ("0", "1") or not marker.isdecimal() or not re.fullmatch(r"[0-9]+\n[0-9]+", scale):
        return None
    if not all(re.fullmatch(r"[0-9]{1,4}", v) for v in (cold, warm)):
        return None
    cold_pwm, warm_pwm = int(cold), int(warm)
    if not all(0 <= v <= 1000 for v in (cold_pwm, warm_pwm)):
        return None
    return LampStatus(mode == "1", cold_pwm, warm_pwm)


@dataclass
class SkylightHyperspotApi:
    """Small local HTTP API client for Skylight Hyperspot."""

    host: str
    session: ClientSession
    timeout: int = DEFAULT_TIMEOUT
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False, repr=False)
    command_lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False, repr=False)
    preview: object | None = field(default=None, init=False, repr=False)
    on_schedule: Callable[[], Awaitable[None]] | None = field(default=None, init=False, repr=False)
    on_preview: Callable[[], Awaitable[None]] | None = field(default=None, init=False, repr=False)

    @property
    def base_url(self) -> str:
        return f"http://{self.host}"

    async def _get(self, params: str, *, key: str = "params") -> str:
        url = f"{self.base_url}/scheduleSettings"
        try:
            async with self._lock, asyncio.timeout(self.timeout):
                async with self.session.get(
                    url, params={key: params}, allow_redirects=False
                ) as response:
                    response.raise_for_status()
                    if response.status != 200:
                        raise SkylightApiError(f"Unexpected HTTP status {response.status}")
                    return await response.text()
        except (TimeoutError, ClientError, UnicodeError) as err:
            raise SkylightApiError(str(err)) from err

    async def set_manual(self, cold: int, warm: int) -> str:
        cold = max(0, min(10000, int(cold)))
        warm = max(0, min(10000, int(warm)))
        response = (await self._get(f"h_2_{cold}_{warm}:")).strip()
        if response != "Lamp is in manual mode.":
            raise SkylightApiError("Controller did not acknowledge manual mode")
        return response

    async def turn_off(self) -> str:
        return await self.set_manual(0, 0)

    async def auto(self) -> str:
        # Known command from reverse engineering: returns "Lamp is turned on."
        response = (await self._get(AUTO_COMMAND)).strip()
        if response != "Lamp is turned on.":
            raise SkylightApiError("Controller did not acknowledge automatic mode")
        return response

    async def firmware(self) -> str:
        firmware = (await self._get("n")).strip()
        # A captive portal / generic HTML response is not a lamp firmware reply.
        if not re.fullmatch(r"[0-9]+(?:\.[0-9A-Za-z]+){2,5}", firmware):
            raise SkylightApiError("Invalid firmware response")
        return firmware

    async def model(self) -> str:
        return await self._get("o")

    async def status(self) -> LampStatus | None:
        """Read actual AQCT-3 outputs via the observed read-only g7 query."""
        return parse_status(await self._get("g7", key="ctrl"))

    async def schedule_command(self, command: str) -> str:
        """Use the verified legacy wire format; this path can change the lamp."""
        if not re.fullmatch(r"(?:7_[0-9;:_.]+|g_[0-9;:]+|r)", command):
            raise SkylightApiError("Invalid native schedule command")
        url = URL(f"{self.base_url}/scheduleSettings?params={quote(command, safe=';:_')}", encoded=True)
        try:
            async with self._lock, asyncio.timeout(self.timeout):
                async with self.session.get(url, allow_redirects=False) as response:
                    response.raise_for_status()
                    if response.status != 200:
                        raise SkylightApiError("Unexpected schedule HTTP status")
                    return await response.text()
        except (TimeoutError, ClientError, UnicodeError) as err:
            raise SkylightApiError("Schedule communication failed") from err
