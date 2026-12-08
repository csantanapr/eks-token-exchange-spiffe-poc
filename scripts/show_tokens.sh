#!/usr/bin/env bash
# Print the decoded claims of every token in the flow, signatures cut and identifiers
# replaced by placeholders. Needs a deployed stack (make deploy). Prints no complete token.
source "$(dirname "$0")/common.sh"
venv playwright==1.65.3 httpx
"$PY" -m playwright install chromium >/dev/null
load_outputs
NS=token-exchange

"$PY" "$ROOT/scripts/browser.py" token --outputs "$BUILD/outputs.json" >&2
for f in alice.token alice.id_token; do
  kubectl -n $NS exec -i deploy/agent -- sh -c "umask 077; cat > /tmp/$f" < "$BUILD/$f"
done
kubectl -n $NS exec deploy/agent -- python entrypoint.py python show_tokens.py /tmp/alice.token /tmp/alice.id_token \
  2>/dev/null | tail -1 | "$PY" "$ROOT/scripts/scrub_claims.py" "$BUILD/outputs.json" "$BUILD/workload-identity.json"
kubectl -n $NS exec deploy/agent -- rm -f /tmp/alice.token /tmp/alice.id_token
rm -f "$BUILD/alice.token" "$BUILD/alice.id_token"
