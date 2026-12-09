"""Replace every identifier in decoded token claims with a placeholder, then verify.

usage: show_tokens.py output (JSON on stdin) | python scrub_claims.py <outputs.json>
       python scrub_claims.py --check FILE...   (fails if FILE holds a value that must be scrubbed)

Prints each token's header, payload and exchange fields as JSON. Fails (exit 1,
prints nothing) if a real value from this deployment, a UUID, an e-mail address,
a 12-digit number, a long hash-like string, a CloudFront host or a Cognito pool
ID is still present after scrubbing, so an unscrubbed value cannot be pasted
into the README by accident.
"""

import json
import re
import sys

UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
ACCOUNT, EMAIL = "111122223333", "<alice-email>"
# Claims whose value is a hash, thumbprint or other identifier with no placeholder of its own.
HASHED = {"kid": "<kid>", "at_hash": "<at-hash>", "x5t#S256": "<cert-thumbprint>"}

LEAK_PATTERNS = (
    ("UUID", UUID),
    ("e-mail", r"[\w.+-]+@[\w.-]+"),
    ("12-digit number", r"\b(?!111122223333)\d{12}\b"),
    ("JWT", r"eyJ[\w-]{10,}\."),
    ("long hash-like string", r"[A-Za-z0-9_-]{40,}"),
    ("CloudFront host", r"\b(?!<id>)[a-z0-9]{8,}\.cloudfront\.net"),
    ("Cognito pool ID", r"us-west-2_(?!EXAMPLE)[A-Za-z0-9]+"),
)


def find_leaks(text, prose=False):
    # Prose has long URL slugs, so the hash-like check applies only to decoded claims.
    return [f"{name} still present" for name, pat in LEAK_PATTERNS
            if re.search(pat, text) and not (prose and name == "long hash-like string")]


if sys.argv[1] == "--check":
    # make check: fail if a file that is published (README, docs) holds a value that must be scrubbed.
    bad = [f"{f}: {m}" for f in sys.argv[2:] for m in find_leaks(open(f).read(), prose=True)]
    sys.exit("\n".join(bad) if bad else 0)

out = {k: v["value"] for k, v in json.load(open(sys.argv[1])).items()}
data = json.load(sys.stdin)

# Real value -> placeholder. Longest first so a long value is replaced before its parts.
real = {
    out["cognito_issuer"]: "https://cognito-idp.us-west-2.amazonaws.com/us-west-2_EXAMPLE",
    out["issuer_url"]: "https://<id>.cloudfront.net",
    out["cognito_domain"].split(".")[0]: "<domain-prefix>",
    out["issuer_url"].split("//")[1]: "<id>.cloudfront.net",
    out["user_pool_id"]: "us-west-2_EXAMPLE",
    out["app_client_id"]: "<app-client-id>",
    out["cluster_name"]: "idjag-poc",
}
# Alice's own identifiers, learned from her ID token.
id_claims = data["id_token"]["payload"]
real[id_claims["sub"]] = "alice-sub"
for key in ("email", "cognito:username"):
    if key in id_claims and id_claims[key] != "alice":
        real[id_claims[key]] = "alice" if key == "cognito:username" else EMAIL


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
        return HASHED.get(key) or scrub_text(v)
    return v


clean = walk(data)
text = json.dumps(clean, indent=2)

# Verify: nothing real may be left. Placeholders are checked against their real values.
leaks = [f"real value still present: {placeholder}" for value, placeholder in real.items()
         if value and value in text and value not in placeholder]
leaks += find_leaks(text)
if leaks:
    sys.exit("scrub check failed:\n  " + "\n  ".join(leaks))

for name, token in clean.items():
    print(f"## {name}")
    print(json.dumps(token, indent=2))
