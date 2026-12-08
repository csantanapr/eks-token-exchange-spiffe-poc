#!/usr/bin/env bash
# One command: AWS infrastructure, workload identity, images, agentgateway,
# workloads and a test user. Safe to run again.
source "$(dirname "$0")/common.sh"
START=$SECONDS

step "Checking prerequisites"
for tool in aws terraform kubectl helm python3; do
  command -v "$tool" >/dev/null || { echo "missing: $tool (see README, Prerequisites)"; exit 1; }
done
if command -v docker >/dev/null; then OCI=docker
elif command -v finch >/dev/null; then OCI=finch
else echo "missing: docker or finch"; exit 1; fi
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || { echo "python3 3.10 or later is required"; exit 1; }
aws sts get-caller-identity --query Arn --output text >/dev/null || { echo "aws: no credentials"; exit 1; }
venv

step "Terraform: VPC, EKS Auto Mode cluster, Cognito, Lambda, IAM, DynamoDB, ECR, CloudFront (about 12 minutes the first time)"
$TF init -input=false >/dev/null
$TF apply -input=false -auto-approve
load_outputs
aws eks update-kubeconfig --name "$CLUSTER_NAME" --region "$AWS_REGION" --kubeconfig "$KUBECONFIG" >/dev/null
kubectl apply -f "$ROOT/k8s/namespace.yaml"

step "Workload identity provider and template, Cognito identity provider, exchange client"
"$PY" "$ROOT/scripts/workload_identity.py" create --outputs "$BUILD/outputs.json" \
  --tags "{\"sample\": \"$NAME\", \"auto-delete\": \"no\"}" > "$BUILD/workload-identity.json"
eval "$("$PY" "$ROOT/scripts/env_from_json.py" "$BUILD/workload-identity.json")"

step "Building and pushing images to your ECR ($OCI)"
REGISTRY="${AGENT_REPO%%/*}"
aws ecr get-login-password --region "$AWS_REGION" | $OCI login --username AWS --password-stdin "$REGISTRY" >/dev/null
TAG=$(cat "$ROOT"/agent/*.py "$ROOT"/agent/Dockerfile "$ROOT"/agent/requirements.lock \
          "$ROOT"/mcp-server/* | sha256sum | cut -c1-12)
export AGENT_IMAGE="$AGENT_REPO:$TAG" MCP_IMAGE="$MCP_REPO:$TAG"
$OCI build --quiet --platform linux/amd64 -t "$AGENT_IMAGE" "$ROOT/agent" >/dev/null
$OCI build --quiet --platform linux/amd64 -t "$MCP_IMAGE" "$ROOT/mcp-server" >/dev/null
$OCI push --quiet "$AGENT_IMAGE" >/dev/null
$OCI push --quiet "$MCP_IMAGE" >/dev/null

step "agentgateway v1.3.1 (Gateway API v1.5.1 CRDs; Helm charts from cr.agentgateway.dev)"
kubectl apply --server-side -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.5.1/experimental-install.yaml >/dev/null
helm upgrade --install agentgateway-crds oci://cr.agentgateway.dev/charts/agentgateway-crds \
  --version v1.3.1 --namespace agentgateway-system --create-namespace >/dev/null
# fullnameOverride frees the name "agentgateway" for the Gateway's data plane.
helm upgrade --install agentgateway oci://cr.agentgateway.dev/charts/agentgateway \
  --version v1.3.1 --namespace agentgateway-system --set fullnameOverride=agentgateway-controller --wait >/dev/null
kubectl apply -f "$ROOT/k8s/gateway.yaml"

step "Workloads and policies"
for f in mcp-server.yaml agent.yaml policies/delegated-agent.yaml policies/mcp-server-gateway-only.yaml; do
  "$PY" "$ROOT/scripts/render.py" "$ROOT/k8s/$f" | kubectl apply -f -
done
kubectl -n agentgateway-system rollout status deployment/agentgateway --timeout=300s
for d in mcp-server agent other-agent; do
  kubectl -n token-exchange rollout status "deployment/$d" --timeout=600s
done

step "Test user"
"$PY" "$ROOT/scripts/test_user.py" --outputs "$BUILD/outputs.json"

printf '\nDone in %d min.\n  Chat UI:    %s  (sign in as alice)\n  Smoke test: make test\n  Clean up:   make destroy\n' \
  $(( (SECONDS - START) / 60 )) "$UI_URL"
