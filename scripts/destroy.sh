#!/usr/bin/env bash
# One command: remove everything deploy.sh made, then list anything left.
# Safe to run again, and after a deploy that stopped half way.
source "$(dirname "$0")/common.sh"
START=$SECONDS
venv

if $TF output -json 2>/dev/null | grep -q cluster_name; then
  load_outputs

  step "Kubernetes objects (releases the load balancer targets first)"
  STATUS=$(aws eks describe-cluster --name "$CLUSTER_NAME" --region "$AWS_REGION" \
             --query cluster.status --output text 2>/dev/null || echo NONE)
  if [ "$STATUS" = CREATING ]; then
    # A deploy that stopped half way can leave the cluster still being created.
    echo "cluster is still being created; waiting for it before deleting"
    aws eks wait cluster-active --name "$CLUSTER_NAME" --region "$AWS_REGION" || true
    STATUS=ACTIVE
  fi
  if [ "$STATUS" = ACTIVE ] && \
     aws eks update-kubeconfig --name "$CLUSTER_NAME" --region "$AWS_REGION" --kubeconfig "$KUBECONFIG" >/dev/null; then
    kubectl delete namespace token-exchange --ignore-not-found --timeout=180s 2>/dev/null || true
  fi

  step "Workload identity, Cognito identity provider, exchange client"
  "$PY" "$ROOT/scripts/workload_identity.py" delete --outputs "$BUILD/outputs.json"
fi

step "Secrets the scripts created"
for id in "$NAME/exchange-client" "$NAME/test-user" "$NAME/test-user-bob"; do
  aws secretsmanager delete-secret --region "$AWS_REGION" --secret-id "$id" \
    --force-delete-without-recovery >/dev/null 2>&1 || true
done

step "Terraform destroy (about 15 minutes)"
$TF init -input=false >/dev/null
$TF destroy -input=false -auto-approve

step "Checking for anything left"
"$PY" "$ROOT/scripts/leftovers.py" --name "$NAME" --region "$AWS_REGION"
rm -f "$BUILD/outputs.json" "$BUILD/workload-identity.json" "$BUILD/kubeconfig"
printf '\nDestroyed in %d min.\n' $(( (SECONDS - START) / 60 ))
