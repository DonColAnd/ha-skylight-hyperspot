"""HTTP client behavior; no real lamps or device commands."""
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientConnectionError
from custom_components.skylight_hyperspot.api import SkylightApiError, SkylightHyperspotApi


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
@pytest.mark.parametrize("body,status", [("", 200), ("<html>login</html>", 200), ("redirect", 302)])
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
    api, session, _ = make_api("OK")
    await api.set_manual(10001, -1)
    assert session.get.call_args.kwargs["params"] == {"params": "h_2_10000_0:"}
    await api.turn_off()
    assert session.get.call_args.kwargs["params"] == {"params": "h_2_0_0:"}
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
