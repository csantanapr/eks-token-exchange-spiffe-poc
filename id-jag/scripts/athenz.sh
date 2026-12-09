# Athenz setup, sourced by deploy.sh. Needs common.sh and the cluster kubeconfig.

# ZMS (policy store), ZTS (token server) and their database, from the pinned
# community distribution. Certificates are generated here with openssl: a private
# CA that only Athenz and the agent trust.
athenz_deploy() {
  [ -d "$DIST/.git" ] || git clone -q "$ATHENZ_DIST_REPO" "$DIST"
  git -C "$DIST" checkout -q "$ATHENZ_DIST_COMMIT"
  if [ ! -f "$DIST/certs/ca.cert.pem" ]; then
    echo "generating the Athenz private CA and server certificates (about a minute)"
    make -C "$DIST" generate-certificates > "$BUILD/athenz-certs.log" 2>&1
  fi
  for d in athenz-cli athenz-zms-server athenz-zts-server; do
    cp -r "$DIST/keys" "$DIST/certs" "$DIST/kubernetes/$d/kustomize/"
  done
  for d in athenz-db athenz-cli athenz-zms-server athenz-zts-server; do
    kubectl kustomize "$DIST/kubernetes/$d/kustomize" \
      | sed -E "s#(ghcr.io/ctyano/athenz-(db|cli|zms-server|zts-server)):latest#\1:$ATHENZ_TAG#" \
      | kubectl apply -f - >/dev/null
  done
  kubectl -n athenz rollout status statefulset/athenz-db --timeout=300s
  for d in athenz-cli athenz-zms-server athenz-zts-server; do
    kubectl -n athenz rollout status "deployment/$d" --timeout=600s
  done
}

# Teach ZTS to accept Cognito ID tokens, and give it the public issuer address.
athenz_configure_zts() {
  kubectl -n athenz create configmap cognito-provider-src \
    --from-file="$ROOT/plugin/CognitoTokenExchangeProvider.java" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  printf '[{"issuerUri":"%s","jwksUri":"%s/.well-known/jwks.json","providerClassName":"idjag.CognitoTokenExchangeProvider"}]\n' \
    "$COGNITO_ISSUER" "$COGNITO_ISSUER" > "$BUILD/providers.json"
  kubectl -n athenz create configmap zts-providers --from-file=providers.json="$BUILD/providers.json" \
    --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  kubectl -n athenz get configmap athenz-zts-conf -o json | "$PY" "$ROOT/scripts/zts_properties.py" \
    athenz.zts.oauth_provider_config_file=/opt/athenz/zts/conf/providers.json \
    javax.net.ssl.trustStore=/trust/truststore.jks javax.net.ssl.trustStorePassword=changeit \
    "athenz.zts.openid_issuer=$ISSUER_URL/zts/v1" "athenz.zts.oauth_issuer=$ISSUER_URL/zts/v1" \
    | kubectl apply -f - >/dev/null
  sed "s#:latest#:$ATHENZ_TAG#" "$ROOT/k8s/zts-patch.yaml" > "$BUILD/zts-patch.yaml"
  kubectl -n athenz patch deployment athenz-zts-server --patch-file "$BUILD/zts-patch.yaml" >/dev/null
  kubectl -n athenz rollout restart deployment/athenz-zts-server >/dev/null
  kubectl -n athenz rollout status deployment/athenz-zts-server --timeout=600s
}

# The Athenz objects the flow needs, in domain `idjag`:
#   service idjag.agent         the agent; its client ID is the Cognito app client ID
#   role    idjag.tools-caller  what the access token is for; alice is a member
#   role    idjag.jag-exchangers + a policy that lets the agent exchange for tools-caller
athenz_bootstrap() {
  zms show-domain idjag >/dev/null 2>&1 || zms add-domain idjag user.athenz_admin >/dev/null
  zms -d idjag show-service agent >/dev/null 2>&1 || zms -d idjag add-service agent >/dev/null
  zms -d idjag show-role tools-caller >/dev/null 2>&1 || zms -d idjag add-regular-role tools-caller user.alice >/dev/null
  zms -d idjag show-role jag-exchangers >/dev/null 2>&1 || zms -d idjag add-regular-role jag-exchangers idjag.agent >/dev/null
  zms -d idjag show-policy jag-exchange >/dev/null 2>&1 || \
    zms -d idjag add-policy jag-exchange grant zts.jag_exchange to jag-exchangers on idjag:role.tools-caller >/dev/null
  kubectl -n athenz exec -i deploy/athenz-cli -c athenz-cli -- curl -sf -o /dev/null -X PUT \
    https://athenz-zms-server.athenz:4443/zms/v1/domain/idjag/service/agent/meta/system/clientId \
    --cert /var/run/athenz/athenz_admin.cert.pem --key /var/run/athenz/athenz_admin.private.pem \
    --cacert /etc/ssl/certs/ca-certificates.crt -H 'Content-Type: application/json' -H 'Y-Audit-Ref: idjag-sample' \
    -d "{\"clientId\":\"$APP_CLIENT_ID\"}"
}

# The agent's identity: a certificate for service idjag.agent from the Athenz CA.
athenz_agent_certificate() {
  local d="$BUILD/agent-cert"
  mkdir -p "$d"
  if [ ! -f "$d/tls.crt" ]; then
    openssl genrsa -out "$d/tls.key" 2048 2>/dev/null
    cat > "$d/csr.cnf" <<'CNF'
[req]
prompt = no
distinguished_name = subject
req_extensions = ext
[subject]
C = US
O = Oath Inc.
OU = Athenz
CN = idjag.agent
[ext]
subjectAltName = DNS:agent.idjag.athenz.cloud
extendedKeyUsage = clientAuth
CNF
    openssl req -new -key "$d/tls.key" -config "$d/csr.cnf" -out "$d/csr.pem"
    openssl x509 -req -in "$d/csr.pem" -CA "$DIST/certs/ca.cert.pem" -CAkey "$DIST/keys/ca.private.pem" \
      -CAcreateserial -CAserial "$d/ca.srl" -out "$d/tls.crt" -days 30 -extfile "$d/csr.cnf" -extensions ext 2>/dev/null
  fi
  cp "$DIST/certs/ca.cert.pem" "$d/ca.crt"
  kubectl -n idjag create secret generic agent-athenz --from-file="$d/tls.crt" --from-file="$d/tls.key" \
    --from-file="$d/ca.crt" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
}
