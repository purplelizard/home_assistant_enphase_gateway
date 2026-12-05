"""Cover both sources for the gateway token after removing its file cache."""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import httpx
import jwt
import pytest

from gateway_reader.auth import EnphaseTokenAuth
from gateway_reader.gateway_reader import GatewayReader


@pytest.mark.asyncio
@pytest.mark.parametrize("have_stored_token", [False, True])
async def test_gateway_token_from_store_or_enlighten(monkeypatch, have_stored_token):
    """A Store token skips the cloud; otherwise auth requests a fresh token."""
    token = jwt.encode(
        {"exp": datetime.now(timezone.utc) + timedelta(days=90)},
        "test-only-signing-key-at-least-32-bytes",
        algorithm="HS256",
    )
    cloud_token = AsyncMock(return_value=token)
    monkeypatch.setattr(EnphaseTokenAuth, "_fetch_enphase_token", cloud_token)

    requests = []

    def respond(request):
        requests.append((request.method, request.url.path))
        if request.url.path == "/info":
            return httpx.Response(
                200,
                text=(
                    "<envoy_info><device><sn>999999999999</sn>"
                    "<pn>800-00654-r08</pn><software>D7.6.175</software>"
                    "<imeter>true</imeter></device>"
                    "<web-tokens>true</web-tokens></envoy_info>"
                ),
            )
        assert request.url.path == "/auth/check_jwt"
        assert request.headers["Authorization"] == f"Bearer {token}"
        return httpx.Response(
            200,
            text="<h2>Valid token.</h2>",
            headers={"Set-Cookie": "sessionId=gateway-test-session"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        reader = GatewayReader("gateway.test", client)
        await reader.prepare()
        options = {"token": token, "auto_renewal": False} if have_stored_token else {}
        await reader.authenticate(
            username="fixture@example.test", password="fixture-password", **options
        )

    if have_stored_token:
        cloud_token.assert_not_awaited()
    else:
        cloud_token.assert_awaited_once()
    assert reader.auth.token == token
    assert reader.auth.cookies["sessionId"] == "gateway-test-session"
    assert requests == [("GET", "/info"), ("GET", "/auth/check_jwt")]
