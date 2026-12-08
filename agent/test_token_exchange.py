"""Unit test for DelegatedTokenAuth caching and refresh. No network."""

import asyncio
import time

import httpx

import token_exchange


def test_reuses_token_then_exchanges_again_near_expiry(monkeypatch):
    calls = []

    def fake_exchange(user_token, with_actor=True):
        calls.append(user_token)
        return f"delegated-{len(calls)}", 3600

    monkeypatch.setattr(token_exchange, "delegated_token", fake_exchange)
    auth = token_exchange.DelegatedTokenAuth("user-token")

    first = next(auth.auth_flow(httpx.Request("POST", "http://gw/mcp")))
    second = next(auth.auth_flow(httpx.Request("POST", "http://gw/mcp")))
    assert first.headers["Authorization"] == "Bearer delegated-1"
    assert second.headers["Authorization"] == "Bearer delegated-1"
    assert calls == ["user-token"]

    # Inside the refresh window the next request exchanges again (async path).
    auth._expires_at = time.time() + token_exchange.REFRESH_SKEW - 1

    async def one():
        return await auth.async_auth_flow(httpx.Request("POST", "http://gw/mcp")).__anext__()

    third = asyncio.run(one())
    assert third.headers["Authorization"] == "Bearer delegated-2"
    assert calls == ["user-token", "user-token"]
