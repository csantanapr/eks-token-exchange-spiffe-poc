#!/usr/bin/env bash
# Smoke test: the allowed case must work and every denied case must be refused.
# Exits non-zero on any wrong outcome.
source "$(dirname "$0")/common.sh"
venv playwright==1.65.3 httpx
"$PY" -m playwright install chromium >/dev/null
load_outputs
FAIL=0

step "The issuer's public address: metadata and keys over HTTPS, token endpoint not published"
META=$(curl -sf "$ISSUER_URL/zts/v1/.well-known/openid-configuration")
"$PY" - "$META" "$ISSUER_URL" <<'PYEOF'
import json, sys
meta = json.loads(sys.argv[1])
assert meta["issuer"] == sys.argv[2] + "/zts/v1", meta["issuer"]
print("issuer       ", meta["issuer"])
print("jwks_uri     ", meta["jwks_uri"])
PYEOF
KEYS=$(curl -sf "$ISSUER_URL/zts/v1/oauth2/keys" | "$PY" -c 'import json,sys; print(len(json.load(sys.stdin)["keys"]))')
[ "$KEYS" -ge 1 ] && echo "PASS  signing keys served over HTTPS ($KEYS key)" || { echo "FAIL  no signing keys"; FAIL=1; }
CODE=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$ISSUER_URL/zts/v1/oauth2/token")
[ "$CODE" = 404 ] && echo "PASS  token endpoint is not published (HTTP 404)" || { echo "FAIL  token endpoint answered HTTP $CODE"; FAIL=1; }

step "Step 1: alice signs in through Cognito Managed Login (headless browser)"
"$PY" "$ROOT/scripts/sign_in.py" "$BUILD/outputs.json"
# Copy the ID token into the agent pod's /tmp, never onto a command line.
kubectl -n idjag exec -i deploy/agent -- sh -c 'umask 077; cat > /tmp/id_token' < "$BUILD/alice.id_token"

# run <mode>: run the agent in the pod.
run() { kubectl -n idjag exec deploy/agent -- python /app/agent.py "$1" /tmp/id_token 2>&1 | grep -v "^Session termination failed"; }

# check <expect ALLOWED|DENIED> <mode> <label>
check() {
  local out result
  out=$(run "$2") || true
  result=$(printf '%s\n' "$out" | tail -1)
  if [[ "$result" == "$1"* ]]; then
    printf 'PASS  %-62s %s\n' "$3" "$result"
  else
    printf 'FAIL  %-62s expected %s, got: %s\n' "$3" "$1" "$result"; FAIL=1
  fi
}

step "The flow, as the agent runs it"
# ZTS needs a moment to see the domain deploy.sh just created, so retry a refusal.
OUT=""
for _ in 1 2 3 4 5 6; do
  OUT=$(run allowed) || true
  [[ "$(printf '%s\n' "$OUT" | tail -1)" == ALLOWED* ]] && break
  sleep 10
done
printf '%s\n' "$OUT"
[[ "$(printf '%s\n' "$OUT" | tail -1)" == ALLOWED* ]] && echo "PASS  ID token -> ID-JAG -> access token -> tool call" || { echo "FAIL  the flow"; FAIL=1; }

step "Check matrix"
check DENIED raw-id-token "alice's Cognito ID token sent to the gateway"
check DENIED id-jag "the ID-JAG sent to the gateway (it is not an access token)"
check DENIED no-token "no token"
check DENIED other-role "ID-JAG for a role alice does not hold (refused by ZTS)"
check DENIED other-audience "ID-JAG addressed to a different server, redeemed here (refused by ZTS)"
check DENIED direct "pod calls the MCP server directly, around the gateway"

step "Every AWS resource carries auto-delete=no"
"$PY" "$ROOT/scripts/check_tags.py" --name "$NAME" --region "$AWS_REGION" || FAIL=1

rm -f "$BUILD/alice.id_token"
[ $FAIL -eq 0 ] && echo "All checks passed." || { echo "Some checks failed."; exit 1; }
