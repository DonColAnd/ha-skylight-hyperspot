from unittest.mock import AsyncMock
import pytest
from custom_components.skylight_hyperspot.api import LampStatus, SkylightApiError, SkylightHyperspotApi
from custom_components.skylight_hyperspot.preview import Preview, channels
from custom_components.skylight_hyperspot.schedule import revision
from test_schedule import FakeLamp, BASE

@pytest.mark.parametrize("i,c,expected", [(100,0,(10000,0)),(100,100,(10000,10000)),
    (60,150,(3000,6000)),(100,200,(0,10000)),(0,100,(0,0)),(37,80,(3700,2960))])
def test_channel_mapping(i,c,expected):
    assert channels(i,c)==expected

@pytest.mark.parametrize("i,c", [(True,0),(101,100),(50,-1),(50,201),(5.5,50)])
def test_invalid_values(i,c):
    with pytest.raises(ValueError):
        channels(i,c)

class Lamp(FakeLamp):
    def __init__(self):
        super().__init__()
        self.pwm=(450,450)
    async def set_manual(self,cold,warm):
        self.events.append((cold,warm))
        self.mode=False
        self.pwm=tuple(0 if v==0 else round(22+978*v/10000) for v in (cold,warm))
        return "Lamp is in manual mode."
    async def status(self):
        return LampStatus(self.mode,*self.pwm)

@pytest.mark.asyncio
async def test_live_preview_preserves_plan_and_coalesces(hass, monkeypatch):
    lamp=Lamp();preview=Preview(hass,"one",lamp)
    monkeypatch.setattr("custom_components.skylight_hyperspot.preview.MIN_UPDATE_SECONDS",0)
    token=await preview.begin(await lamp.status(),revision(BASE),revision(BASE))
    assert not lamp.events
    with pytest.raises(ValueError):
        await preview.begin(await lamp.status(),revision(BASE),revision(BASE))
    with pytest.raises(ValueError):
        await preview.update("wrong",50,50)
    await preview.update(token,60,150)
    await preview.update(token,60,150)
    await preview.update(token,0,100)
    assert lamp.events==[(3000,6000),(0,0)]
    assert lamp.plan==BASE and not lamp.mode
    await preview.finish()
    assert lamp.events[-1]=="a" and lamp.mode and lamp.plan==BASE
    assert (await preview.store().async_load())=={"active":False}
    assert preview.token is None and preview.cancel is None

@pytest.mark.asyncio
async def test_expiry_retry_and_recovery(hass):
    lamp=Lamp();p=Preview(hass,"one",lamp)
    token=await p.begin(await lamp.status(),"rev","rev")
    await p.update(token,70,100)
    p.deadline=0
    p.maximum=0
    original=lamp.auto
    lamp.auto=AsyncMock(side_effect=SkylightApiError("offline"))
    await p.expire(None)
    assert p.token and (await p.store().async_load())["active"]
    p.clear_timer()
    lamp.auto=original
    after_restart=Preview(hass,"one",lamp)
    await after_restart.recover()
    assert lamp.mode and after_restart.token is None and lamp.plan==BASE
    assert not (await after_restart.store().async_load())["active"]

@pytest.mark.asyncio
async def test_preview_requires_auto_and_verified_marker(hass,monkeypatch):
    lamp=Lamp();p=Preview(hass,"one",lamp)
    with pytest.raises(ValueError):
        await p.begin(await lamp.status(),"stale","actual")
    lamp.mode=False
    with pytest.raises(ValueError):
        await p.begin(await lamp.status(),"actual","actual")
    lamp.mode=True
    monkeypatch.setattr(p,"mark",AsyncMock(side_effect=OSError("disk")))
    with pytest.raises(OSError):
        await p.begin(await lamp.status(),"actual","actual")
    assert not lamp.events and p.token is None

@pytest.mark.asyncio
async def test_websocket_preview(hass,enable_custom_integrations,hass_ws_client,hass_read_only_access_token,monkeypatch):
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    from custom_components.skylight_hyperspot.const import DOMAIN
    monkeypatch.setattr(SkylightHyperspotApi,"firmware",AsyncMock(return_value="1.6.5.U.0"))
    monkeypatch.setattr(SkylightHyperspotApi,"status",AsyncMock(return_value=LampStatus(True,450,450)))
    entry=MockConfigEntry(domain=DOMAIN,title="Test Lamp",data={"host":"lamp.example","name":"Test Lamp"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    original=hass.data[DOMAIN][entry.entry_id]
    lamp=Lamp(); lamp.preview=Preview(hass,entry.entry_id,lamp)
    hass.data[DOMAIN][entry.entry_id]=lamp
    client=await hass_ws_client()
    readonly=await hass_ws_client(access_token=hass_read_only_access_token)
    async def ws(client,command,**kw):
        await client.send_json_auto_id({"type":DOMAIN+"/"+command,"entry_id":entry.entry_id,**kw})
        return await client.receive_json()
    try:
        assert not (await ws(readonly,"preview_begin",revision=revision(BASE)))["success"]
        reply=await ws(client,"preview_begin",revision=revision(BASE))
        assert reply["success"], reply
        token=reply["result"]["token"]
        for cmd,args in [("preview_update",{"token":token,"intensity":60,"colour":150}),("preview_end",{"token":token})]:
            assert not (await ws(readonly,cmd,**args))["success"]
        assert (await ws(client,"preview_update",token=token,intensity=60,colour=150))["success"]
        assert not (await ws(client,"schedule_save",revision=revision(BASE),points=[p.as_dict() for p in BASE]))["success"]
        assert (await ws(client,"preview_end",token=token))["success"]
        assert lamp.events==[(3000,6000),"a"] and lamp.plan==BASE
    finally:
        await lamp.preview.close()
        hass.data[DOMAIN][entry.entry_id]=original
        assert await hass.config_entries.async_unload(entry.entry_id)
