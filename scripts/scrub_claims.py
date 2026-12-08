"""Replace every identifier in decoded token claims with a placeholder, then verify.

usage: show_tokens.py output (JSON on stdin) | python scrub_claims.py <outputs.json> <workload-identity.json>

Prints each token's header and payload as JSON. Fails (exit 1, prints nothing)
if a real value from this deployment, a UUID, an e-mail address or a 12-digit
number is still present after scrubbing, so an unscrubbed value cannot be pasted
into the README by accident.
"""

import json
import re
import sys

UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
ACCOUNT, EMAIL = "111122223333", "alice@example.com"

out = {k: v["value"] for k, v in json.load(open(sys.argv[1])).items()}
wi = json.load(open(sys.argv[2]))
data = json.load(sys.stdin)

# Real value -> placeholder. Longest first so a long value is replaced before its parts.
real = {
    out["cognito_issuer"]: "https://cognito-idp.us-west-2.amazonaws.com/us-west-2_EXAMPLE",
    wi["wi_issuer"]: "https://<issuer-id>.workloads.tokens.sts.global.api.aws",
    out["cognito_domain"].split(".")[0]: "<domain-prefix>",
    out["ui_url"].split("//")[1]: "<id>.cloudfront.net",
    out["user_pool_id"]: "us-west-2_EXAMPLE",
    out["web_client_id"]: "<web-client-id>",
    out["trust_domain"]: "<trust-domain>",
    out["cluster_name"]: "token-exchange-poc",
}
# Alice's own identifiers, learned from her ID token.
id_claims = data["id_token"]["payload"]
real[id_claims["sub"]] = "alice-sub"
for key in ("email", "cognito:username"):
    if key in id_claims and id_claims[key] != "alice":
        real[id_claims[key]] = "alice" if key == "cognito:username" else EMAIL
# The exchange client is the delegated token's client_id.
exchange_client = data["delegated"]["payload"].get("client_id")
if exchange_client:
    real[exchange_client] = "<exchange-client-id>"


def scrub_text(s):
    for value in sorted(real, key=len, reverse=True):
        s = s.replace(value, real[value])
    s = re.sub(r"\b\d{12}\b", ACCOUNT, s)
    s = re.sub(UUID, "<uuid>", s)
    return s


def walk(v, key=""):
    if isinstance(v, dict):
        return {k: walk(x, k) for k, x in v.items()}
    if isinstance(v, list):
        return [walk(x, key) for x in v]
    if isinstance(v, str):
        if key == "kid":
            return "<kid>"
        return scrub_text(v)
    return v


clean = walk(data)
text = json.dumps(clean, indent=2)

# Verify: nothing real may be left. Placeholders are checked against their real values.
leaks = [f"real value still present: {placeholder}" for value, placeholder in real.items()
         if value and value in text and value not in placeholder]
leaks += [f"{name} still present" for name, pat in (("UUID", UUID), ("e-mail", r"[\w.+-]+@(?!example\.com)[\w.-]+"),
                                                 ("12-digit number", r"\b(?!111122223333)\d{12}\b"),
                                                 ("JWT", r"eyJ[\w-]{10,}\.")) if re.search(pat, text)]
if leaks:
    sys.exit("scrub check failed:\n  " + "\n  ".join(leaks))

for name, token in clean.items():
    print(f"## {name}")
    print(json.dumps(token, indent=2))
