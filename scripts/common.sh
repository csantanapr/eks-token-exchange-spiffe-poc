# Shared settings for deploy.sh, test.sh and destroy.sh.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD="$ROOT/.build"
mkdir -p "$BUILD"
chmod 700 "$BUILD"
export AWS_REGION="${AWS_REGION:-us-west-2}"
export NAME="${NAME:-token-exchange-poc}"
export TF_VAR_region="$AWS_REGION" TF_VAR_name="$NAME"
# This sample's own kubeconfig, so your ~/.kube/config is not changed.
export KUBECONFIG="$BUILD/kubeconfig"
VENV="$BUILD/venv"
export PIP_DISABLE_PIP_VERSION_CHECK=1
PY="$VENV/bin/python"
TF="terraform -chdir=$ROOT/terraform"

step() { printf '\n==> %s\n' "$*"; }

# A private Python environment with the packages the scripts need.
venv() {
  [ -x "$PY" ] || python3 -m venv "$VENV"
  "$PY" -m pip install --quiet --upgrade "boto3>=1.44.20" "$@"
}

# Export every terraform output as an upper-case environment variable.
load_outputs() {
  $TF output -json > "$BUILD/outputs.json"
  eval "$("$PY" "$ROOT/scripts/env_from_json.py" "$BUILD/outputs.json")"
}
