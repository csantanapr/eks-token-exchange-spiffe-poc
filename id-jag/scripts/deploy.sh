#!/usr/bin/env bash
# One command: AWS infrastructure, Athenz, agentgateway, the MCP server, the
# agent and a test user. Safe to run again.
source "$(dirname "$0")/common.sh"
source "$ROOT/scripts/athenz.sh"
START=$SECONDS

step "Checking prerequisites"
for tool in aws terraform kubectl helm python3 git make openssl curl; do
  command -v "$tool" >/dev/null || { echo "missing: $tool (see README, Prerequisites)"; exit 1; }
done
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || { echo "python3 3.10 or later is required"; exit 1; }
aws sts get-caller-identity --query Arn --output text >/dev/null || { echo "aws: no credentials"; exit 1; }
venv

step "Terraform: VPC, EKS Auto Mode cluster, Cognito, CloudFront for the issuer address (about 12 minutes the first time)"
$TF init -input=false >/dev/null
$TF apply -input=false -auto-approve
load_outputs
aws eks update-kubeconfig --name "$CLUSTER_NAME" --region "$AWS_REGION" --kubeconfig "$KUBECONFIG" >/dev/null
kubectl apply -f "$ROOT/k8s/namespace.yaml" >/dev/null

step "agentgateway v1.3.1 (Gateway API v1.5.1 CRDs; Helm charts from cr.agentgateway.dev)"
kubectl apply --server-side -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.5.1/experimental-install.yaml >/dev/null
helm upgrade --install agentgateway-crds oci://cr.agentgateway.dev/charts/agentgateway-crds \
  --version v1.3.1 --namespace agentgateway-system --create-namespace >/dev/null
# fullnameOverride frees the name "agentgateway" for the Gateway's data plane.
helm upgrade --install agentgateway oci://cr.agentgateway.dev/charts/agentgateway \
  --version v1.3.1 --namespace agentgateway-system --set fullnameOverride=agentgateway-controller --wait >/dev/null
kubectl apply -f "$ROOT/k8s/gateway.yaml" >/dev/null

step "Athenz $ATHENZ_TAG: ZMS, ZTS and database"
athenz_deploy
step "Athenz: Cognito as the trusted identity provider, public issuer address"
athenz_configure_zts
step "Athenz: domain, roles, policy, agent identity"
athenz_bootstrap
athenz_agent_certificate

step "Public issuer address (CloudFront), then agentgateway policy, MCP server and agent"
"$PY" "$ROOT/scripts/render.py" "$ROOT/k8s/zts-public.yaml" | kubectl apply -f - >/dev/null
kubectl -n athenz rollout status deployment/zts-public --timeout=300s
kubectl -n idjag create configmap app --from-file="$ROOT/app" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
for f in policy.yaml mcp-server.yaml agent.yaml; do
  "$PY" "$ROOT/scripts/render.py" "$ROOT/k8s/$f" | kubectl apply -f - >/dev/null
done
kubectl -n agentgateway-system rollout status deployment/agentgateway --timeout=300s
for d in mcp-server agent; do kubectl -n idjag rollout status "deployment/$d" --timeout=600s; done
echo "waiting for CloudFront to serve $ISSUER_URL/zts/v1/.well-known/openid-configuration"
for _ in $(seq 60); do
  curl -sf "$ISSUER_URL/zts/v1/.well-known/openid-configuration" >/dev/null && break
  sleep 10
done
curl -sf "$ISSUER_URL/zts/v1/.well-known/openid-configuration" >/dev/null || { echo "the issuer address did not come up"; exit 1; }

step "Test user"
"$PY" "$ROOT/scripts/test_user.py" --outputs "$BUILD/outputs.json"

printf '\nDone in %d min.\n  Issuer:     %s/zts/v1  (Athenz ZTS, metadata and keys only)\n  Smoke test: make -C id-jag test\n  Clean up:   make -C id-jag destroy\n' \
  $(( (SECONDS - START) / 60 )) "$ISSUER_URL"
