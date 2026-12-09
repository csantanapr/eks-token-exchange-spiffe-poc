"""Run the flow once and print the decoded tokens as one JSON line on stdout.

usage: python show_tokens.py <id-token-file>

Runs inside the agent pod (scripts/show_tokens.sh). For each token it prints the
decoded header and payload, and for the two ZTS exchanges the request fields that
were sent and the response fields that came back. The signatures are not printed.
scripts/scrub_claims.py replaces every identifier before anything is shown.
"""

import json
import sys

import agent

id_token = open(sys.argv[1]).read().strip()
request_jag = {
    "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
    "requested_token_type": agent.JAG,
    "subject_token_type": "urn:ietf:params:oauth:token-type:id_token",
    "scope": agent.ROLE,
    "audience": agent.ISSUER,
}
request_access = {"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer"}


def decoded(jwt):
    return {"header": agent.header(jwt), "payload": agent.claims(jwt)}


def post(zts, form):
    r = zts.post(f"{agent.ZTS}/oauth2/token", data=form)
    r.raise_for_status()
    body = r.json()
    # The token itself is returned in access_token; everything else is shown as it came.
    return body["access_token"], {k: v for k, v in body.items() if k != "access_token"}


with agent.zts_client() as zts:
    id_jag, jag_response = post(zts, {**request_jag, "subject_token": id_token})
    access, access_response = post(zts, {**request_access, "assertion": id_jag})

print(json.dumps({
    "id_token": decoded(id_token),
    "id_jag": {**decoded(id_jag), "request": request_jag, "response": jag_response},
    "access_token": {**decoded(access), "request": request_access, "response": access_response},
}))
