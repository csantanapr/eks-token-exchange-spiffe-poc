#!/usr/bin/env bash
# Print the decoded claims of every token in the flow, signatures cut and identifiers
# replaced by placeholders. Needs a deployed stack (make deploy). Prints no complete token.
source "$(dirname "$0")/common.sh"
venv playwright==1.65.3 httpx
"$PY" -m playwright install chromium >/dev/null
load_outputs

"$PY" "$ROOT/scripts/sign_in.py" "$BUILD/outputs.json" >&2
kubectl -n idjag exec -i deploy/agent -- sh -c 'umask 077; cat > /tmp/id_token' < "$BUILD/alice.id_token"
kubectl -n idjag exec deploy/agent -- python /app/show_tokens.py /tmp/id_token 2>/dev/null | tail -1 \
  | "$PY" "$ROOT/scripts/scrub_claims.py" "$BUILD/outputs.json"
kubectl -n idjag exec deploy/agent -- rm -f /tmp/id_token
rm -f "$BUILD/alice.id_token"
