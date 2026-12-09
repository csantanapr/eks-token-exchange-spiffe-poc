#!/usr/bin/env bash
# Offline checks, no AWS calls: terraform validate, diagrams, and a scan for
# credentials, tokens, account IDs and internal names.
source "$(dirname "$0")/common.sh"
FAIL=0
venv

step "Python syntax"
"$PY" -m compileall -q "$ROOT/scripts" "$ROOT/app" || FAIL=1

step "Terraform fmt and validate"
terraform -chdir="$ROOT/terraform" fmt -check -recursive || FAIL=1
terraform -chdir="$ROOT/terraform" init -backend=false -input=false >/dev/null && \
  terraform -chdir="$ROOT/terraform" validate || FAIL=1

step "Diagram"
for f in "$ROOT"/docs/*.drawio; do
  python3 "$ROOT/../tools/diagrams/check_drawio.py" "$f" || FAIL=1
done

step "Secret and identifier scan (working tree)"
"$PY" "$ROOT/../scripts/scan.py" "$ROOT" || FAIL=1

[ $FAIL -eq 0 ] && echo "All offline checks passed." || { echo "Some checks failed."; exit 1; }
