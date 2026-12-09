# Shared settings for deploy.sh, test.sh and destroy.sh.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD="$ROOT/.build"
mkdir -p "$BUILD"
chmod 700 "$BUILD"
export AWS_REGION="${AWS_REGION:-us-west-2}"
export NAME="${NAME:-idjag-poc}"
export TF_VAR_region="$AWS_REGION" TF_VAR_name="$NAME"
# This sample's own kubeconfig, so your ~/.kube/config is not changed.
export KUBECONFIG="$BUILD/kubeconfig"
VENV="$BUILD/venv"
export PIP_DISABLE_PIP_VERSION_CHECK=1
PY="$VENV/bin/python"
TF="terraform -chdir=$ROOT/terraform"

# Athenz, from the community distribution (unofficial; pinned to a commit) and
# the Athenz release it ships images for. Nothing of theirs is vendored here.
ATHENZ_DIST_REPO=https://github.com/athenz-community/athenz-distribution.git
ATHENZ_DIST_COMMIT=90eed7400acf3d06167877bc4740b6a9ff9edc48
ATHENZ_TAG=v1.12.53
DIST="$BUILD/athenz-distribution"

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
  export ISSUER_URL="$ISSUER_URL" ISSUER_HOST="${ISSUER_URL#https://}"
}

# Run a command in the Athenz CLI pod as the Athenz administrator.
zms() {
  kubectl -n athenz exec -i deploy/athenz-cli -c athenz-cli -- zms-cli -i user.athenz_admin \
    -z https://athenz-zms-server.athenz:4443/zms/v1 \
    -key /var/run/athenz/athenz_admin.private.pem -cert /var/run/athenz/athenz_admin.cert.pem "$@"
}
