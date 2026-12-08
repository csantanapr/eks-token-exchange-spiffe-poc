# ID-JAG (Identity Assertion JWT Authorization Grant)

This folder holds research only. There is nothing to deploy.

- [research.md](research.md) covers what ID-JAG is (an IETF Internet-Draft, `draft-ietf-oauth-identity-assertion-authz-grant`, which may still change), its four-step flow, which products document support for it, and the results measured against Amazon Cognito.
- **Sample: not included.** No identity provider that you can run yourself issues ID-JAGs today. Keycloak implements only the receiving side, and no other self-hostable provider we checked was found to support issuing. Amazon Cognito supports neither half: `GetDerivedToken` accepts only `ACCESS_TOKEN | ID_TOKEN` as `RequestedTokenType`, and the token endpoint rejects the `id-jag` token type and the `jwt-bearer` grant. The exact errors are in research.md. A stand-in issuer would only illustrate the protocol, not show a product capability, so none is shipped.

The sample at the top of this repository uses Cognito's own delegated access token instead. That token is audience-bound, down-scoped, and carries an `act` claim naming the pod's SPIFFE ID. It is not an ID-JAG.
