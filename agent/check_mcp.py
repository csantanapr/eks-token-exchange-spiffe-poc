"""Connect to the MCP gateway the way the agent does, and print the outcome.

usage: python check_mcp.py <mode> <user-token-file> [url]

modes:
  delegated   exchange the user's token with this pod's JWT-SVID as actor (the agent's path)
  no-actor    exchange without an actor token (no `act` claim)
  bearer      send the token file's content as-is (no exchange)
  none        send no token
  no-tool-scope  exchange asking for openid only (no tool scope)
  return      the agent's path, then call initiate_return (needs group support)
  userinfo    exchange, then call the Cognito userInfo endpoint given as [url]

Prints one line starting with ALLOWED or DENIED, and exits 0 either way unless
the call errors in an unexpected way (exit 2).
"""

import sys

import httpx
from mcp.client.streamable_http import streamablehttp_client
from strands.tools.mcp import MCPClient

import token_exchange

mode, token_file = sys.argv[1], sys.argv[2]
url = sys.argv[3] if len(sys.argv) > 3 else "http://agentgateway.agentgateway-system.svc.cluster.local/mcp"
user_token = open(token_file).read().strip() if token_file != "-" else ""

headers, auth = None, None
try:
    if mode in ("delegated", "return"):
        auth = token_exchange.DelegatedTokenAuth(user_token)
    elif mode == "no-actor":
        headers = {"Authorization": "Bearer " + token_exchange.delegated_token(user_token, with_actor=False)[0]}
    elif mode == "no-tool-scope":
        headers = {"Authorization": "Bearer " + token_exchange.delegated_token(user_token, scopes=["openid"])[0]}
    elif mode == "bearer":
        headers = {"Authorization": "Bearer " + user_token}
except Exception as exc:  # the exchange itself was refused
    print(f"DENIED at token exchange: {type(exc).__name__}: {exc}")
    sys.exit(0)


if mode == "userinfo":
    # What can the delegated token read at the Cognito userInfo endpoint? Print only the names.
    token = token_exchange.delegated_token(user_token)[0]
    r = httpx.get(url, headers={"Authorization": f"Bearer {token}"})
    names = sorted(r.json()) if r.status_code == 200 else r.text[:80]
    print(f"USERINFO HTTP {r.status_code} claims={names}")
    sys.exit(0)


def root(exc):
    while True:
        if getattr(exc, "exceptions", None):
            exc = exc.exceptions[0]
        elif exc.__cause__:
            exc = exc.__cause__
        else:
            return exc


try:
    with MCPClient(lambda: streamablehttp_client(url, headers=headers, auth=auth, timeout=10)) as client:
        tools = [t.tool_name for t in client.list_tools_sync()]
        if mode == "return" and "initiate_return" not in tools:
            # mcp-tool-authz filters the tool list: a user outside group support is not offered the tool.
            print(f"DENIED initiate_return is not offered to this user, tools={tools}")
            sys.exit(0)
        tool, args = ("initiate_return", {"order_id": "ORD-1001", "reason": "damaged"}) if mode == "return" \
            else ("lookup_order", {"order_id": "ORD-1001"})
        result = client.call_tool_sync("check-1", tool, args)
        text = " ".join(result["content"][0]["text"].split())
        verdict = "ALLOWED" if result["status"] == "success" else "DENIED"
        print(f"{verdict} tools={tools} {tool}={result['status']}: {text[:90]}")
except Exception as exc:
    cause = root(exc)
    if isinstance(cause, httpx.HTTPStatusError):
        # The MCP client streams responses, so read the body with a plain request.
        sent = headers or ({"Authorization": f"Bearer {auth._current()}"} if auth else {})
        r = httpx.post(url, headers=sent, json={})
        print(f"DENIED HTTP {cause.response.status_code}: {' '.join(r.text.split())[:90]}")
    elif "Timeout" in type(cause).__name__ or "ConnectError" in type(cause).__name__:
        print(f"DENIED connection: {type(cause).__name__}")
    elif "AccessDenied" in str(cause) or "Invalid actor token" in str(cause):
        print(f"DENIED: {str(cause)[:160]}")
    else:
        print(f"ERROR {type(cause).__name__}: {cause}")
        sys.exit(2)
