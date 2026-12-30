"""Regression tests against actual Home Assistant Core with a fake lamp transport."""
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import State
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    mock_restore_cache,
    mock_restore_cache_with_extra_data,
)

from custom_components.skylight_hyperspot.api import LampStatus, SkylightApiError, SkylightHyperspotApi
from custom_components.skylight_hyperspot.const import DOMAIN
from custom_components.skylight_hyperspot.config_flow import _normalize_host

HOST = "lamp.example"
DATA = {"host": HOST, "name": "Skylight Hyperspot"}
LIGHT = "light.skylight_hyperspot"
BUTTON = "button.skylight_hyperspot_auto_schedule"


@pytest.fixture
def lamp():
    with (
        patch.object(SkylightHyperspotApi, "firmware", new_callable=AsyncMock) as firmware,
        patch.object(SkylightHyperspotApi, "set_manual", new_callable=AsyncMock) as manual,
        patch.object(SkylightHyperspotApi, "turn_off", new_callable=AsyncMock) as off,
        patch.object(SkylightHyperspotApi, "auto", new_callable=AsyncMock) as auto,
        patch.object(SkylightHyperspotApi, "status", new_callable=AsyncMock) as status,
    ):
        firmware.return_value = "1.2.3"
        status.return_value = None
        manual.return_value = "OK"
        off.return_value = "OK"
        auto.return_value = "Lamp is turned on."
        yield firmware, manual, off, auto


async def setup(hass):
    entry = MockConfigEntry(domain=DOMAIN, title=DATA["name"], data=DATA)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(LIGHT) is not None
    assert hass.states.get(BUTTON) is not None
    return entry


async def call(hass, entity, service, **data):
    await hass.services.async_call(entity.split(".")[0], service, {"entity_id": entity, **data}, blocking=True)
    await hass.async_block_till_done()


async def tick(hass, freezer):
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


@pytest.mark.asyncio
async def test_real_config_flow_validation_duplicate_and_recovery(hass, enable_custom_integrations, lamp):
    firmware, manual, off, auto = lamp
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    flow = result["flow_id"]
    firmware.side_effect = SkylightApiError("offline")
    failure = await hass.config_entries.flow.async_configure(flow, DATA)
    assert failure["errors"] == {"base": "cannot_connect"}
    assert not hass.config_entries.async_entries(DOMAIN)
    firmware.side_effect = None
    result = await hass.config_entries.flow.async_configure(flow, {**DATA, "host": " LAMP.EXAMPLE:80 "})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["host"] == HOST
    await hass.async_block_till_done()
    assert result["result"].state is config_entries.ConfigEntryState.LOADED
    before = firmware.await_count
    duplicate = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}, data=DATA
    )
    assert duplicate["type"] is FlowResultType.ABORT
    assert duplicate["reason"] == "already_configured"
    assert firmware.await_count == before
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1
    assert not manual.await_count and not off.await_count and not auto.await_count
    assert await hass.config_entries.async_unload(result["result"].entry_id)


@pytest.mark.asyncio
async def test_real_services_failure_and_scheduled_recovery(hass, enable_custom_integrations, lamp, freezer):
    firmware, manual, off, auto = lamp
    entry = await setup(hass)
    assert hass.states.get(LIGHT).state == STATE_UNKNOWN
    assert hass.states.get(LIGHT).attributes["assumed_state"] is True
    assert firmware.await_count == 2

    await call(hass, LIGHT, "turn_on", brightness=200, color_temp_kelvin=5500)
    assert hass.states.get(LIGHT).state == STATE_ON
    assert hass.states.get(LIGHT).attributes["brightness"] == 200
    assert hass.states.get(LIGHT).attributes["color_temp_kelvin"] == 5500
    manual.assert_awaited_once()

    manual.side_effect = SkylightApiError("unreachable")
    with pytest.raises(HomeAssistantError, match="Could not set"):
        await call(hass, LIGHT, "turn_on", brightness=100)
    assert hass.states.get(LIGHT).state == STATE_UNAVAILABLE
    auto.side_effect = SkylightApiError("unreachable")
    with pytest.raises(HomeAssistantError, match="Could not resume"):
        await call(hass, BUTTON, "press")
    assert hass.states.get(BUTTON).state == STATE_UNAVAILABLE

    firmware.side_effect = SkylightApiError("offline")
    before = firmware.await_count
    await tick(hass, freezer)
    assert firmware.await_count >= before + 2
    assert hass.states.get(LIGHT).state == STATE_UNAVAILABLE
    assert hass.states.get(BUTTON).state == STATE_UNAVAILABLE

    # Only scheduled platform polling, no manual update or reload.
    firmware.side_effect = None
    manual.side_effect = auto.side_effect = None
    await tick(hass, freezer)
    assert hass.states.get(LIGHT).state == STATE_ON
    assert hass.states.get(LIGHT).attributes["brightness"] == 200
    assert hass.states.get(LIGHT).attributes["color_temp_kelvin"] == 5500
    assert hass.states.get(BUTTON).state != STATE_UNAVAILABLE
    assert manual.await_count == 2 and auto.await_count == 1  # no command replay

    off.side_effect = SkylightApiError("unreachable")
    with pytest.raises(HomeAssistantError, match="Could not turn off"):
        await call(hass, LIGHT, "turn_off")
    assert hass.states.get(LIGHT).state == STATE_UNAVAILABLE
    off.side_effect = None
    await tick(hass, freezer)
    assert hass.states.get(LIGHT).state == STATE_ON
    await call(hass, LIGHT, "turn_off")
    assert hass.states.get(LIGHT).state == STATE_OFF
    await call(hass, BUTTON, "press")
    assert auto.await_count == 2
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.asyncio
async def test_unavailable_at_start_recovers_without_reload(hass, enable_custom_integrations, lamp, freezer):
    firmware, manual, off, auto = lamp
    firmware.side_effect = SkylightApiError("offline")
    entry = await setup(hass)
    assert hass.states.get(LIGHT).state == STATE_UNAVAILABLE
    assert hass.states.get(BUTTON).state == STATE_UNAVAILABLE
    firmware.side_effect = None
    await tick(hass, freezer)
    assert hass.states.get(LIGHT).state == STATE_UNKNOWN
    assert hass.states.get(BUTTON).state != STATE_UNAVAILABLE
    assert not manual.await_count and not off.await_count and not auto.await_count
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.asyncio
async def test_restore_legacy_on_state_no_write(hass, enable_custom_integrations, lamp):
    firmware, manual, off, auto = lamp
    mock_restore_cache(hass, [State(LIGHT, STATE_ON, {"brightness": 178, "color_temp_kelvin": 5000})])
    entry = await setup(hass)
    assert hass.states.get(LIGHT).state == STATE_ON
    assert hass.states.get(LIGHT).attributes["brightness"] == 178
    assert hass.states.get(LIGHT).attributes["color_temp_kelvin"] == 5000
    assert hass.states.get(LIGHT).attributes["assumed_state"] is True
    assert not manual.await_count and not off.await_count and not auto.await_count
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("old_state,previous_on", [(STATE_UNAVAILABLE, True), (STATE_OFF, False)])
async def test_restore_extra_data_when_off_or_unavailable(hass, enable_custom_integrations, lamp, old_state, previous_on):
    firmware, manual, off, auto = lamp
    mock_restore_cache_with_extra_data(hass, [(State(LIGHT, old_state), {
        "is_on": previous_on, "brightness": 190, "color_temp_kelvin": 6100
    })])
    entry = await setup(hass)
    assert hass.states.get(LIGHT).state == (STATE_ON if previous_on else STATE_OFF)
    assert not manual.await_count and not off.await_count and not auto.await_count
    await call(hass, LIGHT, "turn_on")
    assert hass.states.get(LIGHT).attributes["brightness"] == 190
    assert hass.states.get(LIGHT).attributes["color_temp_kelvin"] == 6100
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.asyncio
async def test_off_settings_survive_unload_reload(hass, enable_custom_integrations, lamp):
    firmware, manual, off, auto = lamp
    entry = await setup(hass)
    await call(hass, LIGHT, "turn_on", brightness=171, color_temp_kelvin=5300)
    await call(hass, LIGHT, "turn_off")
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(LIGHT).state == STATE_OFF
    assert manual.await_count == 1 and off.await_count == 1
    await call(hass, LIGHT, "turn_on")
    assert hass.states.get(LIGHT).attributes["brightness"] == 171
    assert hass.states.get(LIGHT).attributes["color_temp_kelvin"] == 5300
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("host,expected", [(" LAMP.EXAMPLE:80 ", HOST), ("192.0.2.15", "192.0.2.15"), ("[2001:db8::1]", "[2001:db8::1]"), ("lamp.example:8080", "lamp.example:8080")])
def test_normalized_host(host, expected):
    assert _normalize_host(host) == expected


@pytest.mark.parametrize("host", ["", "http://lamp.example", "lamp.example/foo", "me@lamp.example", "lamp.example?x=1", "lamp.example:99999", "two words"])
def test_invalid_host(host):
    with pytest.raises(ValueError):
        _normalize_host(host)


@pytest.mark.asyncio
async def test_existing_legacy_address_prevents_duplicate(hass, enable_custom_integrations, lamp):
    firmware, _, _, _ = lamp
    entry = MockConfigEntry(domain=DOMAIN, title="Legacy", data={**DATA, "host": "LAMP.EXAMPLE:80"})
    entry.add_to_hass(hass)
    duplicate = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}, data=DATA
    )
    assert duplicate["type"] is FlowResultType.ABORT
    assert duplicate["reason"] == "already_configured"
    firmware.assert_not_awaited()


@pytest.mark.asyncio
async def test_config_flow_bad_address_does_not_contact_network(hass, enable_custom_integrations, lamp):
    firmware, _, _, _ = lamp
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER},
        data={**DATA, "host": "http://lamp.example/foo"},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"host": "cannot_connect"}
    firmware.assert_not_awaited()
    hass.config_entries.flow.async_abort(result["flow_id"])


@pytest.mark.asyncio
async def test_poll_marks_idle_entities_unavailable_then_recovers(hass, enable_custom_integrations, lamp, freezer):
    firmware, manual, off, auto = lamp
    entry = await setup(hass)
    firmware.side_effect = SkylightApiError("offline")
    await tick(hass, freezer)
    assert hass.states.get(LIGHT).state == STATE_UNAVAILABLE
    assert hass.states.get(BUTTON).state == STATE_UNAVAILABLE
    firmware.side_effect = None
    await tick(hass, freezer)
    assert hass.states.get(LIGHT).state == STATE_UNKNOWN
    assert hass.states.get(BUTTON).state != STATE_UNAVAILABLE
    assert not manual.await_count and not off.await_count and not auto.await_count
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.asyncio
async def test_live_schedule_off_and_ramp(hass, enable_custom_integrations, lamp, freezer):
    firmware, manual, off, auto = lamp
    # 100% cold manual, then the native schedule owns the lamp.
    SkylightHyperspotApi.status.return_value = LampStatus(False, 1000, 511)
    entry = await setup(hass)
    assert hass.states.get(LIGHT).state == STATE_ON
    assert hass.states.get(LIGHT).attributes["brightness"] == 255
    assert hass.states.get(LIGHT).attributes["state_source"] == "reported_pwm"
    assert not hass.states.get(LIGHT).attributes.get("assumed_state", False)
    assert hass.states.get(LIGHT).attributes["operating_mode"] == "manual"
    SkylightHyperspotApi.status.return_value = LampStatus(True, 0, 0)
    await call(hass, BUTTON, "press")
    assert hass.states.get(LIGHT).state == STATE_OFF
    assert hass.states.get(LIGHT).attributes["operating_mode"] == "schedule"
    SkylightHyperspotApi.status.return_value = LampStatus(True, 120, 218)
    await tick(hass, freezer)
    assert hass.states.get(LIGHT).state == STATE_ON
    assert hass.states.get(LIGHT).attributes["brightness"] == 51
    assert 3600 < hass.states.get(LIGHT).attributes["color_temp_kelvin"] < 3700
    SkylightHyperspotApi.status.return_value = LampStatus(True, 511, 315)
    await tick(hass, freezer)
    assert hass.states.get(LIGHT).attributes["brightness"] == 128
    assert auto.await_count == 1 and not manual.await_count and not off.await_count
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.asyncio
async def test_live_status_overrides_restore_and_missing_readback_unknown(hass, enable_custom_integrations, lamp, freezer):
    mock_restore_cache(hass, [State(LIGHT, STATE_ON, {"brightness": 255})])
    SkylightHyperspotApi.status.return_value = LampStatus(True, 0, 0)
    entry = await setup(hass)
    assert hass.states.get(LIGHT).state == STATE_OFF
    SkylightHyperspotApi.status.return_value = None
    await tick(hass, freezer)
    assert hass.states.get(LIGHT).state == STATE_UNKNOWN
    assert hass.states.get(LIGHT).attributes["state_source"] == "unknown"
    SkylightHyperspotApi.status.return_value = LampStatus(True, 511, 511)
    await tick(hass, freezer)
    assert hass.states.get(LIGHT).state == STATE_ON
    assert hass.states.get(LIGHT).attributes["brightness"] == 128
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.asyncio
async def test_unknown_protocol_schedule_never_keeps_manual_state(hass, enable_custom_integrations, lamp):
    entry = await setup(hass)
    await call(hass, LIGHT, "turn_on", brightness=255)
    assert hass.states.get(LIGHT).state == STATE_ON
    await call(hass, BUTTON, "press")
    assert hass.states.get(LIGHT).state == STATE_UNKNOWN
    assert hass.states.get(LIGHT).attributes["operating_mode"] == "schedule"
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.asyncio
async def test_live_manual_service_then_schedule_and_restore(hass, enable_custom_integrations, lamp):
    firmware, manual, off, auto = lamp
    SkylightHyperspotApi.status.return_value = LampStatus(True, 0, 0)
    entry = await setup(hass)
    async def manual_result(cold, warm):
        def pwm(value):
            return 0 if value == 0 else round(22 + 978 * value / 10000)
        SkylightHyperspotApi.status.return_value = LampStatus(False, pwm(cold), pwm(warm))
        return "Lamp is in manual mode."
    manual.side_effect = manual_result
    await call(hass, LIGHT, "turn_on", brightness=204, color_temp_kelvin=4600)
    assert hass.states.get(LIGHT).attributes["brightness"] == 204
    assert hass.states.get(LIGHT).attributes["operating_mode"] == "manual"
    async def auto_result():
        SkylightHyperspotApi.status.return_value = LampStatus(True, 0, 0)
        return "Lamp is turned on."
    auto.side_effect = auto_result
    await call(hass, BUTTON, "press")
    assert hass.states.get(LIGHT).state == STATE_OFF
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(LIGHT).state == STATE_OFF
    await call(hass, LIGHT, "turn_on")
    assert hass.states.get(LIGHT).attributes["brightness"] == 204
    assert abs(hass.states.get(LIGHT).attributes["color_temp_kelvin"] - 4600) <= 5
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.asyncio
async def test_auto_settle_updates_delayed_pwm_without_waiting_minute(hass, enable_custom_integrations, lamp, freezer):
    firmware, manual, off, auto = lamp
    SkylightHyperspotApi.status.return_value = LampStatus(False, 511, 315)
    entry = await setup(hass)
    # Hardware confirms automatic mode immediately, but the output still reads 50%.
    SkylightHyperspotApi.status.return_value = LampStatus(True, 511, 315)
    await call(hass, BUTTON, "press")
    assert hass.states.get(LIGHT).state == STATE_ON
    assert hass.states.get(LIGHT).attributes["operating_mode"] == "schedule"
    SkylightHyperspotApi.status.return_value = LampStatus(True, 0, 0)
    freezer.tick(timedelta(seconds=1))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert hass.states.get(LIGHT).state == STATE_OFF
    assert auto.await_count == 1 and not manual.await_count and not off.await_count
    # A subsequent manual light operation cancels scheduled follow-up checks.
    SkylightHyperspotApi.status.return_value = LampStatus(False, 511, 315)
    await call(hass, LIGHT, "turn_on", brightness=128)
    before = SkylightHyperspotApi.status.await_count
    freezer.tick(timedelta(seconds=20))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert SkylightHyperspotApi.status.await_count == before
    assert hass.states.get(LIGHT).attributes["operating_mode"] == "manual"
    assert await hass.config_entries.async_unload(entry.entry_id)
