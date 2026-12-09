#!/usr/bin/env python3
"""Draw the annotated token cards in id-jag/docs/images, with the card drawing code of tools/diagrams/token_cards.py.

usage: python3 id-jag/scripts/idjag_cards.py TOKENS.txt [OUT_DIR]

TOKENS.txt is the output of `make -C id-jag show-tokens` (already scrubbed). Each card
shows a token's decoded header and payload and, for the two Athenz exchanges, the request
and response fields. The values a stage checks are highlighted and joined by a numbered
badge to a callout that says what the value means, who sets it and which stage checks it.
Export with tools/diagrams/export_png.py.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "diagrams"))
import token_cards  # noqa: E402

_rows_for = token_cards.rows_for


def rows_for(token):
    """The card's own rows, then the exchange's request and response fields (paths request.<k>, response.<k>)."""
    lines = _rows_for(token)
    signature = lines.pop()
    for section in ("request", "response"):
        if section in token:
            lines.append((f"{section}:", "_"))
            lines += [(f'  "{k}": {json.dumps(v)}', f"{section}.{k}") for k, v in token[section].items()]
    return lines + [signature]


token_cards.rows_for = rows_for

token_cards.CARDS = {
    "idjag-1-id-token": dict(
        source="id_token", title="1. Alice's Cognito ID token (the subject token)",
        sub="Issued by Amazon Cognito after the authorization code + PKCE sign-in",
        marks=[
            ("iss", "red", ["iss: the user pool's issuer", "Set by: Cognito",
                            "Checked by: Athenz ZTS at the exchange. Only issuers listed in",
                            "providers.json are trusted; keys come from the pool's JWKS"]),
            ("aud", "red", ["aud: the app client ID", "Set by: Cognito",
                            "Checked by: Athenz ZTS. Must be the client ID registered",
                            "for service idjag.agent (scripts/athenz.sh)"]),
            ("cognito:username", "orange", ["cognito:username: alice", "Set by: Cognito",
                                            "The provider class maps it to the Athenz principal",
                                            "user.alice, which must hold the requested role"]),
            ("sub", "green", ["sub: alice's user ID in the pool", "Set by: Cognito", "Athenz uses cognito:username, not sub"]),
            ("token_use", "green", ["token_use: id", "Set by: Cognito", "An ID token, sent as the subject token"]),
            ("exp", "green", ["exp: one hour after iat", "Set by: Cognito", "The agent trades it for an ID-JAG within this time"]),
        ]),
    "idjag-2-id-jag": dict(
        source="id_jag", title="2. The ID-JAG that Athenz ZTS issues",
        sub="RFC 8693 token exchange at Athenz ZTS; an Internet-Draft profile that may change",
        marks=[
            ("header.typ", "red", ["typ: oauth-id-jag+jwt", "Set by: Athenz ZTS",
                                   "Marks an ID-JAG. The draft requires this value"]),
            ("sub", "orange", ["sub: user.alice", "Set by: Athenz ZTS, from the provider class", "The user the agent acts for"]),
            ("aud", "red", ["aud: the downstream authorization server's issuer", "Set by: the request's audience, kept by ZTS",
                            "Checked by: ZTS at redemption. Another server: HTTP 400", "(unknown audience)"]),
            ("client_id", "red", ["client_id: idjag.agent", "Set by: ZTS, from the agent's certificate",
                                  "The service that may redeem this ID-JAG"]),
            ("scope", "red", ["scope: the requested role", "Set by: the request, limited to alice's roles",
                              "ZTS issues it only if alice holds the role and the agent's",
                              "policy allows zts.jag_exchange. Otherwise HTTP 403"]),
            ("request.requested_token_type", "orange", ["requested_token_type: id-jag", "Set by: the agent's request",
                                                        "Asks ZTS for an ID-JAG instead of an access token"]),
            ("request.audience", "orange", ["audience: the issuer address", "Set by: the agent's request", "Becomes the ID-JAG's aud"]),
            ("response.token_type", "green", ["token_type: N_A", "Set by: ZTS", "An ID-JAG is not an access token; the gateway refuses it"]),
            ("response.issued_token_type", "green", ["issued_token_type: id-jag", "Set by: ZTS", "Confirms what was issued"]),
        ]),
    "idjag-3-access-token": dict(
        source="access_token", title="3. The access token agentgateway checks",
        sub="RFC 7523 JWT bearer grant at Athenz ZTS, redeeming the ID-JAG",
        marks=[
            ("iss", "red", ["iss: the issuer address", "Set by: Athenz ZTS (athenz.zts.oauth_issuer)",
                            "Checked by: agentgateway jwt-authn, with the signing keys",
                            "from the issuer address over HTTPS. A token not signed by ZTS: 401"]),
            ("aud", "red", ["aud: idjag", "Set by: ZTS, the Athenz domain of the role",
                            "Checked by: agentgateway jwt-authn. The ID-JAG sent here: 401"]),
            ("scp", "red", ["scp: tools-caller", "Set by: ZTS, the roles alice holds in that domain",
                            "Checked by: agentgateway mcp-authz (k8s/policy.yaml)"]),
            ("sub", "orange", ["sub: user.alice", "Set by: ZTS, copied from the ID-JAG", "The user the call is for"]),
            ("client_id", "orange", ["client_id: idjag.agent", "Set by: ZTS, from the agent's certificate",
                                     "The service that redeemed the ID-JAG"]),
            ("cnf.x5t#S256", "green", ["cnf: the agent certificate's thumbprint", "Set by: ZTS",
                                       "agentgateway does not check it; works as a bearer token"]),
            ("request.grant_type", "orange", ["grant_type: jwt-bearer", "Set by: the agent's request",
                                              "RFC 7523: the ID-JAG is the grant itself"]),
            ("response.token_type", "green", ["token_type: Bearer", "Set by: ZTS", "expires_in 3600: one hour"]),
        ]),
}

if __name__ == "__main__":
    token_cards.main()
