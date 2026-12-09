# What each token carries

Decoded header and payload of every token in the flow, from a real run of this sample. Signatures are cut and identifiers are replaced by placeholders (`us-west-2_EXAMPLE`, `<web-client-id>`, `<exchange-client-id>`, `<issuer-id>`, `<kid>`, `<uuid>`, `alice-sub`). A token is never shown in full. The README shows the same claims as annotated figures.

Print the same output for your own deployment with:

```bash
make show-tokens
```

It signs in as `alice` through Managed Login, asks the agent pod for a delegated token, decodes all four tokens, and replaces every identifier. It prints nothing if a value from your deployment, a UUID, an e-mail address or a 12-digit number is left after the replacement (`scripts/scrub_claims.py`). Timestamps are Unix seconds.

## 1. Alice's sign-in tokens

**Obtained:** the authorization code flow with PKCE and `state` at Cognito Managed Login. The code is redeemed at the token endpoint by the chat UI's confidential app client.

The agent code uses only the access token. The ID token is issued to the chat UI's app client (`aud`) and is not sent anywhere by the agent.

### Access token

```json
{
  "header": {
    "kid": "<kid>",
    "alg": "RS256"
  },
  "payload": {
    "sub": "alice-sub",
    "cognito:groups": [
      "support"
    ],
    "amr": [
      "pwd"
    ],
    "iss": "https://cognito-idp.us-west-2.amazonaws.com/us-west-2_EXAMPLE",
    "version": 2,
    "client_id": "<web-client-id>",
    "origin_jti": "<uuid>",
    "acr": "urn:cognito:loa:1",
    "event_id": "<uuid>",
    "token_use": "access",
    "scope": "mcp-gateway/tools.call openid profile email",
    "auth_time": 1796777093,
    "exp": 1796780693,
    "iat": 1796777093,
    "jti": "<uuid>",
    "username": "alice"
  }
}
```

| Claim | Meaning | Set by |
| --- | --- | --- |
| `sub` | alice's user ID. The delegated token keeps it. | Cognito |
| `iss` | the user pool's issuer URL | Cognito |
| `scope` | what the token may be exchanged for. A delegated token can only keep scopes listed here | the app client's allowed scopes and the request |
| `client_id` | the chat UI's app client. A Cognito access token has no `aud` claim | Cognito |
| `cognito:groups` | alice's groups. The delegated token carries them too, because the exchange includes `openid` | Cognito |
| `token_use` | `access` | Cognito |
| `exp`, `iat`, `auth_time` | lifetime of the sign-in token, issue time and sign-in time | Cognito |

Checked by: the Cognito token endpoint at exchange (the requested scopes must be in `scope`). agentgateway never accepts this token: sent without exchange it is refused with 403 because it has no `aud` and no `act` (`k8s/policies/delegated-agent.yaml`, `mcp-delegation`).

### ID token

```json
{
  "header": {
    "kid": "<kid>",
    "alg": "RS256"
  },
  "payload": {
    "at_hash": "laANcmTL4U4xIcae2hPh_A",
    "sub": "alice-sub",
    "cognito:groups": [
      "support"
    ],
    "email_verified": true,
    "amr": [
      "pwd"
    ],
    "iss": "https://cognito-idp.us-west-2.amazonaws.com/us-west-2_EXAMPLE",
    "cognito:username": "alice",
    "origin_jti": "<uuid>",
    "aud": "<web-client-id>",
    "acr": "urn:cognito:loa:1",
    "event_id": "<uuid>",
    "token_use": "id",
    "auth_time": 1796777093,
    "exp": 1796780693,
    "iat": 1796777093,
    "jti": "<uuid>",
    "email": "alice@example.com"
  }
}
```

`aud` is the chat UI's app client, `email` and `cognito:username` identify alice to the chat UI. No policy in this sample inspects the ID token.

## 2. The pod's JWT-SVID (the actor token)

**Obtained:** the agent pod calls AWS STS `GetWebIdentityToken` with `TokenType=JWT_SVID` and `Audience=cognito-actor` (`workload_token()` in `agent/token_exchange.py`). EKS workload identity (IAM for agents) is in preview.

```json
{
  "header": {
    "kid": "<kid>",
    "typ": "JWT",
    "alg": "RS256"
  },
  "payload": {
    "iss": "https://<issuer-id>.workloads.tokens.sts.global.api.aws",
    "sub": "spiffe://<trust-domain>/us-west-2/eks/token-exchange-poc/ns/token-exchange/sa/customer-agent",
    "aud": "cognito-actor",
    "exp": 1796777397,
    "iat": 1796777097,
    "jti": "<uuid>"
  }
}
```

| Claim | Meaning | Set by |
| --- | --- | --- |
| `iss` | the workload identity issuer. It is registered on the user pool as the identity provider `eks-workload` | EKS workload identity |
| `sub` | the pod's SPIFFE ID: trust domain, Region, cluster, namespace, service account | EKS workload identity, from the pod's service account |
| `aud` | `cognito-actor`, the audience the agent asked for. It must match the identity provider's client ID on the user pool | the agent's request |
| `exp`, `iat` | valid for 5 minutes. Every call returns a new token | STS |

Checked by: the Cognito token endpoint (signature against the registered issuer, audience). Cognito does not pin which pod acts: a JWT-SVID from any service account of the registered provider is accepted. The gateway's `act.sub` check pins the pod.

## 3. The delegated token

**Obtained:** `GetDerivedToken` with alice's access token as the subject, the JWT-SVID as the actor, audience `mcp-gateway` and scopes `openid` and `mcp-gateway/tools.call`.

```json
{
  "header": {
    "kid": "<kid>",
    "alg": "RS256"
  },
  "payload": {
    "sub": "alice-sub",
    "cognito:groups": [
      "support"
    ],
    "amr": [
      "pwd"
    ],
    "iss": "https://cognito-idp.us-west-2.amazonaws.com/us-west-2_EXAMPLE",
    "version": 2,
    "client_id": "<exchange-client-id>",
    "origin_jti": "<uuid>",
    "aud": "mcp-gateway",
    "acr": "urn:cognito:loa:1",
    "act": {
      "sub": "spiffe://<trust-domain>/us-west-2/eks/token-exchange-poc/ns/token-exchange/sa/customer-agent",
      "iss": "https://<issuer-id>.workloads.tokens.sts.global.api.aws",
      "token_type": "urn:ietf:params:oauth:token-type:id_token"
    },
    "token_use": "access",
    "scope": "mcp-gateway/tools.call openid",
    "auth_time": 1796777097,
    "exp": 1796780692,
    "iat": 1796777097,
    "jti": "<uuid>",
    "username": "alice"
  },
  "expires_in": 3595
}
```

| Claim | Meaning | Set by | Checked by |
| --- | --- | --- | --- |
| `aud` | `mcp-gateway`, the gateway this token is for | the exchange request | `mcp-delegation`: must equal `mcp-gateway` (403) |
| `scope` | `openid` and the tool scope: only what the exchange asked for, limited to alice's scopes | the exchange request | `mcp-delegation`: must contain `mcp-gateway/tools.call` (403) |
| `act.sub` | the pod's SPIFFE ID, copied from the JWT-SVID's `sub` | Cognito | `mcp-delegation`: must equal the allowed SPIFFE ID (403) |
| `act.iss` | the workload identity issuer, copied from the JWT-SVID | Cognito | `mcp-delegation`: must equal the workload identity issuer (403) |
| `act.token_type` | the type of the actor token | Cognito | - |
| `sub`, `username` | alice | Cognito | - |
| `iss` | the user pool's issuer URL | Cognito | `mcp-authn`: issuer and signature through the pool's JWKS (401) |
| `cognito:groups` | alice's groups. Cognito puts them on the delegated token because its scopes include `openid` | Cognito | `mcp-tool-authz`: `initiate_return` needs `support` |
| `client_id` | the exchange app client. Its secret stays in AWS Secrets Manager and is read by the agent pod at start. The client can read only the attribute `sub` | Cognito | - |
| `exp`, `expires_in` | the token expires with the sign-in token (one second earlier in this run). No refresh token is issued | Cognito | the agent exchanges again 120 s before `exp` |

**What the delegated token can read.** `openid` makes the token valid at the Cognito `/oauth2/userInfo` endpoint, which returns the attributes the app client can read. The exchange client's `read_attributes` is `["sub"]` (`scripts/workload_identity.py`). `make test` calls the endpoint with a delegated token from the agent pod and prints the names of the claims:

```text
USERINFO HTTP 200 claims=['sub', 'username']
```

## Other credentials

- **Client secrets.** The chat UI's secret (`<name>/web-client`) is used by the chat UI to redeem the sign-in code at Cognito. The exchange client's secret (`<name>/exchange-client`) is used by the agent pod to call `GetDerivedToken`. Both live in AWS Secrets Manager and are read at pod start by `agent/entrypoint.py`. They are never in an image, a manifest or a log.
- **Pod roles.** The agent pod's AWS credentials come from EKS Pod Identity. The MCP server reads DynamoDB with its own Pod Identity role.

## What is checked where

See the table in the README, section "How it works".
