# Identity Assertion JWT Authorization Grant (ID-JAG) — research notes

**Status: this is an IETF Internet-Draft and a work in progress; anything below may change before it becomes an RFC.** These notes read **draft-ietf-oauth-identity-assertion-authz-grant-06**, published 31 October 2026 (expires 4 May 2027; authors Parecki/Okta, McGuinness, Campbell/Ping Identity; OAuth working group). Source: https://datatracker.ietf.org/doc/draft-ietf-oauth-identity-assertion-authz-grant/

## 1. What it is, and why it combines two standards
(Abstract, §1, §3) An ID-JAG lets one application obtain an access token for a third-party API by coordinating through an identity provider (IdP) that the resource's authorization server already trusts for single sign-on. The pattern is informally called Cross-App Access (XAA). (Source for this and section 2: draft-ietf-oauth-identity-assertion-authz-grant-06, https://datatracker.ietf.org/doc/draft-ietf-oauth-identity-assertion-authz-grant/06/)

It profiles "Identity Chaining Across Trust Domains" (draft-ietf-oauth-identity-chaining), which combines two existing standards (§1):
- **RFC 8693 (OAuth 2.0 Token Exchange)** at the IdP — the client exchanges the user's identity assertion for the ID-JAG (§4.3).
- **RFC 7523 (JWT bearer authorization grant)** at the resource's authorization server — the client redeems the ID-JAG for an access token (§3, §4.4). Per §3, "The Identity Assertion JWT Authorization Grant (ID-JAG) is a profile of the JWT Authorization Grant [RFC7523]."

Unlike RFC 9068 (where the IdP issues the access token directly), the resource authorization server stays the issuer of its own access tokens and applies local policy (§1).

## 2. The four-step flow (§4.1)
1. **SSO** (§4.2): the client signs the user in at the IdP and holds an identity assertion (OIDC ID Token or SAML assertion), optionally a refresh token.
2. **Token exchange at the IdP** (§4.3). POST to the IdP token endpoint:
   - `grant_type=urn:ietf:params:oauth:grant-type:token-exchange`
   - `requested_token_type=urn:ietf:params:oauth:token-type:id-jag`
   - `subject_token=<ID token / SAML / refresh token>`, `subject_token_type` (`id_token` | `saml2` | `refresh_token`)
   - `audience=<resource authorization server's issuer>` (exactly one allowed)
   - `resource=<protected resource>` (RFC 8707), `scope`

   Response (§4.3.4): `issued_token_type=urn:ietf:params:oauth:token-type:id-jag`, `token_type=N_A` (not an OAuth access token), the ID-JAG JWT in `access_token`, plus `expires_in` and `scope`.

   ID-JAG claims (§3.1): required `iss`, `sub`, `aud` (= resource AS issuer), `client_id` (the client's id at the resource AS), `jti`, `exp`, `iat`; optional `resource`, `scope`, `authorization_details`, `act`, `tenant`, `aud_tenant`, `aud_sub`, `email`, `auth_time`, `acr`, `amr`. The JWT header `typ` **MUST be `oauth-id-jag+jwt`**. RS256 is mandatory to implement; resource servers SHOULD also support ES256. (§3, §3.1, §4.3, §4.3.4 of draft -06, https://datatracker.ietf.org/doc/draft-ietf-oauth-identity-assertion-authz-grant/06/)
3. **Access-token request at the resource AS** (§4.4): POST `grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer`, `assertion=<ID-JAG>`, with client authentication. The server validates `typ`/`iss`/`aud`/`client_id`/signature and returns a Bearer access token (§4.4.2).
4. **Call the resource** (§4.1 step 4) with that access token.

**actor_token / act (quoted exactly).** The draft mentions both but deliberately leaves them undefined. Request parameters (§4.3): `actor_token` OPTIONAL, `actor_token_type` REQUIRED when present, then: "This specification does not define normative processing requirements for actor_token or whether an act claim is included in the issued ID-JAG. Future profiles or extensions MAY define how actor_token is validated, how it influences policy evaluation, and whether it results in an act claim in the issued ID-JAG." Processing rules (§4.3.3): "If an actor_token is present, any processing of it is outside the scope of this specification." The claim (§3.1): "act: OPTIONAL - Actor claim as defined in Section 4.1 of [RFC8693]. When present, this claim identifies the actor that is acting on behalf of the subject (sub)." §9.10 ("Actor Delegation Extensions") leaves actor handling to future profiles and adds: "The authenticated client identity is also not a substitute for actor identity." (§3.1, §4.3, §4.3.3, §9.10 of draft -06, https://datatracker.ietf.org/doc/draft-ietf-oauth-identity-assertion-authz-grant/06/)

## 3. Current support
- **Okta — Cross App Access (XAA)** [product docs]: Okta issues and validates ID-JAGs and documents the requesting-app, resource-app, and external-IdP flows. https://developer.okta.com/docs/concepts/xaa/
- **Microsoft Entra ID** [product docs]: Entra Agent ID states "Identity Assertion JWT Authorization Grant (ID-JAG) enables delegated authorization across applications." https://learn.microsoft.com/en-us/entra/agent-id/understand-agent-sso-provisioning-authorization
- **Ping — PingFederate 13.1 (June 2026)** [product docs]: the release notes state PingFederate "can now issue ID-JAG tokens through OAuth token exchange and accept ID-JAG tokens in OAuth JWT-bearer grant requests" (both issuer and receiver). https://docs.pingidentity.com/pingfederate/13.1/release_notes/pf_release_notes_131.html
- **Auth0** [product docs]: as a Requesting App, Auth0 "obtains an ID-JAG from the enterprise IdP and exchanges it for an access token from the Resource App" (https://auth0.com/docs/ai-agents-mcp/cross-app-access/requesting-app); XAA for the Resource App role is in Early Access (https://auth0.com/docs/api/authentication/cross-app-access/get-token).
- **Athenz** [source docs; run end to end by the sample in this folder]: open source (Apache-2.0). ZTS issues an ID-JAG from an RFC 8693 token exchange (`requested_token_type=urn:ietf:params:oauth:token-type:id-jag`, `subject_token_type=...:id_token`, `scope` as Athenz roles, `audience`; authorised by a `zts.jag_exchange` policy) and redeems one through the RFC 7523 `jwt-bearer` grant. Present in v1.12.53 (1 Dec 2026). The ID token must come from an identity provider that ZTS can validate: ZTS-issued ID tokens, or an external provider through a Java `TokenExchangeIdentityProvider` class. https://github.com/AthenZ/athenz/blob/master/docs/zts_token_exchange_requirements.md ; end-to-end tutorial (Keycloak sign-in, Athenz issues and redeems, local Kubernetes): https://github.com/mlajkim/id-jag-the-hard-way
- **Keycloak** [product docs]: experimental `identity-assertion-jwt` feature (26.x). Receiver side implemented; issuer side marked "Not Yet Implemented" (TBD). Guide is based on draft-01. https://www.keycloak.org/securing-apps/identity-assertion-jwt-authorization-grant
- **MCP specification** [product docs]: the Enterprise-Managed Authorization extension (`io.modelcontextprotocol/enterprise-managed-authorization`) builds on ID-JAG — the client requests an ID-JAG via RFC 8693 token exchange (`requested_token_type=...:id-jag`, `audience`, `resource`) and redeems it with grant type `jwt-bearer`. https://modelcontextprotocol.io/extensions/auth/enterprise-managed-authorization
- **agentgateway** [product docs/source]: in the open-source repo, native ID-JAG support is tracked in issue #2029 ("Support OAuth Identity Assertion Authorization Grant (Cross App Access / ID-JAG)"), which is **Closed** (read live). The Solo.io "Enterprise for agentgateway" distribution documents a `crossAppAccess` backend-authentication method implementing ID-JAG. https://github.com/agentgateway/agentgateway/issues/2029 ; https://docs.solo.io/agentgateway/standalone/latest/documentation/configuration/security/backend-authn/token-exchange/cross-app-access/

## 4. Amazon Cognito (tested)

```
Measured on Amazon Cognito user pools (Essentials plan), December 2026:

GetDerivedToken RequestedTokenType=urn:ietf:params:oauth:token-type:id-jag
  InvalidParameterException: 1 validation error detected: Value 'urn:ietf:params:oauth:token-type:id-jag'
  at 'requestedTokenType' failed to satisfy constraint: Member must satisfy enum value set: [ID_TOKEN, ACCESS_TOKEN]
POST /oauth2/token grant_type=urn:ietf:params:oauth:grant-type:token-exchange,
  subject_token=<ID token>, subject_token_type=urn:ietf:params:oauth:token-type:id_token,
  requested_token_type=urn:ietf:params:oauth:token-type:id-jag, resource=mcp-gateway
  400 {"error":"invalid_request","error_description":"Unsupported token type: urn:ietf:params:oauth:token-type:id-jag"}
POST /oauth2/token grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer, assertion=<Cognito ID token>
  400 {"error":"unsupported_grant_type"}
```

Cognito can neither issue an ID-JAG nor redeem one. Its GetDerivedToken API issues standard access or ID tokens (RequestedTokenType ACCESS_TOKEN | ID_TOKEN), and a delegated token carries an act claim when an actor token is sent. See https://docs.aws.amazon.com/cognito-user-identity-pools/latest/APIReference/API_GetDerivedToken.html

## 5. How this relates to the sample in this repository
The sample uses Cognito's delegated access token (audience-bound, down-scoped, with an `act` claim naming the pod's SPIFFE ID). That plays a similar role to an ID-JAG plus the resource's local access token — the IdP vouches for a scoped, delegated identity used to reach a downstream API — but it is not an ID-JAG: it is a standard OAuth access token, not an `oauth-id-jag+jwt` grant redeemed through the RFC 7523 `jwt-bearer` step. No ID-JAG sample is included.
A runnable sample that uses Athenz for both ID-JAG halves is in this folder (see [README.md](README.md)); section 6 explains why Athenz.

## 6. Can a self-hostable open-source IdP issue ID-JAGs today?
Yes, one: **Athenz** (section 3), whose ZTS server both issues and redeems ID-JAGs. This corrects an earlier version of these notes that found none. The sample in this folder runs it end to end (Cognito ID token, Athenz ID-JAG, Athenz access token, agentgateway).
- **Keycloak** 26.8 (experimental `identity-assertion-jwt` feature): receiver only. Its guide marks the issuer side "Not Yet Implemented" (TBD), and the issuer request, keycloak/keycloak issue #48818, is open. https://www.keycloak.org/securing-apps/identity-assertion-jwt-authorization-grant
- **Cognito cannot be the sign-in provider for Athenz** without writing a Java provider class for ZTS (Athenz documents the `TokenExchangeIdentityProvider` interface), so a Cognito-based sample cannot reuse it unchanged.
- **Ory Hydra, Zitadel, Authentik, node-oidc-provider**: not found.
- What the Athenz sample on EKS needs: ZMS, ZTS and a database; a provider class so ZTS accepts the ID token (38 lines for Cognito); a Java trust store that holds public CAs as well as the Athenz CA, because ZTS must fetch Cognito's keys over HTTPS; a public HTTPS issuer address for ZTS so agentgateway can fetch its keys; and an Athenz domain, roles and a `zts.jag_exchange` policy.

## Sources

All URLs read December 2026.

- IETF draft (revision read: draft-ietf-oauth-identity-assertion-authz-grant-06, 31 October 2026): https://datatracker.ietf.org/doc/draft-ietf-oauth-identity-assertion-authz-grant/06/ (full text read at https://www.ietf.org/archive/id/draft-ietf-oauth-identity-assertion-authz-grant-06.txt)
- Okta — Cross App Access (XAA): https://developer.okta.com/docs/concepts/xaa/
- Microsoft Entra ID — Entra Agent ID, agent SSO/provisioning/authorization: https://learn.microsoft.com/en-us/entra/agent-id/understand-agent-sso-provisioning-authorization
- Ping — PingFederate 13.1 release notes (June 2026): https://docs.pingidentity.com/pingfederate/13.1/release_notes/pf_release_notes_131.html
- Auth0 — set up Auth0 as Requesting App: https://auth0.com/docs/ai-agents-mcp/cross-app-access/requesting-app ; Resource App XAA Early Access: https://auth0.com/docs/api/authentication/cross-app-access/get-token
- Athenz — ZTS token exchange requirements: https://github.com/AthenZ/athenz/blob/master/docs/zts_token_exchange_requirements.md ; ID-JAG The Hard Way tutorial: https://github.com/mlajkim/id-jag-the-hard-way
- Keycloak — Identity Assertion JWT Authorization Grant guide (experimental, 26.x): https://www.keycloak.org/securing-apps/identity-assertion-jwt-authorization-grant ; issuer-side tracking issue: https://github.com/keycloak/keycloak/issues/48818
- MCP — Enterprise-Managed Authorization extension: https://modelcontextprotocol.io/extensions/auth/enterprise-managed-authorization
- agentgateway — issue #2029 (Closed): https://github.com/agentgateway/agentgateway/issues/2029 ; Solo.io "Enterprise for agentgateway" crossAppAccess docs: https://docs.solo.io/agentgateway/standalone/latest/documentation/configuration/security/backend-authn/token-exchange/cross-app-access/
- Amazon Cognito — GetDerivedToken API reference (section 4): https://docs.aws.amazon.com/cognito-user-identity-pools/latest/APIReference/API_GetDerivedToken.html
