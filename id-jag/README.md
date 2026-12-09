# ID-JAG on Amazon EKS: Cognito sign-in, Athenz as the token server

**What you get.** A working sample of the Identity Assertion JWT Authorization Grant (ID-JAG, also called Cross-App Access). Alice signs in to Amazon Cognito. An agent pod trades her ID token for an ID-JAG at [Athenz](https://www.athenz.io) (open source, Apache-2.0), redeems the ID-JAG at Athenz for a short-lived access token, and calls an MCP tool through [agentgateway](https://github.com/agentgateway/agentgateway). The gateway accepts only that access token. Everything runs on Amazon EKS Auto Mode, and the issuer address is HTTPS through Amazon CloudFront.

ID-JAG is an IETF Internet-Draft ([draft-ietf-oauth-identity-assertion-authz-grant](https://datatracker.ietf.org/doc/draft-ietf-oauth-identity-assertion-authz-grant/)) and may change. Athenz implements it from its own documentation, and this sample was run against Athenz v1.12.53.

![Flow: Alice signs in at Cognito; the agent trades the ID token for an ID-JAG and then an access token at Athenz ZTS; agentgateway checks the access token against keys published at the CloudFront issuer address and forwards the call to the MCP server](docs/id-jag-flow.png)

*Figure 1. The flow.*

![Who trusts whom: Cognito signs the ID token, Athenz trusts Cognito's keys and its own role policy, agentgateway trusts Athenz's published keys, the MCP server trusts only agentgateway; five refused cases are listed](docs/id-jag-trust.png)

*Figure 2. Who trusts whom, and what is refused.*

## Why Cognito is not the token server here

Amazon Cognito signs users in and issues the ID token. It can neither issue nor redeem an ID-JAG: its token endpoint answers `Unsupported token type: urn:ietf:params:oauth:token-type:id-jag` to the exchange and `unsupported_grant_type` to the JWT bearer grant ([measured results](research.md)). Athenz does both halves. The sample teaches Athenz to accept Cognito ID tokens with a 38-line provider class ([plugin/CognitoTokenExchangeProvider.java](plugin/CognitoTokenExchangeProvider.java)) that uses Athenz's own plugin interface. It only maps the Cognito user name `alice` to the Athenz principal `user.alice`. Athenz verifies the token's signature, issuer and expiry itself, against Cognito's published keys.

In a production setup the two halves are usually separate servers (the company's identity provider issues the ID-JAG, and each resource owner's authorization server redeems it). Here one Athenz ZTS plays both roles, which keeps the sample small. The ID-JAG is still a signed JWT with `typ` `oauth-id-jag+jwt` and `aud` set to the issuer address.

## Quick start

Prerequisites: an AWS account and credentials, `aws`, `terraform` (1.9 or later), `kubectl`, `helm`, `git`, `make`, `openssl`, `curl`, and Python 3.10 or later. The test signs in through a headless browser, which downloads Chromium once.

```bash
git clone https://github.com/csantanapr/eks-token-exchange-spiffe-poc.git
cd eks-token-exchange-spiffe-poc
make -C id-jag deploy    # about 17 minutes; prints the issuer address
make -C id-jag test      # the flow, then the refused cases; non-zero exit on a wrong outcome
make -C id-jag destroy   # removes everything, then lists anything left (non-zero exit if so)
```

Optional settings: `AWS_REGION` (default `us-west-2`) and `NAME` (default `idjag-poc`, also the cluster name). Pass the same values to all three commands. Every AWS resource is tagged `sample=<NAME>` and `auto-delete=no`; change the `tags` variable in [terraform/variables.tf](terraform/variables.tf) if your account needs other tags.

`make deploy` ends like this:

```text
Done in 17 min.
  Issuer:     https://<id>.cloudfront.net/zts/v1  (Athenz ZTS, metadata and keys only)
  Smoke test: make -C id-jag test
  Clean up:   make -C id-jag destroy
```

## What you see

`make test` first checks the public issuer address with ordinary certificate checking, then signs in as alice through the real Managed Login page, and runs the agent in its pod. This is a real run, with the account's CloudFront domain replaced by `<id>`:

```text
step 2: exchange the ID token for an ID-JAG at Athenz ZTS (RFC 8693)
  header typ=oauth-id-jag+jwt
  ID-JAG claims: iss=https://<id>.cloudfront.net/zts/v1, sub=user.alice, aud=https://<id>.cloudfront.net/zts/v1, client_id=idjag.agent, scope=idjag:role.tools-caller
step 3: redeem the ID-JAG at Athenz ZTS (RFC 7523 JWT bearer grant)
  access token claims: iss=https://<id>.cloudfront.net/zts/v1, sub=user.alice, aud=idjag, scope=tools-caller, client_id=idjag.agent
step 4: call the MCP tool through agentgateway
ALLOWED tools=['lookup_order', 'list_orders'] lookup_order: { "order_id": "ORD-1001", "item": "Wireless Mouse", "status": "delivered" }
```

Six cases are refused, each at the layer that should refuse it:

| Case | Result |
| --- | --- |
| alice's Cognito ID token sent to the gateway | agentgateway, HTTP 401 (not signed by Athenz) |
| the ID-JAG sent to the gateway | agentgateway, HTTP 401 (audience is the issuer, not `idjag`) |
| no token | agentgateway, HTTP 401 |
| an ID-JAG for a role alice does not hold | Athenz ZTS, HTTP 403 (`user.alice is not included in the requested role(s)`) |
| an ID-JAG addressed to a different server, redeemed here | Athenz ZTS, HTTP 400 (`Unknown jag assertion audience`) |
| the agent pod calls the MCP server directly | connection timeout (network policy: only the gateway may connect) |

## How it works

1. **Sign in.** Alice signs in to Cognito Managed Login (authorization code with PKCE). The agent holds her ID token.
2. **ID-JAG.** The agent sends the ID token to Athenz ZTS: `grant_type=urn:ietf:params:oauth:grant-type:token-exchange`, `requested_token_type=urn:ietf:params:oauth:token-type:id-jag`, `subject_token_type=urn:ietf:params:oauth:token-type:id_token`, `scope=idjag:role.tools-caller`, `audience=<issuer address>`. The agent authenticates with its Athenz service certificate (mutual TLS). ZTS issues the ID-JAG only if the agent's Athenz policy allows `zts.jag_exchange` on that role and alice is a member of it.
3. **Access token.** The agent sends the ID-JAG to ZTS with `grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer`. ZTS checks the `typ`, the audience, and that the ID-JAG's `client_id` is the calling service, and returns a one-hour access token for role `tools-caller`.
4. **Tool call.** The agent calls the MCP server through agentgateway with only that access token.
5. **Gateway check.** agentgateway fetches Athenz's signing keys from the public issuer address over HTTPS and requires the issuer, the audience `idjag` and the role `tools-caller`.

### What each token carries

Real decoded tokens from a run of this sample, with signatures cut and identifiers replaced by placeholders. Each card highlights the values a stage checks. A numbered callout says what the value means, who set it and which stage checks it. The same data as text, with the request and response fields of both exchanges, is in [docs/tokens.md](docs/tokens.md). Print it for your own deployment with `make -s --no-print-directory -C id-jag show-tokens`. ID-JAG is an Internet-Draft that may change; [research.md](research.md) reads revision 06. Cognito issues only the first token.

**1. Alice's Cognito ID token (the subject token).** Obtained from the authorization code flow with PKCE at Managed Login. Athenz checks its issuer, signature and `aud`, and maps `cognito:username` to `user.alice`.

![Card of alice's Cognito ID token with six numbered callouts: iss, aud, cognito:username, sub, token_use and exp, each with who set it and which stage checks it](docs/images/idjag-1-id-token.png)

*Figure 3. The ID token.*

**2. The ID-JAG.** Obtained by posting the ID token to Athenz ZTS as a token exchange (`requested_token_type` `id-jag`). The response says `token_type` `N_A`: it is not an access token. HTTP 403 if alice does not hold the requested role, and HTTP 400 if it is redeemed at an issuer it is not addressed to.

![Card of the ID-JAG with nine numbered callouts: typ, sub, aud, client_id, scope, the request's requested_token_type and audience, and the response's token_type and issued_token_type](docs/images/idjag-2-id-jag.png)

*Figure 4. The ID-JAG and the exchange fields.*

**3. The access token.** Obtained by posting the ID-JAG to Athenz ZTS as a JWT bearer grant. agentgateway checks it: a wrong signature or issuer, or an `aud` other than `idjag`, is HTTP 401.

![Card of the access token with eight numbered callouts: iss, aud, scp, sub, client_id, cnf, the request's grant_type and the response's token_type](docs/images/idjag-3-access-token.png)

*Figure 5. The access token that agentgateway checks.*

**What is checked where.** Every row comes from the file named in the first column. The results are from `make -C id-jag test` unless a row says otherwise.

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

Design notes:

- **The issuer address publishes only metadata and keys.** CloudFront, an Application Load Balancer and an nginx pod serve `/zts/v1/.well-known/openid-configuration` and `/zts/v1/oauth2/keys`. The token endpoint is not published, and nginx verifies the Athenz certificate on its way to ZTS. The ALB admits only CloudFront.
- **The Athenz access token is certificate-bound.** It carries a `cnf` claim with the agent certificate's thumbprint. agentgateway accepts it as a plain bearer token and does not check the binding.
- **The ID-JAG's audience is the issuer address**, as the draft requires, so a gateway that expects the audience `idjag` refuses it.
- **Athenz here is a demonstration setup.** It comes from the community [athenz-distribution](https://github.com/athenz-community/athenz-distribution) (unofficial, pinned to a commit), with images `ghcr.io/ctyano/athenz-*:v1.12.53`. The deploy script creates a private certificate authority in `.build/` with openssl (git-ignored), the database keeps its data in the pod only, and the database password is the distribution's default. For production, use your own certificate authority, a managed database and your own images.
- **Alice's Cognito password** is random and kept in AWS Secrets Manager as `<NAME>/test-user`. The sign-in always goes through the Managed Login page.

## Cost and clean-up

An EKS cluster, one NAT gateway, one Application Load Balancer and one EKS Auto Mode node run while the stack exists, for about 17 minutes to create and 15 to remove. Run `make -C id-jag destroy` when you finish. It ends with a leftover check that lists anything still tagged `sample=<NAME>` and exits non-zero if something remains, so it is safe to run again.

## Files

| Path | What it is |
| --- | --- |
| [terraform/](terraform/) | VPC, EKS Auto Mode cluster, Cognito user pool and app client, and the CloudFront issuer address (the repository's [cloudfront-alb module](../terraform/modules/cloudfront-alb/main.tf)) |
| [plugin/](plugin/) | the Cognito provider class for Athenz, compiled in the cluster with the JDK already in the Athenz image |
| [k8s/](k8s/) | the Athenz patch, the public nginx, agentgateway policy, MCP server, agent pod |
| [app/](app/) | the MCP server and the agent's four steps |
| [scripts/](scripts/) | `deploy.sh`, `test.sh`, `destroy.sh` and their helpers |
| [docs/](docs/) | the figures (`id-jag-flow.drawio`, two pages), the token cards (`images/`) and [tokens.md](docs/tokens.md) |
| [research.md](research.md) | what ID-JAG is, who supports it, and the measured Cognito results |
