"""Delegated MCP tokens: the user's identity plus this pod's identity.

For each user, the agent asks Amazon Cognito for a delegated token
(OAuth 2.0 Token Exchange, RFC 8693, through GetDerivedToken):

  subject token = the user's Cognito access token   (who the request is for)
  actor token   = this pod's JWT-SVID                (which workload is asking)

Cognito returns an access token that is bound to the MCP gateway's resource
server, carries the tool scope and openid, and has an `act` claim naming this
pod's SPIFFE ID. Because openid is among its scopes, it also carries the user's
groups as cognito:groups. The JWT-SVID comes from AWS STS GetWebIdentityToken, signed for the
pod by EKS workload identity (IAM for agents, preview).

A token exchange issues no refresh token, so DelegatedTokenAuth exchanges again
shortly before the delegated token expires. It is an httpx.Auth: the MCP
streamable-HTTP client applies it to every request it sends.
"""

import asyncio
import os
import threading
import time

import boto3
import httpx

REGION = os.environ.get("AWS_REGION", "us-west-2")
# Audience of the JWT-SVID. It must equal the client_id of the OIDC identity
# provider that represents IAM for agents on the user pool.
ACTOR_AUDIENCE = os.environ.get("ACTOR_AUDIENCE", "cognito-actor")
# Name of that identity provider on the user pool.
ACTOR_PROVIDER_NAME = os.environ.get("ACTOR_PROVIDER_NAME", "eks-workload")
MCP_AUDIENCE = os.environ.get("MCP_AUDIENCE", "mcp-gateway")
MCP_SCOPE = os.environ.get("MCP_SCOPE", f"{MCP_AUDIENCE}/tools.call")
# openid in the issued scopes is what puts the user's groups on the delegated
# token as cognito:groups. The exchange client can read only `sub`, so the token
# gives no access to the user's other attributes at the userInfo endpoint.
EXCHANGE_SCOPES = ["openid", MCP_SCOPE]
# Exchange again this many seconds before the delegated token expires.
REFRESH_SKEW = int(os.environ.get("TOKEN_REFRESH_SKEW_SECONDS", "120"))

_sts = boto3.client("sts", region_name=REGION)
_cognito = boto3.client("cognito-idp", region_name=REGION)


def workload_token() -> str:
    """A fresh JWT-SVID for this pod. Each call returns a new token."""
    resp = _sts.get_web_identity_token(
        Audience=[ACTOR_AUDIENCE], SigningAlgorithm="RS256", TokenType="JWT_SVID"
    )
    return resp["WebIdentityToken"]


def delegated_token(user_access_token: str, with_actor: bool = True, scopes: list[str] | None = None) -> tuple[str, int]:
    """Exchange the user's token for a delegated MCP token. Returns (token, expires_in).

    with_actor=False requests an exchange without an actor token (no `act`
    claim; `scopes` replaces the requested scopes. The check script uses both to
    show that the gateway refuses such tokens.
    """
    actor = {}
    if with_actor:
        actor = dict(ActorToken=workload_token(), ActorTokenType="ID_TOKEN",
                     ActorTokenProviderName=ACTOR_PROVIDER_NAME)
    resp = _cognito.get_derived_token(
        ClientId=os.environ["EXCHANGE_CLIENT_ID"],
        ClientSecret=os.environ["EXCHANGE_CLIENT_SECRET"],
        SubjectToken=user_access_token,
        SubjectTokenType="ACCESS_TOKEN",
        Audiences=[MCP_AUDIENCE],
        Scopes=scopes or EXCHANGE_SCOPES,
        **actor,
    )
    return resp["IssuedToken"], int(resp["ExpiresIn"])


class DelegatedTokenAuth(httpx.Auth):
    """Attach a delegated token to every MCP request, exchanging again before expiry."""

    def __init__(self, user_access_token: str):
        self._user_token = user_access_token
        self._token: str | None = None
        self._expires_at = 0.0
        self._lock = threading.Lock()

    def _current(self) -> str:
        with self._lock:
            if self._token is None or time.time() >= self._expires_at - REFRESH_SKEW:
                self._token, expires_in = delegated_token(self._user_token)
                self._expires_at = time.time() + expires_in
            return self._token

    def auth_flow(self, request):
        request.headers["Authorization"] = f"Bearer {self._current()}"
        yield request

    async def async_auth_flow(self, request):
        # The MCP client uses httpx.AsyncClient: run the blocking AWS calls in a
        # worker thread so an exchange does not stall the event loop.
        token = await asyncio.to_thread(self._current)
        request.headers["Authorization"] = f"Bearer {token}"
        yield request
