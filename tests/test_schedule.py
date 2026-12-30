import struct
import zlib
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.skylight_hyperspot.schedule import (
    Point, compile_schedule, expanded_points, from_json, parse_schedule, raw_schedule, revision,
)
from custom_components.skylight_hyperspot.api import LampStatus, SkylightApiError, SkylightHyperspotApi
from custom_components.skylight_hyperspot import schedule_ws

# Synthetic fixture, not a customer's schedule.
BASE = parse_schedule("8;0;0;40;0:12;0;0;160;80:18;0;0;40;0:")
NEW = parse_schedule("8;0;0;40;0:12;0;0;160;60:18;0;0;40;0:")


def test_native_parser_and_revision():
    assert parse_schedule(raw_schedule(BASE)) == BASE
    assert parse_schedule(raw_schedule(BASE) + ":") == BASE
    assert from_json([p.as_dict() for p in BASE]) == BASE
    assert revision(BASE) != revision(NEW)


@pytest.mark.parametrize("data", ["", "HTML", "1;0;0;1;100:", "24;0;0;20;0:12;0;0;10;50", "1;0;0;201;0:2;0;0;100;90",
                                  "1;0;0;100;101:2;0;0;20;0", "1;0;0;20;0:1;0;30;20;0", "2;0;0;20;0:1;0;0;20;0",
                                  "1;0;0;20;0::2;0;0;20;0", "1;0;0;20;0:2;0;0;20;0::"])
def test_invalid_native_plan(data):
    with pytest.raises(ValueError):
        parse_schedule(data)


def test_reject_bool_and_excess_points():
    rows = [p.as_dict() for p in BASE]
    rows[0]["intensity"] = True
    with pytest.raises(ValueError):
        from_json(rows)
    with pytest.raises(ValueError):
        from_json([{"time": f"{h:02d}:00", "intensity": 0, "colour": 100} for h in range(1,12)])


def test_compile_native_curve_crossings():
    exp = expanded_points(BASE)
    assert exp == [(1,40,0), (28800,40,0), (36000,100,40), (43200,160,80),
                   (54000,100,40), (64800,40,0), (86398,40,0)]
    payload = compile_schedule(BASE)
    assert payload.compiled.startswith("7_7_3;0;0;1;0.000;0.000;100.000;40.000;")
    assert payload.compiled.endswith("_18;23;59;58;0.000;0.000;100.000;40.000;:")
    assert payload.raw == "g_" + raw_schedule(BASE)
    expected = b"".join(struct.pack("<BBBffffB", t%60, t%3600//60, t//3600, i,i,
                         min(100,200-c),min(100,c),18 if n==6 else 3)
                         for n,(t,c,i) in enumerate(exp))
    assert payload.compiled_crc == f"{zlib.crc32(expected):08X}"
    assert payload.raw_crc == f"{zlib.crc32(raw_schedule(BASE).encode()):08X}"


def test_wraparound_interpolates_instead_of_forcing_dark():
    p = (Point(6*3600, 40, 20), Point(18*3600, 80, 60))
    expanded = expanded_points(p)
    assert expanded[0] == (1,60,40)
    assert expanded[-1] == (86398,60,40)


@pytest.mark.asyncio
async def test_exact_native_http_wire():
    session=MagicMock()
    ctx=MagicMock()
    response=MagicMock(status=200)
    response.text=AsyncMock(return_value="OK")
    ctx.__aenter__=AsyncMock(return_value=response)
    ctx.__aexit__=AsyncMock(return_value=False)
    session.get.return_value=ctx
    api=SkylightHyperspotApi("lamp.example",session)
    await api.schedule_command("g_8;0;0;40;0:9;0;0;40;100")
    assert str(session.get.call_args.args[0]) == "http://lamp.example/scheduleSettings?params=g_8;0;0;40;0:9;0;0;40;100"
    assert session.get.call_args.kwargs == {"allow_redirects": False}
    with pytest.raises(SkylightApiError):
        await api.schedule_command("g_invalid&params=9")
    assert session.get.call_count==1


class FakeLamp:
    def __init__(self):
        import asyncio
        self.command_lock=asyncio.Lock()
        self.plan=BASE
        self.native_crc="00000000"
        self.raw_crc="00000000"
        self.events=[]
        self.on_schedule=AsyncMock()
        self.on_preview=AsyncMock()
        self.mode=True
        self.fw="1.6.5.U.0"
        self.bad_crc_once=False

    async def firmware(self):return self.fw
    async def status(self):return LampStatus(self.mode,450,450)
    async def _get(self,value,**kwargs):
        key=value
        if key in ("g31","gs1"):return raw_schedule(self.plan)+":"
        if key=="ga":
            if self.bad_crc_once:
                self.bad_crc_once=False
                return "FFFFFFFF"
            return self.native_crc
        if key=="gc":return self.raw_crc
        raise AssertionError(key)
    async def schedule_command(self, cmd):
        self.events.append(cmd)
        if cmd.startswith("7_"):
            self.native_crc=next(payload.compiled_crc for payload in map(compile_schedule,(BASE,NEW)) if payload.compiled==cmd)
            return "Schedule has been created and started."
        if cmd.startswith("g_"):
            self.plan=parse_schedule(cmd[2:])
            self.raw_crc=compile_schedule(self.plan).raw_crc
            return "Schedule copying to string in progress."
        if cmd=="r":return "Start new schedule in progress."
        raise AssertionError(cmd)
    async def auto(self):
        self.events.append("a")
        self.mode=True
        return "Lamp is turned on."


@pytest.fixture
def lamp_test(monkeypatch):
    l=FakeLamp();backup=AsyncMock()
    monkeypatch.setattr(schedule_ws,"DELAY",0)
    monkeypatch.setattr(schedule_ws,"get_api",lambda *a:l)
    monkeypatch.setattr(schedule_ws,"persist_backup",backup)
    return l,backup


@pytest.mark.asyncio
async def test_read_only_and_validated_save(lamp_test):
    lamp,b=lamp_test
    p,_=await schedule_ws.read_plan(lamp)
    assert p==BASE and not lamp.events
    result=await schedule_ws.save_plan(None,"one",revision(BASE),[p.as_dict() for p in NEW])
    assert result["revision"]==revision(NEW)
    assert b.await_args.args[2]["points"]==[p.as_dict() for p in BASE]
    assert lamp.events==[compile_schedule(NEW).compiled,compile_schedule(NEW).raw,"r","a"]
    assert lamp.plan==NEW
    lamp.on_schedule.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["stale", "manual", "unsupported"])
async def test_reject_write_before_backup_or_transport(lamp_test,case):
    lamp,b=lamp_test
    expected=revision(BASE)
    if case=="stale":expected=revision(NEW)
    if case=="manual":lamp.mode=False
    if case=="unsupported":lamp.fw="1.6.4"
    with pytest.raises(ValueError):
        await schedule_ws.save_plan(None,"one",expected,[p.as_dict() for p in NEW])
    assert not lamp.events
    b.assert_not_awaited()


@pytest.mark.asyncio
async def test_backup_error_never_writes(lamp_test):
    lamp,b=lamp_test
    b.side_effect=OSError("disk")
    with pytest.raises(OSError):
        await schedule_ws.save_plan(None,"one",revision(BASE),[p.as_dict() for p in NEW])
    assert not lamp.events


@pytest.mark.asyncio
async def test_crc_failure_rolls_back_without_committing_bad_plan(lamp_test):
    lamp,b=lamp_test
    lamp.bad_crc_once=True
    with pytest.raises(SkylightApiError,match="restored and verified"):
        await schedule_ws.save_plan(None,"one",revision(BASE),[p.as_dict() for p in NEW])
    assert lamp.events==[compile_schedule(NEW).compiled,compile_schedule(NEW).raw,compile_schedule(BASE).compiled,compile_schedule(BASE).raw,"r","a"]
    assert lamp.plan==BASE
    b.assert_awaited_once()


@pytest.mark.asyncio
async def test_same_plan_is_not_rewritten(lamp_test):
    lamp,b=lamp_test
    await schedule_ws.save_plan(None,"one",revision(BASE),[p.as_dict() for p in BASE])
    assert not lamp.events
    b.assert_not_awaited()

@pytest.mark.asyncio
async def test_real_ha_websocket_editor(hass, enable_custom_integrations, hass_ws_client, hass_read_only_access_token, monkeypatch):
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    from custom_components.skylight_hyperspot.const import DOMAIN
    from custom_components.skylight_hyperspot.api import SkylightHyperspotApi
    fake=FakeLamp()
    monkeypatch.setattr(schedule_ws, "DELAY", 0)
    monkeypatch.setattr(SkylightHyperspotApi, "firmware", AsyncMock(return_value="1.6.5.U.0"))
    monkeypatch.setattr(SkylightHyperspotApi, "status", AsyncMock(return_value=LampStatus(True,450,450)))
    entry=MockConfigEntry(domain=DOMAIN,title="Test Lamp",data={"host":"lamp.example","name":"Test Lamp"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    original=hass.data[DOMAIN][entry.entry_id]
    hass.data[DOMAIN][entry.entry_id]=fake
    admin=await hass_ws_client()
    readonly=await hass_ws_client(access_token=hass_read_only_access_token)
    async def ws(client,command,**kw):
        await client.send_json_auto_id({"type":DOMAIN+"/"+command,**kw})
        return await client.receive_json()
    result=await ws(admin,"schedule_entries")
    assert result["success"] and result["result"][0]["entry_id"]==entry.entry_id
    assert result["result"][0]["light_entity"].startswith("light.")
    assert result["result"][0]["auto_entity"].startswith("button.")
    for cmd in ("schedule_entries","schedule_read","schedule_backup","schedule_save","schedule_resume"):
        kw={} if cmd=="schedule_entries" else {"entry_id":entry.entry_id}
        if cmd=="schedule_save":kw.update(revision=revision(BASE),points=[p.as_dict() for p in NEW])
        assert not (await ws(readonly,cmd,**kw))["success"]
    result=await ws(admin,"schedule_read",entry_id=entry.entry_id)
    assert result["success"] and result["result"]["points"]==[p.as_dict() for p in BASE]
    assert fake.events==[]
    fake.mode=False
    result=await ws(admin,"schedule_resume",entry_id=entry.entry_id)
    assert result["success"] and result["result"]["mode"]=="schedule"
    assert fake.events==["a"] and fake.plan==BASE
    fake.events.clear()
    result=await ws(admin,"schedule_save",entry_id=entry.entry_id,revision=revision(BASE),points=[p.as_dict() for p in NEW])
    assert result["success"],result
    result=await ws(admin,"schedule_backup",entry_id=entry.entry_id)
    assert result["success"] and result["result"]["points"]==[p.as_dict() for p in BASE]
    result=await ws(admin,"schedule_read",entry_id=entry.entry_id)
    assert result["result"]["points"]==[p.as_dict() for p in NEW]
    assert not (await ws(admin,"schedule_save",entry_id=entry.entry_id,revision=revision(BASE),points=[p.as_dict() for p in BASE]))["success"]
    hass.data[DOMAIN][entry.entry_id]=original
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.asyncio
async def test_real_panel_registration(hass, enable_custom_integrations):
    from homeassistant.setup import async_setup_component
    from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL, DATA_PANELS, UrlManager
    from custom_components.skylight_hyperspot import async_setup
    assert await async_setup_component(hass, "http", {})
    hass.data[DATA_EXTRA_MODULE_URL] = UrlManager(lambda *_: None, [])
    assert await async_setup(hass, {})
    panel = hass.data[DATA_PANELS]["skylight-schedule"]
    assert panel.require_admin and panel.sidebar_title == "Skylight"
    url = panel.config["_panel_custom"]["module_url"]
    assert url == "/skylight_hyperspot/schedule-editor.js?v=0.3.5"
    assert url in hass.data[DATA_EXTRA_MODULE_URL].urls
