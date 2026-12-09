# What each token carries (ID-JAG sample)

Decoded header and payload of every token in the flow, and the request and response fields of the two Athenz exchanges, from a real run of this sample. Signatures are cut and identifiers are replaced by placeholders (`us-west-2_EXAMPLE`, `<app-client-id>`, `<id>.cloudfront.net`, `<alice-email>`, `<kid>`, `<uuid>`, `<cert-thumbprint>`). No complete token is shown.

ID-JAG is an IETF Internet-Draft ([draft-ietf-oauth-identity-assertion-authz-grant](https://datatracker.ietf.org/doc/draft-ietf-oauth-identity-assertion-authz-grant/)) and may change. The research notes in [research.md](../research.md) read revision 06 (31 October 2026). Amazon Cognito does not issue or redeem an ID-JAG; Athenz ZTS does both.

Print the same output for your own deployment with:

```bash
make -s --no-print-directory -C id-jag show-tokens
```

It signs in as `alice` through Managed Login, runs the two exchanges in the agent pod, decodes the three tokens, and replaces every identifier. It prints nothing and exits non-zero if a value from your deployment, a UUID, an e-mail address, a 12-digit number, a hash-like string, a CloudFront host or a Cognito pool ID is still present after replacing ([`scripts/scrub_claims.py`](../scripts/scrub_claims.py), tested by `scripts/test_scrub_claims.py`). `make -C id-jag check` also fails if the README or this file holds such a value.

## 1. Alice's Cognito ID token (the subject token)

**Obtained:** the authorization code flow with PKCE and `state` at Cognito Managed Login, by [`scripts/sign_in.py`](../scripts/sign_in.py). The code is redeemed at the Cognito token endpoint by the public app client. The agent receives the ID token.

```json
{
  "header": {
    "kid": "<kid>",
    "alg": "RS256"
  },
  "payload": {
    "at_hash": "<at-hash>",
    "sub": "alice-sub",
    "email_verified": true,
    "amr": [
      "pwd"
    ],
    "iss": "https://cognito-idp.us-west-2.amazonaws.com/us-west-2_EXAMPLE",
    "cognito:username": "alice",
    "origin_jti": "<uuid>",
    "aud": "<app-client-id>",
    "acr": "urn:cognito:loa:1",
    "event_id": "<uuid>",
    "token_use": "id",
    "auth_time": 1796779441,
    "exp": 1796783041,
    "iat": 1796779441,
    "jti": "<uuid>",
    "email": "<alice-email>"
  }
}
```

## 2. The ID-JAG that Athenz ZTS issues

**Obtained:** the agent posts the ID token to the Athenz ZTS token endpoint with mutual TLS ([`app/agent.py`](../app/agent.py), `exchange_for_id_jag`). The request fields and the response fields of this exchange:

```json
{
  "request": {
    "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
    "requested_token_type": "urn:ietf:params:oauth:token-type:id-jag",
    "subject_token_type": "urn:ietf:params:oauth:token-type:id_token",
    "scope": "idjag:role.tools-caller",
    "audience": "https://<id>.cloudfront.net/zts/v1"
  },
  "response": {
    "token_type": "N_A",
    "expires_in": 7200,
    "scope": "idjag:role.tools-caller",
    "issued_token_type": "urn:ietf:params:oauth:token-type:id-jag"
  }
}
```

`token_type` is `N_A` because an ID-JAG is not an access token. This sample does not send the draft's optional `resource` parameter; the audience selects the authorization server and the scope names the Athenz role.

```json
{
  "header": {
    "kid": "<kid>",
    "typ": "oauth-id-jag+jwt",
    "alg": "RS256"
  },
  "payload": {
    "sub": "user.alice",
    "aud": "https://<id>.cloudfront.net/zts/v1",
    "scp": [
      "idjag:role.tools-caller"
    ],
    "ver": 1,
    "auth_time": 1796779445,
    "scope": "idjag:role.tools-caller",
    "iss": "https://<id>.cloudfront.net/zts/v1",
    "exp": 1796786645,
    "iat": 1796779445,
    "jti": "<uuid>",
    "client_id": "idjag.agent"
  }
}
```

## 3. The access token Athenz issues when the ID-JAG is redeemed

**Obtained:** the agent posts the ID-JAG to the same ZTS token endpoint as a JWT bearer grant (`redeem` in [`app/agent.py`](../app/agent.py)). agentgateway checks this token.

```json
{
  "request": {
    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer"
  },
  "response": {
    "token_type": "Bearer",
    "expires_in": 3600
  }
}
```

```json
{
  "header": {
    "kid": "<kid>",
    "typ": "at+jwt",
    "alg": "RS256"
  },
  "payload": {
    "sub": "user.alice",
    "scp": [
      "tools-caller"
    ],
    "ver": 1,
    "iss": "https://<id>.cloudfront.net/zts/v1",
    "client_id": "idjag.agent",
    "aud": "idjag",
    "uid": "user.alice",
    "auth_time": 1796779445,
    "scope": "tools-caller",
    "cnf": {
      "x5t#S256": "<cert-thumbprint>"
    },
    "exp": 1796783045,
    "iat": 1796779445,
    "jti": "<uuid>"
  }
}
```

## What is checked where

Every row comes from the file named in the first column. The results are from `make -C id-jag test` unless a row says otherwise.

| Stage (file) | Token inspected | Property checked | Expected | On mismatch |
| --- | --- | --- | --- | --- |
| Athenz ZTS token exchange (trusted issuer from `scripts/athenz.sh`, `providers.json`) | Cognito ID token | signature and issuer | signed with the user pool's keys (`jwksUri`), issuer = the pool | not exercised by `make test` |
| Athenz ZTS token exchange (client ID set in `athenz_bootstrap`, `scripts/athenz.sh`) | Cognito ID token | `aud` | the app client ID registered for service `idjag.agent` | not exercised by `make test` |
| Athenz ZTS token exchange (role and policy created in `athenz_bootstrap`) | the requested `scope` | `user.alice` (from `plugin/CognitoTokenExchangeProvider.java`) is a member of the role; `idjag.agent` holds `zts.jag_exchange` on it | `idjag:role.tools-caller` | HTTP 403 `principal user.alice is not included in the requested role(s)` (`make test`: a request for `idjag:role.admin`) |
| Athenz ZTS redemption | ID-JAG | `aud` | the issuer address, which `scripts/athenz.sh` sets as `athenz.zts.oauth_issuer` | HTTP 400 `Unknown jag assertion audience` (`make test`: an ID-JAG addressed to another server) |
| Athenz ZTS redemption | ID-JAG | `client_id` is the calling service | `idjag.agent` | not exercised by `make test` (Athenz documents this check in `docs/zts_token_exchange_requirements.md` of AthenZ/athenz) |
| agentgateway JWT authentication (`jwt-authn`, `k8s/policy.yaml`) | access token | signature (keys fetched from the issuer address over HTTPS), `iss` | `https://<id>.cloudfront.net/zts/v1` | 401 (`make test`: the Cognito ID token, `token uses the unknown key`) |
| `jwt-authn` | access token | `aud` | `idjag` | 401 (`make test`: the ID-JAG, `InvalidAudience`) |
| `jwt-authn` | none | a bearer token is present | any token | 401 `no bearer token found` (`make test`) |
| agentgateway authorization (`mcp-authz`, `k8s/policy.yaml`) | access token | `scp` contains | `tools-caller` | 403 (not exercised by `make test`) |
| MCP server NetworkPolicy (`mcp-server-gateway-only`, `k8s/mcp-server.yaml`) | none (source pod) | caller is an agentgateway pod | only pods labelled `gateway.networking.k8s.io/gateway-name: agentgateway` in `agentgateway-system` | the connection times out (`make test`: the agent calls the MCP server directly) |
