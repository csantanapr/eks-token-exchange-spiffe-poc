#!/usr/bin/env bash
# Smoke test: the allowed case must work and every denied case must be refused.
# Exits non-zero on any wrong outcome.
source "$(dirname "$0")/common.sh"
venv playwright==1.65.3 httpx
"$PY" -m playwright install chromium >/dev/null
load_outputs
NS=token-exchange
FAIL=0

step "Signing in as alice and bob through Managed Login (headless browser)"
"$PY" "$ROOT/scripts/browser.py" token --outputs "$BUILD/outputs.json"

"$PY" "$ROOT/scripts/browser.py" token --user bob --outputs "$BUILD/outputs.json"

# Copy the tokens into the agent pods' /tmp, never onto a command line.
for d in agent other-agent; do
  kubectl -n $NS exec -i "deploy/$d" -- sh -c 'umask 077; cat > /tmp/user.token' < "$BUILD/alice.token"
done
kubectl -n $NS exec -i deploy/agent -- sh -c 'umask 077; cat > /tmp/bob.token' < "$BUILD/bob.token"

# check <expect> <deployment> <mode> <url> <label> -- one case. The result line must start with <expect>.
# TOKEN_FILE selects whose sign-in token the pod uses (default: alice's).
check() {
  local expect=$1 deploy=$2 mode=$3 url=${4:-} label=$5
  local result
  result=$(kubectl -n $NS exec "deploy/$deploy" -- \
    python entrypoint.py python check_mcp.py "$mode" "${TOKEN_FILE:-/tmp/user.token}" $url 2>/dev/null | tail -1) || true
  if [[ "$result" == "$expect"* ]]; then printf 'PASS  %-58s %s\n' "$label" "$result"
  else printf 'FAIL  %-58s expected %s, got: %s\n' "$label" "$expect" "$result"; FAIL=1; fi
}

step "Check matrix"
check ALLOWED agent delegated "" "alice via the customer-agent pod (delegated token)"
check DENIED agent bearer "" "alice's sign-in token sent without exchange"
check DENIED other-agent delegated "" "pod under service account other-agent"
check DENIED agent no-actor "" "exchanged token with no actor (no act claim)"
check DENIED agent none "" "no token"
check DENIED agent delegated http://mcp-server.$NS.svc.cluster.local:8080/mcp "pod calls the MCP server directly"
check DENIED agent no-tool-scope "" "exchanged token without the tool scope (openid only)"

step "Groups and attributes on the delegated token"
check ALLOWED agent return "" "alice (group support) can initiate_return"
TOKEN_FILE=/tmp/bob.token check DENIED agent return "" "bob (no group) cannot initiate_return"
check "USERINFO HTTP 200" agent userinfo "https://$COGNITO_DOMAIN/oauth2/userInfo" "delegated token at userInfo (what the exchange client can read)"

step "Chat UI through CloudFront"
if "$PY" "$ROOT/scripts/browser.py" ui --outputs "$BUILD/outputs.json" ${SCREENSHOTS:+--screenshots "$SCREENSHOTS"}; then
  echo "PASS  chat UI answered with the tool result"
else
  echo "FAIL  chat UI"; FAIL=1
fi

rm -f "$BUILD"/{alice,bob}.token "$BUILD"/{alice,bob}.id_token
[ $FAIL -eq 0 ] && echo "All checks passed." || { echo "Some checks failed."; exit 1; }
