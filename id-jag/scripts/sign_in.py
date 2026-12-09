"""Step 1 of the flow: alice signs in through the real Cognito Managed Login page.

Headless Chromium runs the authorization code flow with PKCE and `state`,
redirecting to a loopback address (RFC 8252). The ID token is saved to
.build/alice.id_token (mode 0600) and never printed.
"""

import base64
import hashlib
import json
import os
import secrets
import sys
import urllib.parse

import boto3
import httpx
from playwright.sync_api import sync_playwright

REDIRECT = "http://localhost:8765/callback"
outputs = sys.argv[1]
# AWS_PROFILE is read here so a named profile works the same as the AWS CLI.
SESSION = boto3.Session(profile_name=os.environ.get("AWS_PROFILE"))
out = {k: v["value"] for k, v in json.load(open(outputs)).items()}
sm = SESSION.client("secretsmanager", region_name=out["region"])
user = json.loads(sm.get_secret_value(SecretId=f"{out['name']}/test-user")["SecretString"])

verifier = secrets.token_urlsafe(48)
challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
state = secrets.token_urlsafe(16)
query = urllib.parse.urlencode({
    "client_id": out["app_client_id"], "response_type": "code", "redirect_uri": REDIRECT,
    "scope": "openid email profile", "state": state,
    "code_challenge": challenge, "code_challenge_method": "S256"})

with sync_playwright() as pw:
    browser = pw.chromium.launch()
    page = browser.new_page()
    seen = {}
    page.route("http://localhost:8765/**", lambda route: (seen.update(url=route.request.url),
                                                          route.fulfill(status=200, body="signed in")))
    page.goto(f"https://{out['cognito_domain']}/oauth2/authorize?{query}")
    # Managed Login renders a mobile and a desktop copy of the form; use the visible one.
    page.locator("input[name=username]:visible").first.fill(user["username"])
    page.locator("input[name=password]:visible").first.fill(user["password"])
    page.locator("button[type=submit]:visible, input[type=submit]:visible").first.click()
    page.wait_for_url("http://localhost:8765/**", timeout=30000)
    browser.close()

params = urllib.parse.parse_qs(urllib.parse.urlparse(seen["url"]).query)
if params.get("state") != [state]:
    sys.exit("state mismatch on the sign-in redirect")
resp = httpx.post(f"https://{out['cognito_domain']}/oauth2/token",
                  data={"grant_type": "authorization_code", "code": params["code"][0], "client_id": out["app_client_id"],
                        "redirect_uri": REDIRECT, "code_verifier": verifier})
resp.raise_for_status()
path = os.path.join(os.path.dirname(outputs), "alice.id_token")
with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
    f.write(resp.json()["id_token"])
print("signed in as alice through Managed Login; ID token saved (not printed)")
