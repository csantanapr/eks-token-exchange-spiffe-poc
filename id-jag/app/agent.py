"""The agent's side of the ID-JAG flow. Runs inside the cluster (pod `agent`).

  1. ID token      alice's Cognito ID token (read from a file; scripts/sign_in.py made it)
  2. ID-JAG        POST to Athenz ZTS, RFC 8693 token exchange:
                     requested_token_type=urn:ietf:params:oauth:token-type:id-jag
  3. access token  POST the ID-JAG to Athenz ZTS, RFC 7523 JWT bearer grant
  4. tool call     MCP over agentgateway, with only the access token

The agent authenticates to ZTS with its Athenz service certificate (mutual TLS).
Prints the claims of each token, never the tokens.

usage: python agent.py <mode> [id-token-file]
  allowed        run all four steps; the tool call must succeed
  raw-id-token   skip steps 2-3 and send alice's ID token to the gateway
  id-jag         stop after step 2 and send the ID-JAG to the gateway
  no-token       send no token to the gateway
  other-role     ask ZTS for a role alice does not hold
  other-audience ask for an ID-JAG addressed to a different authorization server, then redeem it
  direct         step 1-3, then call the MCP server directly, around the gateway
Prints one line starting with ALLOWED or DENIED as the last line.
"""

import asyncio
import base64
import json
import os
import ssl
import sys

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

ZTS = os.environ.get("ZTS_URL", "https://athenz-zts-server.athenz:4443/zts/v1")
ISSUER = os.environ["ISSUER_URL"]  # the public issuer URL, which is the ID-JAG's audience
GATEWAY = os.environ.get("GATEWAY_URL", "http://agentgateway.agentgateway-system.svc.cluster.local/mcp")
MCP_DIRECT = "http://mcp-server.idjag.svc.cluster.local:8080/mcp"
ROLE = os.environ.get("ROLE", "idjag:role.tools-caller")
CERT = ("/athenz/tls.crt", "/athenz/tls.key")
CA = "/athenz/ca.crt"
JAG = "urn:ietf:params:oauth:token-type:id-jag"


def claims(jwt):
    part = jwt.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))


def header(jwt):
    part = jwt.split(".")[0]
    return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))


def zts_client():
    ctx = ssl.create_default_context(cafile=CA)
    ctx.load_cert_chain(*CERT)
    return httpx.Client(verify=ctx, timeout=20)


def show(label, jwt, keys):
    c = claims(jwt)
    print(f"  {label}: " + ", ".join(f"{k}={c[k]}" for k in keys if k in c))


def exchange_for_id_jag(zts, id_token, role, audience=None):
    r = zts.post(f"{ZTS}/oauth2/token", data={
        "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
        "requested_token_type": JAG,
        "subject_token_type": "urn:ietf:params:oauth:token-type:id_token",
        "subject_token": id_token, "scope": role, "audience": audience or ISSUER})
    r.raise_for_status()
    body = r.json()
    assert body["issued_token_type"] == JAG, body
    return body["access_token"]


def redeem(zts, id_jag):
    r = zts.post(f"{ZTS}/oauth2/token", data={
        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": id_jag})
    r.raise_for_status()
    return r.json()["access_token"]


async def call_tool(url, token):
    headers = {"Authorization": f"Bearer {token}"} if token else None
    async with streamablehttp_client(url, headers=headers, timeout=10) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = [t.name for t in (await session.list_tools()).tools]
            result = await session.call_tool("lookup_order", {"order_id": "ORD-1001"})
            return tools, " ".join(result.content[0].text.split())


def root(exc):
    while True:
        if getattr(exc, "exceptions", None):
            exc = exc.exceptions[0]
        elif exc.__cause__:
            exc = exc.__cause__
        else:
            return exc


def main():
    mode = sys.argv[1]
    id_token = open(sys.argv[2]).read().strip() if len(sys.argv) > 2 else ""
    token, url = None, GATEWAY
    try:
        with zts_client() as zts:
            if mode == "raw-id-token":
                token = id_token
            elif mode != "no-token":
                role = "idjag:role.admin" if mode == "other-role" else ROLE
                print("step 2: exchange the ID token for an ID-JAG at Athenz ZTS (RFC 8693)")
                id_jag = exchange_for_id_jag(zts, id_token, role,
                                             "https://other.example.com/zts/v1" if mode == "other-audience" else None)
                print(f"  header typ={header(id_jag)['typ']}")
                show("ID-JAG claims", id_jag, ["iss", "sub", "aud", "client_id", "scope"])
                if mode == "id-jag":
                    token = id_jag
                else:
                    print("step 3: redeem the ID-JAG at Athenz ZTS (RFC 7523 JWT bearer grant)")
                    token = redeem(zts, id_jag)
                    show("access token claims", token, ["iss", "sub", "aud", "scope", "client_id"])
                    if mode == "direct":
                        url = MCP_DIRECT
    except httpx.HTTPStatusError as e:
        print(f"DENIED by Athenz ZTS HTTP {e.response.status_code}: {' '.join(e.response.text.split())[:120]}")
        return
    print("step 4: call the MCP tool through agentgateway" if mode != "direct" else "step 4: call the MCP server directly")
    try:
        tools, text = asyncio.run(call_tool(url, token))
        print(f"ALLOWED tools={tools} lookup_order: {text[:80]}")
    except BaseException as exc:  # the MCP client wraps errors in exception groups
        cause = root(exc)
        if isinstance(cause, httpx.HTTPStatusError):
            r = httpx.post(url, headers={"Authorization": f"Bearer {token}"} if token else None, json={})
            print(f"DENIED by agentgateway HTTP {cause.response.status_code}: {' '.join(r.text.split())[:80]}")
        elif "Timeout" in type(cause).__name__ or "ConnectError" in type(cause).__name__:
            print(f"DENIED connection: {type(cause).__name__}")
        else:
            print(f"ERROR {type(cause).__name__}: {cause}")
            sys.exit(2)


if __name__ == "__main__":
    main()
