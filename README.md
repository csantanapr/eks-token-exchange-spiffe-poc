# Right user, right pod: Amazon Cognito token exchange with EKS workload identity

**What you get.** You get a working sample on Amazon EKS Auto Mode in which an MCP server can be reached only by the right user acting through the right pod. Alice signs in through Amazon Cognito Managed Login and chats with a [Strands Agents](https://github.com/strands-agents/sdk-python) agent. The agent never forwards Alice's token. Instead, it exchanges Alice's token at Cognito for a delegated token (OAuth 2.0 Token Exchange, RFC 8693). The delegated token is bound to the MCP gateway, carries only the tool scope, and names the agent's pod in an `act` claim. The pod proves which pod it is with a JWT-SVID from **EKS workload identity (IAM for agents), which is in preview**. [agentgateway](https://github.com/agentgateway/agentgateway) admits only that token, from only that pod, and a NetworkPolicy keeps the MCP server reachable only through the gateway.

One command deploys it, one command tests it, and one command removes it.

![Architecture: alice signs in through Amazon Cognito Managed Login; the agent pod on EKS Auto Mode gets a JWT-SVID from AWS STS through EKS workload identity (IAM for agents, preview), exchanges alice's token at Cognito, and calls agentgateway, which forwards allowed calls to the MCP server and its DynamoDB table](docs/images/architecture.png)

*Figure 1. Architecture.*

![Numbered sequence of the token flow: sign in, JWT-SVID, GetDerivedToken with the actor token, delegated token, gateway checks, tool call](docs/images/token-flow-sequence.png)

*Figure 2. Token flow.*

![Who trusts whom: EKS attests the pod, IAM for agents signs the JWT-SVID, Cognito trusts that issuer and signs the delegated token, agentgateway trusts Cognito and requires the act claim, the MCP server trusts only agentgateway; denied cases listed with their results](docs/images/trust-chain.png)

*Figure 3. Who trusts whom, with the check at each step and the cases that are refused.*

## Quick start

```bash
git clone https://github.com/csantanapr/eks-token-exchange-spiffe-poc.git
cd eks-token-exchange-spiffe-poc
make deploy    # about 15 minutes; prints the chat UI address and the test user's password
make test      # smoke test: allowed and denied cases, then the chat UI; non-zero exit on a wrong outcome
make destroy   # removes everything, then lists anything left (non-zero exit if so)
```

Optional settings: `AWS_REGION` (default `us-west-2`) and `NAME` (default `token-exchange-poc`, also the cluster name). For example: `NAME=demo1 AWS_REGION=us-east-1 make deploy`. Pass the same values to `make test` and `make destroy`.

`make deploy` ends like this:

```text
==> Test user
Test user: alice   password: <generated>   (shown once; also in Secrets Manager as token-exchange-poc/test-user)
Test user: bob (no group)   password in Secrets Manager as token-exchange-poc/test-user-bob

Done in 14 min.
  Chat UI:    https://<id>.cloudfront.net  (sign in as alice)
  Smoke test: make test
  Clean up:   make destroy
```

Open the address, choose **Continue with AWS Cognito**, and sign in as `alice`.

## What you see

Real screenshots from `make test` and a browser session on the deployed stack. The browser address bar is not shown.

![Amazon Cognito Managed Login sign-in page](docs/images/ui-01-managed-login.png)

*Figure 4. Managed Login, reached from the chat UI's "Continue with AWS Cognito" button.*

![Chat UI after alice signs in: "Signed in. Tools available through agentgateway: lookup_order, initiate_return"](docs/images/ui-02-signed-in.png)

*Figure 5. After sign-in the agent exchanges alice's token and lists the tools agentgateway allows.*

![Chat UI: alice asks for the status of order ORD-1001 and the agent answers "delivered", item Wireless Mouse, from the lookup_order tool](docs/images/ui-03-tool-answer.png)

*Figure 6. Allowed: the answer comes from the `lookup_order` tool through agentgateway.*

![Chat UI when the same agent runs under service account other-agent: "The MCP tools are not available to this agent: Client error '403 Forbidden'"](docs/images/ui-04-denied-other-pod.png)

*Figure 7. Denied: the same image and the same user, but the pod runs under service account `other-agent`. Cognito issues a delegated token naming that pod, and agentgateway refuses it because `act.sub` is not the allowed SPIFFE ID. To reproduce, run `kubectl -n token-exchange set serviceaccount deployment/agent other-agent` with `KUBECONFIG=.build/kubeconfig`, then set it back to `customer-agent`.*

## Smoke test output

`make test` signs in as alice (group `support`) and bob (no group) through the Managed Login page in a headless browser and runs each case from inside the cluster. It then drives the chat UI through CloudFront. This is a real run, with IDs replaced by placeholders:

```text
==> Signing in as alice and bob through Managed Login (headless browser)
signed in as alice through Managed Login; tokens saved (not printed)
signed in as bob through Managed Login; tokens saved (not printed)

==> Check matrix
PASS  alice via the customer-agent pod (delegated token)         ALLOWED tools=['lookup_order', 'initiate_return'] lookup_order=success: { "item": "Wireless Mouse", "order_id": "ORD-1001", "status": "delivered" }
PASS  alice's sign-in token sent without exchange                DENIED HTTP 403: authorization failed
PASS  pod under service account other-agent                      DENIED HTTP 403: authorization failed
PASS  exchanged token with no actor (no act claim)               DENIED HTTP 403: authorization failed
PASS  no token                                                   DENIED HTTP 401: authentication failure: no bearer token found
PASS  pod calls the MCP server directly                          DENIED connection: ConnectTimeout
PASS  exchanged token without the tool scope (openid only)       DENIED HTTP 403: authorization failed

==> Groups and attributes on the delegated token
PASS  alice (group support) can initiate_return                  ALLOWED tools=['lookup_order', 'initiate_return'] initiate_return=success: { "order_id": "ORD-1001", "return_id": "RET-1001", "status": "approved", "reason": "damage
PASS  bob (no group) cannot initiate_return                      DENIED initiate_return is not offered to this user, tools=['lookup_order']
PASS  delegated token at userInfo (what the exchange client can read) USERINFO HTTP 200 claims=['sub', 'username']

==> Chat UI through CloudFront
UI: signed in as alice through Managed Login, asked 'What is the status of order ORD-1001?', answer contains 'delivered'
PASS  chat UI answered with the tool result
All checks passed.
```

| Case | Refused by | Result |
| --- | --- | --- |
| alice through the `customer-agent` pod, with the delegated token | - | tools listed, `lookup_order` answers |
| alice's sign-in token sent without exchange | agentgateway `mcp-delegation` | 403 |
| the same code in a pod under service account `other-agent` | agentgateway: `act.sub` is a different SPIFFE ID | 403 |
| an exchanged token without an actor (no `act` claim) | agentgateway `mcp-delegation` | 403 |
| no token | agentgateway `mcp-authn` | 401 `no bearer token found` |
| a pod calling the MCP server's Service directly | NetworkPolicy | connection times out |
| an exchanged token without the tool scope (`openid` only) | agentgateway `mcp-delegation` | 403 |
| `bob`, a user in no group, asking for `initiate_return` | agentgateway `mcp-tool-authz` | the tool is not offered; `alice` (group `support`) can call it |

## How it works

Three tokens are involved. Each step below shows the token it produces as a card of its decoded, scrubbed claims, with the stage that checks each highlighted claim. The same claims are in text form, with a claim-by-claim reference, in [`docs/tokens.md`](docs/tokens.md). `make show-tokens` prints them from your own deployment, with signatures cut and identifiers replaced by placeholders.

1. **Sign-in.** Alice signs in with the authorization code flow through Cognito Managed Login, on the chat UI's HTTPS address. The UI's app client is confidential, and its secret stays in AWS Secrets Manager. Her access token carries the scopes `openid` and `mcp-gateway/tools.call`, because token exchange can only keep scopes the original token already has. Only the access token is used by the agent code; the ID token is issued to the chat UI's app client (its `aud`) and the agent never sends it anywhere.

![Card of alice's decoded sign-in access token with callouts for iss, sub, scope, client_id, cognito:groups and exp, naming who sets each value and which stage checks it](docs/images/token-1-signin.png)

*Figure 8. Token 1: alice's sign-in access token.*
2. **The pod's identity.** The agent pod's Pod Identity association has workload identity enabled. The pod calls AWS STS `GetWebIdentityToken` (`TokenType=JWT_SVID`, `aud=cognito-actor`) and receives a JWT whose `sub` is its SPIFFE ID, `spiffe://<trust-domain>/<region>/eks/<cluster>/ns/token-exchange/sa/customer-agent`. Every call returns a new token, valid for 5 minutes.

![Card of the pod's decoded JWT-SVID with callouts for iss, sub (the SPIFFE ID), aud and exp; EKS workload identity is in preview](docs/images/token-2-jwt-svid.png)

*Figure 9. Token 2: the pod's JWT-SVID, the actor token.*
3. **Exchange.** The agent calls Cognito `GetDerivedToken` with Alice's token as the subject, the JWT-SVID as the actor (`ActorTokenType=ID_TOKEN`, `ActorTokenProviderName=eks-workload`), the audience `mcp-gateway` and the scopes `openid` and `mcp-gateway/tools.call`. Cognito accepts the JWT-SVID because the workload identity provider's OIDC issuer is registered on the user pool as the identity provider `eks-workload`, and that identity provider is enabled on the exchanging app client. No Cognito user is needed for the pod.
4. **Delegated token.** The token Cognito returns has `sub` = Alice, `aud` = `mcp-gateway`, `scope` = `mcp-gateway/tools.call openid`, and `act` = `{sub: <the pod's SPIFFE ID>, iss: <the workload identity issuer>, token_type: ...:id_token}`. The token carries Alice's groups as `cognito:groups`, because the exchange includes the `openid` scope. The exchange client can read only the attribute `sub`: `GET /oauth2/userInfo` with the delegated token returns `sub` and `username` and nothing else (`make test` checks it). No refresh token is issued, and the token expires with Alice's token. The agent exchanges again shortly before then (`agent/token_exchange.py`, an `httpx.Auth` the MCP client applies to every request). In the run shown here, the delegated token's `exp` is one second earlier than the sign-in token's.

![Card of the decoded delegated token with callouts for aud, scope, act.sub, act.iss, groups, iss and exp, naming the check at agentgateway for each](docs/images/token-3-delegated.png)

*Figure 10. Token 3: the delegated token that reaches the gateway.*
5. **Gateway.** agentgateway validates the Cognito signature and issuer (`mcp-authn`). On the `/mcp` route it then requires `aud == mcp-gateway`, the tool scope, and `act.sub` equal to the `customer-agent` SPIFFE ID with `act.iss` equal to the workload identity issuer (`mcp-delegation`). Per tool, `lookup_order` is open to any signed-in user and `initiate_return` requires group `support` (`mcp-tool-authz`). See `k8s/policies/delegated-agent.yaml`.

Figure 3 above shows the same checks along the path.

**What is checked where.** Every row comes from the file named in the first column. The results are from `make test` unless a row says otherwise.

| Stage (file) | Token inspected | Property checked | Expected | On mismatch |
| --- | --- | --- | --- | --- |
| Agent (`agent/token_exchange.py`) | delegated token | `exp` | exchange again 120 s (`TOKEN_REFRESH_SKEW_SECONDS`) before it expires | no refresh token exists, so it exchanges again |
| Cognito token endpoint (`GetDerivedToken`) | sign-in access token | requested scope is one the token holds | `mcp-gateway/tools.call` | `InvalidParameterException: Requested scopes are not permitted for this subject token` (probe, not in `make test`) |
| Cognito token endpoint | JWT-SVID | signature and issuer (the registered identity provider `eks-workload`), `aud` = `cognito-actor` | valid | `InvalidParameterException: Invalid actor token` (probe with another `aud`, not in `make test`) |
| agentgateway JWT authentication (`mcp-authn`) | delegated token | signature (Cognito JWKS), `iss`, `exp`; `aud` only if the token has one | Cognito's user pool issuer | 401 (`make test`: no token gives `no bearer token found`) |
| agentgateway authorization (`mcp-delegation`) | delegated token | `aud` | `mcp-gateway` | 403 (`make test`: sign-in token without exchange, which has no `aud`) |
| `mcp-delegation` | delegated token | `scope` contains | `mcp-gateway/tools.call` (`openid` may be present next to it) | 403 (`make test`: an exchange that asks for `openid` only) |
| `mcp-delegation` | delegated token | `act` present, `act.sub`, `act.iss` | the `customer-agent` SPIFFE ID, the workload identity issuer | 403 (`make test`: no actor, and a pod under service account `other-agent`) |
| agentgateway tool authorization (`mcp-tool-authz`) | delegated token | `cognito:groups` | `lookup_order`: any user; `initiate_return`: group `support` | the tool is not offered and the call is refused (`make test`: `bob`, who is in no group, is not offered `initiate_return`) |
| Cognito userInfo endpoint | delegated token | attributes the exchange client can read (`read_attributes` in `scripts/workload_identity.py`) | `sub` only | the response holds `sub` and `username` and no other attribute (`make test`) |
| MCP server NetworkPolicy (`k8s/policies/mcp-server-gateway-only.yaml`) | none (source pod) | caller is an agentgateway pod | only pods labelled `gateway.networking.k8s.io/gateway-name: agentgateway` in `agentgateway-system` | the connection times out (`make test`: pod calls the MCP server directly) |
6. **MCP server.** It reads the orders table with its own Pod Identity role. `k8s/policies/mcp-server-gateway-only.yaml` admits only the agentgateway pods.

Facts that shape the design:

- **The agent does the exchange.** Only the agent holds both inputs: Alice's token and its own JWT-SVID. Alice's sign-in token never reaches the gateway, and the gateway trusts one issuer, Cognito.
- **Cognito accepts any SPIFFE ID the registered provider signs.** It does not pin which pod acts. Pinning the pod is the gateway's `act.sub` check, which is why the `other-agent` case gets a delegated token from Cognito and a 403 from agentgateway.
- **agentgateway's `audiences` check is skipped for a token with no `aud` claim**, and a Cognito sign-in access token has none. `mcp-delegation` therefore checks `jwt.aud` itself.
- **The MCP protected-resource metadata of agentgateway (`backend.mcp.authentication`) is not used.** It would point MCP clients at Cognito to get a plain user token, which this design refuses on purpose. Only the agent's delegated token is accepted.

## Repository layout

| Path | What it is |
| --- | --- |
| `Makefile` | `deploy`, `test`, `destroy`, `check`, `show-tokens` |
| `agent/` | Chat UI (Chainlit) and Strands agent in one pod: `app.py`, `token_exchange.py` (JWT-SVID + `GetDerivedToken` + refresh), `entrypoint.py` (loads secrets from Secrets Manager), `check_mcp.py` (used by the smoke test), unit test |
| `mcp-server/` | A minimal MCP server with `lookup_order` and `initiate_return`, backed by DynamoDB |
| `terraform/` | VPC, EKS Auto Mode cluster, Cognito (pool, Managed Login, resource server, app client, group), IAM roles and Pod Identity associations, DynamoDB, ECR, Secrets Manager, and `modules/cloudfront-alb` (HTTPS front door) |
| `scripts/workload_identity.py` | Creates and deletes what Terraform cannot yet: the IAM for agents provider and template, workload identity on the associations, the Cognito identity provider for the issuer, and the exchange app client |
| `k8s/` | Namespace, agentgateway Gateway, MCP server, agent, and policies |
| `scripts/` | `deploy.sh`, `test.sh`, `destroy.sh` (called by `make`), the browser steps, the leftover check and the scan |
| `docs/` | `tokens.md` (every token's decoded claims), diagrams (`.drawio` source, `.png`, `.svg`) and screenshots |
| `tools/diagrams/` | Diagram checker and exporter |
| `id-jag/` | A second sample that runs the Identity Assertion JWT Authorization Grant (ID-JAG) with Cognito sign-in and Athenz, plus research notes |

## Prerequisites

- An AWS account and credentials that can create the resources above (for example, administrator access in a test account).
- Tools: AWS CLI v2, Terraform 1.9 or later, kubectl 1.34 or later, Helm 3.8 or later (for OCI charts), Docker or Finch with `linux/amd64` builds, Python 3.10 or later with `venv`, `make` and `bash`. `make test` installs Playwright and Chromium into `.build/venv`.
- **Amazon Cognito Essentials (or Plus) feature plan.** Token exchange needs it, and the user pool is created on Essentials. It is charged per monthly active user.
- **EKS workload identity (IAM for agents) is in preview.** It is available in all commercial AWS Regions except Middle East (Bahrain) `me-south-1` and Middle East (UAE) `me-central-1`. It needs the EKS Pod Identity agent with workload identity support: on EKS Auto Mode, the node AMI released on November 18, 2026 or later; on other nodes, the add-on version v1.5.0-eksbuild.3 or later. It is not supported with Nitro Sandboxes, so the pods here use the default runtime. Only JWT-SVIDs are used, so no AWS Private CA is needed.
- If token exchange is not enabled for your account, `GetDerivedToken` returns `OperationNotEnabledException`.
- Amazon Bedrock access to the model in `terraform/variables.tf` (`model_id`, default `us.anthropic.claude-haiku-4-5-20251001-v1:0`) in your Region.
- Quotas: one VPC (the default limit is 5 per Region), one NAT gateway, one Elastic IP, one ALB and one CloudFront distribution.

## Cost

While it runs, the sample is billed for: the EKS cluster (per hour), EKS Auto Mode nodes (EC2 plus the Auto Mode management fee), one NAT gateway, one ALB, CloudFront requests and data transfer, the Cognito Essentials plan (per monthly active user), DynamoDB requests (on demand), ECR storage, Secrets Manager secrets, CloudWatch Logs, and Bedrock model calls. Run `make destroy` when you are done.

## HTTPS address

The chat UI is served at `https://<id>.cloudfront.net`, the default domain of a CloudFront distribution. The distribution forwards to an ALB with caching off, and all headers, cookies and query strings pass through, which websockets and OAuth sign-in need. The ALB's security group admits only CloudFront's origin-facing addresses (the managed prefix list `com.amazonaws.global.cloudfront.origin-facing`). The leg from CloudFront to the ALB is HTTP inside AWS.

To use your own domain, add an ACM certificate in `us-east-1` and a Route 53 alias record. Set them as `aliases` and `viewer_certificate.acm_certificate_arn` in `terraform/modules/cloudfront-alb/main.tf`, then add the new URL to the app client's callback and logout URLs in `terraform/cognito.tf`.

## Security notes

- **Client secrets live in AWS Secrets Manager.** The chat UI's client secret is `<name>/web-client` (written by Terraform) and the agent's exchange client secret is `<name>/exchange-client` (written by `scripts/workload_identity.py`). The agent pod reads them at start with its Pod Identity role (`agent/entrypoint.py`). They are not in the images, the manifests or Kubernetes Secrets, and the scripts never print them. Terraform state holds the chat UI's client secret, so keep the state private (for example, an encrypted S3 backend).
- The test user's password is random, printed once by `make deploy`, and kept in Secrets Manager as `<name>/test-user` for `make test`.
- The exchange client also allows impersonation (an exchange without an actor). That is only so the smoke test can show the gateway refusing such a token. Remove `ALLOW_TOKEN_EXCHANGE_IMPERSONATION` in `scripts/workload_identity.py` outside a demo.
- `make test` gets alice's token with the authorization code flow, PKCE and `state`, redirecting to a loopback address (RFC 8252) in a headless browser on your machine. The token is written to `.build/alice.token` (mode 0600), copied into the agent pods' `/tmp` over stdin, and deleted at the end.
- Every resource is tagged `sample=<name>` and `auto-delete=no`. Change or drop `auto-delete` with the Terraform variable `tags`.

## Clean up

```bash
make destroy
```

It deletes the Kubernetes namespace (which releases the ALB targets), then the workload identity provider and template, the Cognito identity provider, the exchange client and the scripts' secrets. Then it runs `terraform destroy` (CloudFront, ALB, cluster, VPC, Cognito, roles, DynamoDB, ECR with its images) and finally `scripts/leftovers.py`, which exits non-zero if anything tagged `sample=<name>`, or named after the sample, is still there. It is safe to run again.

## ID-JAG

The Identity Assertion JWT Authorization Grant ([draft-ietf-oauth-identity-assertion-authz-grant](https://datatracker.ietf.org/doc/draft-ietf-oauth-identity-assertion-authz-grant/)) is a related Internet-Draft. An IdP issues an ID-JAG by token exchange, and the client redeems it at the downstream authorization server with the RFC 7523 JWT bearer grant. Amazon Cognito supports neither half. These are the measured responses:

```text
GetDerivedToken RequestedTokenType=urn:ietf:params:oauth:token-type:id-jag
  InvalidParameterException: 1 validation error detected: Value 'urn:ietf:params:oauth:token-type:id-jag'
  at 'requestedTokenType' failed to satisfy constraint: Member must satisfy enum value set: [ID_TOKEN, ACCESS_TOKEN]
POST /oauth2/token grant_type=urn:ietf:params:oauth:grant-type:token-exchange ... requested_token_type=urn:ietf:params:oauth:token-type:id-jag
  400 {"error":"invalid_request","error_description":"Unsupported token type: urn:ietf:params:oauth:token-type:id-jag"}
POST /oauth2/token grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer assertion=<ID token>
  400 {"error":"unsupported_grant_type"}
```

This sample uses Cognito's own delegated access token, which is audience-bound, down-scoped and carries `act`. It is not an ID-JAG. For a sample that runs a real ID-JAG flow (Athenz issues and redeems it), see [`id-jag/`](id-jag/).

## License

MIT-0. See [LICENSE](LICENSE).
