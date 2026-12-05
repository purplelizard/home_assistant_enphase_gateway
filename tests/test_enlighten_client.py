"""Regression coverage for the verified Enlighten client lifecycle."""

import json
import threading

import httpx
import pytest

from gateway_reader.auth import EnphaseTokenAuth
from gateway_reader.exceptions import EnlightenAuthenticationError


@pytest.mark.asyncio
@pytest.mark.parametrize("login_status", [200, 401])
async def test_enlighten_client_is_built_off_event_loop(monkeypatch, login_status):
    """Keep TLS setup off the loop without changing requests or cleanup."""
    loop_thread = threading.get_ident()
    real_client = httpx.AsyncClient
    created_clients = []
    requests = []

    async def respond(request):
        assert threading.get_ident() == loop_thread
        requests.append(request)
        if request.url.host == "enlighten.enphaseenergy.com":
            assert "cookie" not in request.headers
            if login_status == 401:
                return httpx.Response(401)
            return httpx.Response(
                200,
                json={
                    "is_consumer": True,
                    "manager_token": "fixture-manager-token",
                    "session_id": "fixture-session-id",
                },
                headers={
                    "Set-Cookie": "enlighten=fixture; Domain=.enphaseenergy.com; Path=/"
                },
            )

        assert request.url.host == "entrez.enphaseenergy.com"
        assert request.headers["cookie"] == "enlighten=fixture"
        assert json.loads(request.content)["session_id"] == "fixture-session-id"
        return httpx.Response(200, text="fixture-gateway-token")

    def build_client(*, verify, timeout):
        assert threading.get_ident() != loop_thread
        assert verify is True
        assert timeout == 10.0
        client = real_client(
            verify=verify, timeout=timeout, transport=httpx.MockTransport(respond)
        )
        created_clients.append(client)
        return client

    monkeypatch.setattr(httpx, "AsyncClient", build_client)
    auth = EnphaseTokenAuth(
        "gateway.test",
        enlighten_username="fixture@example.test",
        enlighten_password="fixture-password",
        gateway_serial_num="fixture-serial",
    )

    if login_status == 401:
        with pytest.raises(EnlightenAuthenticationError):
            await auth._fetch_enphase_token()
        assert len(requests) == 1
    else:
        assert await auth._fetch_enphase_token() == "fixture-gateway-token"
        assert await auth._fetch_enphase_token() == "fixture-gateway-token"
        assert len(requests) == 4

    assert created_clients
    assert all(client.is_closed for client in created_clients)
