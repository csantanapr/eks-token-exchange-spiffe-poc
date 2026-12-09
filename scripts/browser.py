"""Browser steps for the smoke test, through the real Managed Login page (headless Chromium).

  token        Sign in as a test user (--user alice, the default, or bob) with the
               authorization code flow (PKCE + state), redirecting to a loopback address
               (RFC 8252), and save the access and ID tokens to .build/<user>.token and
               .build/<user>.id_token (mode 0600). The tokens are never printed.
  ui           Open the chat UI on its CloudFront address, sign in as alice,
               ask about an order and require the tool's answer.
               --screenshots DIR saves the pages it passes through.

Credentials come from Secrets Manager (<name>/test-user, <name>/test-user-bob, <name>/web-client).
"""

import argparse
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


def secret(sm, secret_id):
    return json.loads(sm.get_secret_value(SecretId=secret_id)["SecretString"])


def sign_in(page, user):
    """Fill the Managed Login form (it renders a mobile and a desktop copy; use the visible one)."""
    page.locator("input[name=username]:visible").first.fill(user["username"])
    page.locator("input[name=password]:visible").first.fill(user["password"])
    page.locator("button[type=submit]:visible, input[type=submit]:visible").first.click()


def get_token(out, user, web, browser, build):
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    query = urllib.parse.urlencode({
        "client_id": web["OAUTH_COGNITO_CLIENT_ID"], "response_type": "code", "redirect_uri": REDIRECT,
        "scope": "openid email profile mcp-gateway/tools.call", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})
    page = browser.new_page()
    seen = {}
    page.route("http://localhost:8765/**", lambda route: (seen.update(url=route.request.url),
                                                         route.fulfill(status=200, body="signed in")))
    page.goto(f"https://{out['cognito_domain']}/oauth2/authorize?{query}")
    sign_in(page, user)
    page.wait_for_url("http://localhost:8765/**", timeout=30000)
    params = urllib.parse.parse_qs(urllib.parse.urlparse(seen["url"]).query)
    if params.get("state") != [state]:
        sys.exit("state mismatch on the sign-in redirect")
    resp = httpx.post(f"https://{out['cognito_domain']}/oauth2/token",
                      auth=(web["OAUTH_COGNITO_CLIENT_ID"], web["OAUTH_COGNITO_CLIENT_SECRET"]),
                      data={"grant_type": "authorization_code", "code": params["code"][0],
                            "redirect_uri": REDIRECT, "code_verifier": verifier})
    resp.raise_for_status()
    for name, key in ((f"{user['username']}.token", "access_token"), (f"{user['username']}.id_token", "id_token")):
        with open(os.open(os.path.join(build, name), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            f.write(resp.json()[key])
    print(f"signed in as {user['username']} through Managed Login; tokens saved (not printed)")


def ui_check(out, user, browser, shots, question, expect):
    page = browser.new_page(viewport={"width": 1280, "height": 800})

    def shot(name):
        if shots:
            page.screenshot(path=os.path.join(shots, name))

    # Right after a rollout the load balancer may need a minute to mark the new pod healthy.
    for _ in range(12):
        page.goto(out["ui_url"])
        button = page.get_by_role("button", name="Continue with").first   # Chainlit's Cognito button
        try:
            button.wait_for(timeout=15000)
            break
        except Exception:
            continue
    button.click()
    page.wait_for_selector("input[name=username]", timeout=30000)
    shot("01-managed-login.png")
    sign_in(page, user)
    page.wait_for_url(out["ui_url"] + "/**", timeout=30000)
    page.get_by_text("Tools available through agentgateway", exact=False).or_(
        page.get_by_text("not available to this agent", exact=False)).first.wait_for(timeout=60000)
    shot("02-signed-in.png")
    box = page.locator("#chat-input, textarea").first
    box.fill(question)
    box.press("Enter")
    page.get_by_text(expect, exact=False).last.wait_for(timeout=120000)
    page.wait_for_timeout(1500)
    shot("03-answer.png")
    print(f"UI: signed in as alice through Managed Login, asked {question!r}, answer contains {expect!r}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["token", "ui"])
    p.add_argument("--outputs", required=True)
    p.add_argument("--user", choices=["alice", "bob"], default="alice")
    p.add_argument("--screenshots")
    p.add_argument("--question", default="What is the status of order ORD-1001?")
    p.add_argument("--expect", default="delivered")
    a = p.parse_args()
    out = {k: v["value"] for k, v in json.load(open(a.outputs)).items()}
    sm = boto3.client("secretsmanager", region_name=out["region"])
    user = secret(sm, f"{out['name']}/test-user" + ("-bob" if a.user == "bob" else ""))
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        if a.action == "token":
            get_token(out, user, secret(sm, out["web_secret_id"]), browser, os.path.dirname(a.outputs))
        else:
            ui_check(out, user, browser, a.screenshots, a.question, a.expect)
        browser.close()


if __name__ == "__main__":
    main()
