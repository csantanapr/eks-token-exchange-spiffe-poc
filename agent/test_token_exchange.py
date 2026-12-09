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


def test_exchange_requests_openid_and_the_tool_scope(monkeypatch):
    sent = []
    monkeypatch.setenv("EXCHANGE_CLIENT_ID", "client")
    monkeypatch.setenv("EXCHANGE_CLIENT_SECRET", "secret")
    monkeypatch.setattr(token_exchange, "workload_token", lambda: "svid")
    monkeypatch.setattr(token_exchange._cognito, "get_derived_token",
                        lambda **kw: sent.append(kw) or {"IssuedToken": "t", "ExpiresIn": 3600})

    token_exchange.delegated_token("user-token")
    token_exchange.delegated_token("user-token", scopes=["openid"])   # what the smoke test uses for "no tool scope"

    assert sent[0]["Scopes"] == ["openid", "mcp-gateway/tools.call"]
    assert sent[1]["Scopes"] == ["openid"]
