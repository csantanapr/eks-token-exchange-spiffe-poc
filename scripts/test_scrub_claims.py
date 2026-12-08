"""Offline test for scrub_claims.py: identifiers are replaced, and a leftover fails the run."""

import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).with_name("scrub_claims.py")
SUB = "11111111-2222-3333-4444-555555555555"


def run(tmp_path, delegated_extra=None):
    outputs = {k: {"value": v} for k, v in {
        "cognito_issuer": "https://cognito-idp.us-west-2.amazonaws.com/us-west-2_AbCdEf123",
        "cognito_domain": "myprefix.auth.us-west-2.amazoncognito.com",
        "ui_url": "https://d1234abcd5678.cloudfront.net",
        "user_pool_id": "us-west-2_AbCdEf123", "web_client_id": "webclient123",
        "trust_domain": "demo1.agents.internal", "cluster_name": "demo1"}.items()}
    wi = {"wi_issuer": "https://abcdefghij0123456789.workloads.tokens.sts.global.api.aws"}
    token = {"header": {"kid": "realkid", "alg": "RS256"}, "payload": {"sub": SUB, "jti": SUB.replace("1", "2")}}
    data = {
        "access_token": token,
        "id_token": {"header": {}, "payload": {"sub": SUB, "email": "alice@corp.test", "cognito:username": "alice"}},
        "jwt_svid": {"header": {}, "payload": {"iss": wi["wi_issuer"], "sub": "spiffe://demo1.agents.internal/x/eks/demo1"}},
        "delegated": {"header": {}, "payload": {"client_id": "exchclient456", "iss": outputs["cognito_issuer"]["value"],
                                                "note": "acct 123456789012", **(delegated_extra or {})}},
    }
    (tmp_path / "o.json").write_text(json.dumps(outputs))
    (tmp_path / "w.json").write_text(json.dumps(wi))
    return subprocess.run([sys.executable, str(SCRIPT), str(tmp_path / "o.json"), str(tmp_path / "w.json")],
                          input=json.dumps(data), capture_output=True, text=True)


def test_identifiers_are_replaced(tmp_path):
    r = run(tmp_path)
    assert r.returncode == 0, r.stderr
    for real in ("AbCdEf123", "d1234abcd5678", "abcdefghij0123456789", SUB, "alice@corp.test", "realkid",
                 "exchclient456", "webclient123", "123456789012", "demo1"):
        assert real not in r.stdout
    for placeholder in ("us-west-2_EXAMPLE", "<issuer-id>", "alice-sub", "<kid>", "<exchange-client-id>", "111122223333"):
        assert placeholder in r.stdout


def test_a_leftover_value_fails_the_run(tmp_path):
    # A JWT-looking value is not something the replacement rules know, so the final check must stop it.
    r = run(tmp_path, {"leak": "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ4In0.sig"})
    assert r.returncode != 0 and "JWT" in r.stderr and r.stdout == ""
