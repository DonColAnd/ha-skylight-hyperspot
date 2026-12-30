"""HTTP client behavior; no real lamps or device commands."""
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientConnectionError
from custom_components.skylight_hyperspot.api import LampStatus, SkylightApiError, SkylightHyperspotApi, parse_status


def make_api(body="1.2.3", status=200):
    response = MagicMock(status=status)
    response.text = AsyncMock(return_value=body)
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=response)
    context.__aexit__ = AsyncMock(return_value=False)
    session = MagicMock()
    session.get.return_value = context
    return SkylightHyperspotApi("lamp.example", session), session, context


@pytest.mark.asyncio
async def test_firmware_success_read_only():
    api, session, context = make_api(" 1.2.3 ")
    assert await api.firmware() == "1.2.3"
    session.get.assert_called_once_with("http://lamp.example/scheduleSettings", params={"params": "n"}, allow_redirects=False)
    context.__aexit__.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("body,status", [("", 200), ("<html>login</html>", 200), ("OK", 200), ("not a controller", 200), ("redirect", 302)])
async def test_bad_firmware(body, status):
    api, _, _ = make_api(body, status)
    with pytest.raises(SkylightApiError):
        await api.firmware()


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [ClientConnectionError("offline"), TimeoutError()])
async def test_exception_wrapped(error):
    api, _, context = make_api()
    context.__aenter__.side_effect = error
    with pytest.raises(SkylightApiError):
        await api.firmware()


@pytest.mark.asyncio
async def test_manual_protocol_unchanged():
    api, session, context = make_api("Lamp is in manual mode.")
    await api.set_manual(10001, -1)
    assert session.get.call_args.kwargs["params"] == {"params": "h_2_10000_0:"}
    await api.turn_off()
    assert session.get.call_args.kwargs["params"] == {"params": "h_2_0_0:"}
    context.__aenter__.return_value.text.return_value = "Lamp is turned on."
    await api.auto()
    assert session.get.call_args.kwargs["params"] == {"params": "a"}


@pytest.mark.asyncio
async def test_http_failure_raises_and_closes_response():
    from aiohttp import ClientResponseError
    api, _, context = make_api("server failure", 503)
    response = context.__aenter__.return_value
    response.raise_for_status.side_effect = ClientResponseError(
        request_info=MagicMock(), history=(), status=503
    )
    with pytest.raises(SkylightApiError):
        await api.turn_off()
    context.__aexit__.assert_awaited_once()


# Synthetic fixtures mirror the observed tab-delimited layout, without any real device/network metadata.
def g7(mode="1", cold="0", warm="0", extended=False, model="AQCT-3"):
    prefix = ["004100420043", model.encode("utf-16-le").hex(), "001122334455", "1", "", "0"]
    if extended:
        prefix += ["dummy", "dummy"]
    suffix = [mode, "8", "0\n19000", cold, warm, "0", "0", "50", "0\n100", "1", "placeholder", "placeholder", "placeholder", "36", "0", "1"]
    return "\t".join(prefix + suffix) + "\t"


@pytest.mark.parametrize("extended", [False, True])
def test_parse_status_both_observed_layouts(extended):
    assert parse_status(g7(extended=extended)) == LampStatus(True, 0, 0)
    assert parse_status(g7("0", "120", "218", extended)) == LampStatus(False, 120, 218)


@pytest.mark.parametrize("command,pwm", [(0, 0), (100, 32), (500, 71), (1000, 120), (2000, 218), (2500, 266), (5000, 511), (10000, 1000)])
def test_hardware_calibration(command, pwm):
    assert abs(LampStatus(False, pwm, pwm).channels[0] - command / 10000) < 0.001


@pytest.mark.parametrize("body", ["", "<html>no</html>", g7("2"), g7(cold="-1"), g7(warm="1001"), g7(model="OTHER"), g7(cold="nan"), g7().replace("0\n19000", "broken")])
def test_invalid_or_unknown_status_not_interpreted(body):
    assert parse_status(body) is None


@pytest.mark.asyncio
async def test_status_query_is_read_only():
    api, session, _ = make_api(g7("1", "511", "315"))
    assert await api.status() == LampStatus(True, 511, 315)
    session.get.assert_called_once_with("http://lamp.example/scheduleSettings", params={"ctrl":"g7"}, allow_redirects=False)

@pytest.mark.asyncio
@pytest.mark.parametrize("command", ["auto", "turn_off"])
async def test_http_success_without_lamp_ack_is_failure(command):
    api, _, _ = make_api("Invalid command")
    with pytest.raises(SkylightApiError, match="acknowledge"):
        await getattr(api, command)()


@pytest.mark.asyncio
async def test_real_firmware_format():
    api, _, _ = make_api("1.6.5.U.0")
    assert await api.firmware() == "1.6.5.U.0"
