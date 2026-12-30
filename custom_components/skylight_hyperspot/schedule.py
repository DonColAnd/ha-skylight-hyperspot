"""Native AQCT-3 integer daily schedules (verified firmware 1.6.5.U.0)."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
import struct
import zlib

FIRMWARE = "1.6.5.U.0"
MAX_POINTS = 10
DAY_SECONDS = 86400


@dataclass(frozen=True)
class Point:
    seconds: int
    colour: int
    intensity: int

    def as_dict(self):
        h, rem = divmod(self.seconds, 3600)
        m, s = divmod(rem, 60)
        return {"time": f"{h:02d}:{m:02d}:{s:02d}", "colour": self.colour,
                "intensity": self.intensity}


def validate(points: tuple[Point, ...]) -> tuple[Point, ...]:
    if not 2 <= len(points) <= MAX_POINTS:
        raise ValueError("A daily schedule needs 2–10 points.")
    prev = -60
    for p in points:
        if any(type(v) is not int for v in (p.seconds, p.colour, p.intensity)):
            raise ValueError("Use integer times, colour and brightness.")
        # Firmware has internal boundary points at 00:00:01 and 23:59:58.
        if not 30 <= p.seconds <= 86397:
            raise ValueError("Time must be between 00:00:30 and 23:59:57.")
        if p.seconds - prev < 60:
            raise ValueError("Points must be in time order, at least one minute apart.")
        if not 0 <= p.colour <= 200 or not 0 <= p.intensity <= 100:
            raise ValueError("Colour must be 0–200; brightness 0–100%.")
        prev = p.seconds
    return points


def parse_schedule(raw: str) -> tuple[Point, ...]:
    # The controller may include one final colon, but nothing else.
    data = raw.strip("\r\n")
    if len(data) > 1024 or not re.fullmatch(r"[0-9;:]+", data):
        raise ValueError("Unrecognized native schedule.")
    if data.endswith(":"):
        data = data[:-1]
    result = []
    for row in data.split(":"):
        if not re.fullmatch(r"\d{1,2};\d{1,2};\d{1,2};\d{1,3};\d{1,3}", row):
            raise ValueError("Invalid native schedule point.")
        h, m, s, c, i = map(int, row.split(";"))
        if h > 23 or m > 59 or s > 59:
            raise ValueError("Invalid clock time.")
        result.append(Point(3600*h + 60*m + s, c, i))
    return validate(tuple(result))


def from_json(rows: list) -> tuple[Point, ...]:
    if not isinstance(rows, list) or not 2 <= len(rows) <= MAX_POINTS:
        raise ValueError("A daily schedule needs 2–10 points.")
    points = []
    for p in rows:
        if not isinstance(p, dict) or set(p) != {"time", "colour", "intensity"}:
            raise ValueError("Each point needs time, colour and intensity.")
        t = p["time"]
        if not isinstance(t, str) or not re.fullmatch(r"\d{2}:\d{2}(?::\d{2})?", t):
            raise ValueError("Use HH:MM or HH:MM:SS.")
        h, m, *rest = map(int, t.split(":"))
        s = rest[0] if rest else 0
        if h > 23 or m > 59 or s > 59:
            raise ValueError("Invalid clock time.")
        points.append(Point(3600*h + 60*m + s, p["colour"], p["intensity"]))
    return validate(tuple(points))


def raw_schedule(points: tuple[Point, ...]) -> str:
    return ":".join(f"{p.seconds//3600};{p.seconds%3600//60};{p.seconds%60};{p.colour};{p.intensity}"
                    for p in validate(points))


def revision(points: tuple[Point, ...]) -> str:
    return hashlib.sha256(raw_schedule(points).encode("ascii")).hexdigest()


def expanded_points(points: tuple[Point, ...]):
    """Add the native wraparound points and a breakpoint at the mix crossover."""
    first, last = validate(points)[0], points[-1]
    overnight = DAY_SECONDS - last.seconds
    fraction = overnight / (overnight + first.seconds)
    colour = last.colour + int((first.colour - last.colour) * fraction)
    brightness = last.intensity + (first.intensity - last.intensity) * fraction
    source = [(1, colour, brightness)] + [(p.seconds, p.colour, float(p.intensity)) for p in points] + [(86398, colour, brightness)]
    output = [source[0]]
    for a, b in zip(source, source[1:]):
        if (a[1] < 100 < b[1]) or (b[1] < 100 < a[1]):
            f = (100-a[1]) / (b[1]-a[1])
            t = int(a[0]+(b[0]-a[0])*f)
            if not a[0] < t < b[0]:
                raise ValueError("A colour transition is too close to a time boundary.")
            output.append((t, 100, a[2]+(b[2]-a[2])*f))
        output.append(b)
    return output


@dataclass(frozen=True)
class Payload:
    compiled: str
    raw: str
    compiled_crc: str
    raw_crc: str


def compile_schedule(points: tuple[Point, ...]) -> Payload:
    expanded = expanded_points(points)
    binary = bytearray()
    records = []
    for index, (t, colour, intensity) in enumerate(expanded):
        h, rem = divmod(t, 3600)
        m, s = divmod(rem, 60)
        cold, warm = min(100, 200-colour), min(100, colour)
        # Match the wire precision, then calculate CRC over the transmitted floats.
        values = [f"{v:.3f}" for v in (intensity, intensity, cold, warm)]
        control = 18 if index == len(expanded)-1 else 3
        records.append(f"_{control};{h};{m};{s};" + ";".join(values) + ";")
        binary.extend(struct.pack("<BBBffffB", s, m, h, *(float(v) for v in values), control))
    data = raw_schedule(points)
    return Payload("7_" + str(len(expanded)) + "".join(records) + ":",
                   "g_" + data,
                   f"{zlib.crc32(binary):08X}", f"{zlib.crc32(data.encode('ascii')):08X}")
