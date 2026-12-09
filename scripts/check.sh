#!/usr/bin/env bash
# Offline checks, no AWS calls: unit test, terraform validate, diagrams, and a
# scan for credentials, tokens, account IDs and internal names.
source "$(dirname "$0")/common.sh"
FAIL=0
venv pytest httpx strands-agents==1.69.0 "mcp[cli]>=1.10,<2"

step "Unit tests (token exchange, token scrubbing)"
(cd "$ROOT/agent" && "$PY" -m pytest -q -p no:cacheprovider test_token_exchange.py) || FAIL=1
"$PY" -m pytest -q -p no:cacheprovider "$ROOT/scripts/test_scrub_claims.py" || FAIL=1

step "Terraform fmt and validate"
terraform -chdir="$ROOT/terraform" fmt -check -recursive || FAIL=1
terraform -chdir="$ROOT/terraform" init -backend=false -input=false >/dev/null && \
  terraform -chdir="$ROOT/terraform" validate || FAIL=1

step "Diagrams"
for f in "$ROOT"/docs/images/*.drawio; do
  python3 "$ROOT/tools/diagrams/check_drawio.py" "$f" || FAIL=1
done

step "Architecture sources name no pre token trigger"
if grep -liE "lambda|pre.?token" "$ROOT"/docs/images/architecture.drawio "$ROOT"/docs/images/architecture.svg; then
  echo "the architecture figure names a Lambda or a pre token trigger"; FAIL=1
fi

step "Secret and identifier scan (working tree)"
"$PY" "$ROOT/scripts/scan.py" "$ROOT" || FAIL=1

[ $FAIL -eq 0 ] && echo "All offline checks passed." || { echo "Some checks failed."; exit 1; }
