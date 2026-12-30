"""Local, admin-only schedule editor, with transactional checks and durable backup."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import re

try:
    import probatio as vol
except ImportError:
    import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.helpers.storage import Store
from homeassistant.helpers import entity_registry as er
from .api import SkylightApiError
from .const import DOMAIN
from .schedule import FIRMWARE, compile_schedule, from_json, parse_schedule, revision

DELAY = 0.6


class BackupError(OSError):
    """The pre-write backup could not be verified."""


def get_api(hass, entry_id):
    entry = hass.config_entries.async_get_entry(entry_id)
    api = hass.data.get(DOMAIN, {}).get(entry_id)
    if entry is None or entry.domain != DOMAIN or api is None:
        raise ValueError("Select a loaded Skylight integration.")
    return api


def backup_store(hass, entry_id):
    return Store(hass, 1, f"{DOMAIN}.schedule_backup.{entry_id}", private=True, atomic_writes=True)


async def persist_backup(hass, entry_id, data):
    store = backup_store(hass, entry_id)
    try:
        await store.async_save(data)
    except OSError as err:
        raise BackupError("Schedule backup could not be saved.") from err
    # Store logs certain write failures rather than raising. A fresh Store has
    # no pending in-memory data, and async_save invalidates the load cache.
    if await backup_store(hass, entry_id).async_load() != data:
        raise BackupError("Schedule backup could not be verified.")


async def read_plan(api):
    if await api.firmware() != FIRMWARE:
        raise ValueError("Schedule editing is experimental and limited to AQCT-3 firmware " + FIRMWARE + ".")
    status = await api.status()
    if status is None:
        raise ValueError("Unrecognized AQCT-3 status; schedule editing disabled.")
    try:
        points = parse_schedule(await api._get("g31", key="ctrl"))
        other = parse_schedule(await api._get("gs1", key="ctrl"))
    except ValueError as exc:
        raise ValueError("The lamp returned an unsupported schedule format.") from exc
    if points != other:
        raise ValueError("The two lamp readbacks disagree. Reload the plan and try again.")
    return points, status


def snapshot(points, status):
    return {"points": [p.as_dict() for p in points], "revision": revision(points),
            "mode": "schedule" if status.schedule else "manual", "firmware": FIRMWARE}


async def upload(api, points):
    payload = compile_schedule(points)
    response = (await api.schedule_command(payload.compiled)).strip()
    if response != "Schedule has been created and started.":
        raise SkylightApiError("Controller did not acknowledge compiled schedule.")
    await asyncio.sleep(DELAY)
    response = (await api.schedule_command(payload.raw)).strip()
    if response != "Schedule copying to string in progress.":
        raise SkylightApiError("Controller did not acknowledge editable schedule.")
    await asyncio.sleep(DELAY)
    crc_native = (await api._get("ga", key="ctrl")).strip()
    await asyncio.sleep(DELAY)
    crc_editable = (await api._get("gc", key="ctrl")).strip()
    if crc_native != payload.compiled_crc or crc_editable != payload.raw_crc:
        raise SkylightApiError("Controller checksum mismatch.")
    readback, _ = await read_plan(api)
    if readback != points:
        raise SkylightApiError("Staged schedule readback mismatch.")
    response = (await api.schedule_command("r")).strip()
    if response != "Start new schedule in progress.":
        raise SkylightApiError("Controller did not acknowledge saving.")
    await asyncio.sleep(DELAY)
    response = (await api.auto()).strip()
    if response != "Lamp is turned on.":
        raise SkylightApiError("Controller did not acknowledge automatic mode.")
    await asyncio.sleep(DELAY)
    for _ in range(2):
        readback, status = await read_plan(api)
        if readback != points or not status.schedule:
            raise SkylightApiError("Saved schedule or automatic mode did not verify.")
    if ((await api._get("ga", key="ctrl")).strip() != payload.compiled_crc or
            (await api._get("gc", key="ctrl")).strip() != payload.raw_crc):
        raise SkylightApiError("Saved schedule checksum mismatch.")
    return snapshot(readback, status)


async def save_plan(hass, entry_id, expected, rows):
    points = from_json(rows)
    compile_schedule(points)  # Reject invalid transitions before any device writes.
    api = get_api(hass, entry_id)
    async with api.command_lock:
        if getattr(api, "preview", None) is not None and api.preview.token is not None:
            raise ValueError("Stop live preview before saving.")
        old, status = await read_plan(api)
        if revision(old) != expected:
            raise ValueError("Schedule changed since loading. Reload before saving.")
        if not status.schedule:
            raise ValueError("Resume the lamp's automatic mode before saving its schedule.")
        if old == points:
            return snapshot(old, status)
        # A recoverable, per-lamp snapshot is durably stored before any write.
        # If the server cannot save the backup, do not touch the lamp.
        await persist_backup(hass, entry_id, {
            **snapshot(old, status), "saved_at": datetime.now(timezone.utc).isoformat()
        })
        try:
            result = await upload(api, points)
        except (SkylightApiError, ValueError, TimeoutError) as err:
            # First upload can activate volatile data. Try one verified rollback only.
            try:
                if await api.firmware() != FIRMWARE or await api.status() is None:
                    raise SkylightApiError("Unsupported or unreachable lamp")
                await upload(api, old)
            except (SkylightApiError, ValueError, TimeoutError):
                raise SkylightApiError("Save failed; rollback could not be verified. "
                                       "The previous schedule is saved in Backup. "
                                       "Check the lamp before retrying.") from err
            if api.on_schedule is not None:
                await api.on_schedule()
            raise SkylightApiError("Save failed; previous schedule restored and verified.") from err
        if api.on_schedule is not None:
            await api.on_schedule()
        return result


@websocket_api.websocket_command({"type": DOMAIN + "/schedule_entries"})
@websocket_api.require_admin
def entries(hass, connection, msg):
    registry = er.async_get(hass)
    connection.send_result(msg["id"], [
        {"entry_id": e.entry_id, "name": e.title,
         "light_entity": registry.async_get_entity_id("light", DOMAIN, f"{e.entry_id}_light"),
         "auto_entity": registry.async_get_entity_id("button", DOMAIN, f"{e.entry_id}_auto_button")}
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.entry_id in hass.data.get(DOMAIN, {})
    ])


@websocket_api.websocket_command({"type": DOMAIN + "/schedule_read", vol.Required("entry_id"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def read(hass, connection, msg):
    try:
        api = get_api(hass, msg["entry_id"])
        async with api.command_lock:
            points, status = await read_plan(api)
        connection.send_result(msg["id"], snapshot(points, status))
    except (ValueError, SkylightApiError, TimeoutError) as err:
        connection.send_error(msg["id"], "schedule_unavailable", str(err))


@websocket_api.websocket_command({"type": DOMAIN + "/schedule_backup", vol.Required("entry_id"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def backup(hass, connection, msg):
    try:
        get_api(hass, msg["entry_id"])
        data = await backup_store(hass, msg["entry_id"]).async_load()
        connection.send_result(msg["id"], data)
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_entry", str(err))


@websocket_api.websocket_command({"type": DOMAIN + "/schedule_save", vol.Required("entry_id"): str,
                                vol.Required("revision"): str, vol.Required("points"): list})
@websocket_api.require_admin
@websocket_api.async_response
async def save(hass, connection, msg):
    try:
        if not re.fullmatch(r"[0-9a-f]{64}", msg["revision"]):
            raise ValueError("Load a current schedule before saving.")
        # Keep the transaction alive even if the user's browser closes mid-save.
        task = hass.async_create_task(
            save_plan(hass, msg["entry_id"], msg["revision"], msg["points"]),
            "Skylight schedule save",
        )
        result = await asyncio.shield(task)
        connection.send_result(msg["id"], result)
    except (ValueError, SkylightApiError, TimeoutError) as err:
        connection.send_error(msg["id"], "schedule_save_failed", str(err))
    except BackupError:
        connection.send_error(msg["id"], "schedule_save_failed", "Could not save schedule backup; lamp was not changed.")


@websocket_api.websocket_command({"type": DOMAIN + "/schedule_resume", vol.Required("entry_id"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def resume(hass, connection, msg):
    """Explicitly resume the native schedule without altering it."""
    try:
        api = get_api(hass, msg["entry_id"])
        async with api.command_lock:
            if getattr(api, "preview", None) is not None and api.preview.token is not None:
                await api.preview.finish()
            points, status = await read_plan(api)
            if not status.schedule:
                if (await api.auto()).strip() != "Lamp is turned on.":
                    raise SkylightApiError("Controller did not acknowledge automatic mode.")
                points, status = await read_plan(api)
                if not status.schedule:
                    raise SkylightApiError("Automatic mode not confirmed.")
                if api.on_schedule is not None:
                    await api.on_schedule()
        connection.send_result(msg["id"], snapshot(points, status))
    except (ValueError, SkylightApiError, TimeoutError) as err:
        connection.send_error(msg["id"], "schedule_resume_failed", str(err))


@websocket_api.websocket_command({"type": DOMAIN + "/preview_begin", vol.Required("entry_id"): str,
                                vol.Required("revision"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def preview_begin(hass, connection, msg):
    try:
        api = get_api(hass, msg["entry_id"])
        async with api.command_lock:
            points, status = await read_plan(api)
            token = await api.preview.begin(status, msg["revision"], revision(points))
        connection.send_result(msg["id"], {"token": token})
    except (ValueError, SkylightApiError, OSError, TimeoutError) as err:
        connection.send_error(msg["id"], "preview_failed", str(err))


@websocket_api.websocket_command({"type": DOMAIN + "/preview_update", vol.Required("entry_id"): str,
                                vol.Required("token"): str, vol.Required("intensity"): int,
                                vol.Required("colour"): int})
@websocket_api.require_admin
@websocket_api.async_response
async def preview_update(hass, connection, msg):
    try:
        api = get_api(hass, msg["entry_id"])
        async with api.command_lock:
            result = await api.preview.update(msg["token"], msg["intensity"], msg["colour"])
        connection.send_result(msg["id"], result)
    except (ValueError, SkylightApiError, OSError, TimeoutError) as err:
        connection.send_error(msg["id"], "preview_failed", str(err))


@websocket_api.websocket_command({"type": DOMAIN + "/preview_end", vol.Required("entry_id"): str,
                                vol.Required("token"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def preview_end(hass, connection, msg):
    try:
        api = get_api(hass, msg["entry_id"])
        async with api.command_lock:
            api.preview.check(msg["token"])
            await api.preview.finish()
        connection.send_result(msg["id"], {"active": False})
    except (ValueError, SkylightApiError, OSError, TimeoutError) as err:
        connection.send_error(msg["id"], "preview_failed", str(err))


def register(hass):
    for handler in (entries, read, backup, save, resume, preview_begin, preview_update, preview_end):
        websocket_api.async_register_command(hass, handler)
