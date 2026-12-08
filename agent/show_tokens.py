"""Print the claims of every token in the flow, signatures cut, as JSON.

usage: python show_tokens.py <user-access-token-file> <user-id-token-file>

Run inside the agent pod (`make show-tokens` does it). It decodes:
  access_token  the user's sign-in access token (read from the file)
  id_token      the user's sign-in ID token (read from the file)
  jwt_svid      a fresh JWT-SVID for this pod (the actor token)
  delegated     the delegated token Cognito issues for this user and this pod

Only the decoded header and payload are printed, never a complete token.
The caller scrubs the identifiers before anything is shown or committed.
"""

import base64
import json
import sys

import token_exchange


def decode(token: str) -> dict:
    def part(s):
        return json.loads(base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)))

    header, payload, _signature = token.split(".")      # the signature is dropped here
    return {"header": part(header), "payload": part(payload)}


access = open(sys.argv[1]).read().strip()
id_token = open(sys.argv[2]).read().strip()
delegated, expires_in = token_exchange.delegated_token(access)
print(json.dumps({
    "access_token": decode(access),
    "id_token": decode(id_token),
    "jwt_svid": decode(token_exchange.workload_token()),
    "delegated": decode(delegated) | {"expires_in": expires_in},
}))
