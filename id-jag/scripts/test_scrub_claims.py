"""Offline test for scrub_claims.py: identifiers are replaced, and a leftover fails the run."""

import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).with_name("scrub_claims.py")
SUB = "11111111-2222-3333-4444-555555555555"
HASH = "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789abcdefg"  # 43 characters, like a SHA-256 thumbprint


def run(tmp_path, extra=None):
    outputs = {k: {"value": v} for k, v in {
        "cognito_issuer": "https://cognito-idp.us-west-2.amazonaws.com/us-west-2_AbCdEf123",
        "cognito_domain": "myprefix.auth.us-west-2.amazoncognito.com",
        "issuer_url": "https://d1234abcd5678.cloudfront.net",
        "user_pool_id": "us-west-2_AbCdEf123", "app_client_id": "appclient123",
        "cluster_name": "demo1"}.items()}
    issuer = outputs["issuer_url"]["value"] + "/zts/v1"
    data = {
        "id_token": {"header": {"kid": "realkid", "alg": "RS256"},
                     "payload": {"sub": SUB, "email": "alice@corp.test", "cognito:username": "alice",
                                 "aud": "appclient123", "at_hash": "abc", "iss": outputs["cognito_issuer"]["value"]}},
        "id_jag": {"header": {"typ": "oauth-id-jag+jwt"},
                   "payload": {"aud": issuer, "sub": "user.alice", "jti": SUB.replace("1", "2"),
                               "note": "acct 123456789012", **(extra or {})},
                   "request": {"audience": issuer}, "response": {"token_type": "N_A"}},
        "access_token": {"header": {}, "payload": {"cnf": {"x5t#S256": HASH}}, "response": {}},
    }
    (tmp_path / "o.json").write_text(json.dumps(outputs))
    return subprocess.run([sys.executable, str(SCRIPT), str(tmp_path / "o.json")],
                          input=json.dumps(data), capture_output=True, text=True)


def test_identifiers_are_replaced(tmp_path):
    r = run(tmp_path)
    assert r.returncode == 0, r.stderr
    for real in ("AbCdEf123", "d1234abcd5678", "myprefix", SUB, "alice@corp.test", "realkid", "appclient123",
                 "123456789012", "demo1", HASH):
        assert real not in r.stdout
    for placeholder in ("us-west-2_EXAMPLE", "<id>.cloudfront.net", "alice-sub", "<kid>", "<app-client-id>",
                        "111122223333", "<alice-email>", "<cert-thumbprint>", "oauth-id-jag+jwt"):
        assert placeholder in r.stdout


def test_a_leftover_value_fails_the_run(tmp_path):
    # None of these is a value the replacement rules know, so the final check must stop each one.
    for leak, label in ((("eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ4In0.sig"), "JWT"),
                        (HASH, "long hash-like string"),
                        ("https://zzzzzzzzzz9.cloudfront.net/x", "CloudFront host"),
                        ("us-west-2_Other999", "Cognito pool ID")):
        r = run(tmp_path, {"leak": leak})
        assert r.returncode != 0 and label in r.stderr and r.stdout == "", label
