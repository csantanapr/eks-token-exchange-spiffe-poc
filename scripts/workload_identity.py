#!/usr/bin/env python3
"""EKS workload identity and Cognito token exchange: the parts Terraform cannot create.

The AWS Terraform provider has no resources for IAM for agents (workload
identity providers and templates) and does not accept the
ALLOW_TOKEN_EXCHANGE_* auth flows. This script creates (create) or removes
(delete) them, and running it again is safe:

  1. a workload identity provider (the SPIFFE trust domain) and a template that
     issues an identity to pods of the sample's namespace in this cluster,
  2. workload identity on each agent Pod Identity association,
  3. the provider's OIDC issuer as an identity provider on the user pool, so
     Cognito accepts a pod's JWT-SVID as an actor token,
  4. the agent's exchange app client, with its secret in AWS Secrets Manager
     as <name>/exchange-client (never printed).

`create` prints the values the Kubernetes manifests need, as JSON.
Needs boto3 1.44.20 or later.

usage: workload_identity.py create|delete --outputs .build/outputs.json
"""

import argparse
import json
import sys
import time

import boto3

AGENT_SERVICE_ACCOUNTS = ["customer-agent", "other-agent"]
IDP_NAME = "eks-workload"
# The JWT-SVID audience the agent requests, and the client_id Cognito checks
# it against when it validates the actor token.
ACTOR_AUDIENCE = "cognito-actor"
ATTEST = "aws:WorkloadAttestation/aws/eks/"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["create", "delete"])
    p.add_argument("--outputs", required=True, help="terraform output -json, saved to a file")
    p.add_argument("--tags", default="{}", help="tags as a JSON object")
    a = p.parse_args()
    out = {k: v["value"] for k, v in json.load(open(a.outputs)).items()}
    tags = [{"Key": k, "Value": v} for k, v in json.loads(a.tags).items()]
    s = boto3.Session(region_name=out["region"])
    ctx = Context(s, out, tags)
    print(json.dumps(ctx.create() if a.action == "create" else ctx.delete()))


class Context:
    def __init__(self, s, out, tags):
        self.iam, self.eks, self.cognito, self.sm = (s.client(x) for x in ("iam", "eks", "cognito-idp", "secretsmanager"))
        account = s.client("sts").get_caller_identity()["Account"]
        self.out, self.tags = out, tags
        self.provider_arn = f"arn:aws:iam::{account}:workload-identity-provider/{out['name']}"
        self.template_arn = f"arn:aws:iam::{account}:workload-identity-template/{out['name']}-agents"
        self.client_name = f"{out['name']}-agent-exchange"
        self.secret_id = f"{out['name']}/exchange-client"

    def associations(self):
        for sa in AGENT_SERVICE_ACCOUNTS:
            found = self.eks.list_pod_identity_associations(
                clusterName=self.out["cluster_name"], namespace=self.out["namespace"], serviceAccount=sa)["associations"]
            if found:
                yield found[0]["associationId"]

    def find_client(self):
        kwargs = {"UserPoolId": self.out["user_pool_id"], "MaxResults": 60}
        while True:
            page = self.cognito.list_user_pool_clients(**kwargs)
            for c in page["UserPoolClients"]:
                if c["ClientName"] == self.client_name:
                    return c["ClientId"]
            if not page.get("NextToken"):
                return None
            kwargs["NextToken"] = page["NextToken"]

    def create(self):
        o = self.out
        # 1. Provider and template.
        try:
            provider = self.iam.get_workload_identity_provider(WorkloadIdentityProviderArn=self.provider_arn)
        except self.iam.exceptions.NoSuchEntityException:
            provider = self.iam.create_workload_identity_provider(
                ProviderName=o["name"], Scheme="SPIFFE", WorkloadIdentityDomain=o["trust_domain"],
                ResourceScope="ACCOUNT", Tags=self.tags)
        issuer = provider["OutboundSigners"]["OidcIssuerUri"]
        # Only EKS may issue identities through this template, and only for
        # pods in this cluster's sample namespace.
        policy = json.dumps({"Version": "2012-10-17", "Statement": [{
            "Effect": "Allow", "Principal": {"Service": ["pods.eks.amazonaws.com"]},
            "Action": ["sts:IssueWorkloadIdentityContext"],
            "Condition": {"StringEquals": {ATTEST + "ClusterName": o["cluster_name"],
                                           ATTEST + "Namespace": o["namespace"]}}}]})
        try:
            self.iam.get_workload_identity_template(WorkloadIdentityTemplateArn=self.template_arn)
            self.iam.put_workload_identity_template_attestation_policy(
                WorkloadIdentityTemplateArn=self.template_arn, AttestationPolicy=policy)
        except self.iam.exceptions.NoSuchEntityException:
            self.iam.create_workload_identity_template(
                Name=f"{o['name']}-agents", WorkloadIdentityProviderArn=self.provider_arn,
                PathPattern="{aws:RequestedRegion}/eks/{%sClusterName}/ns/{%sNamespace}/sa/{%sServiceAccount}"
                % (ATTEST, ATTEST, ATTEST),
                AttestationPolicy=policy, Tags=self.tags)

        # 2. Workload identity on the agent associations (pods created after this get it).
        for assoc in self.associations():
            self.eks.update_pod_identity_association(
                clusterName=o["cluster_name"], associationId=assoc,
                workloadIdentityConfig={"enabled": True, "templateArn": self.template_arn,
                                        "providerArn": self.provider_arn})

        # 3. The provider's issuer as an OIDC identity provider on the user pool.
        details = {"client_id": ACTOR_AUDIENCE, "attributes_request_method": "GET",
                   "oidc_issuer": issuer, "authorize_scopes": "openid"}
        try:
            self.cognito.describe_identity_provider(UserPoolId=o["user_pool_id"], ProviderName=IDP_NAME)
            self.cognito.update_identity_provider(UserPoolId=o["user_pool_id"], ProviderName=IDP_NAME,
                                                  ProviderDetails=details)
        except self.cognito.exceptions.ResourceNotFoundException:
            self.cognito.create_identity_provider(UserPoolId=o["user_pool_id"], ProviderName=IDP_NAME,
                                                  ProviderType="OIDC", ProviderDetails=details,
                                                  AttributeMapping={"username": "sub"})

        # 4. The exchange client. The identity provider must be enabled on it,
        # or Cognito rejects the JWT-SVID as "Invalid actor token".
        # IMPERSONATION is enabled only so the smoke test can show that a token
        # without an actor is refused by the gateway.
        client = dict(
            UserPoolId=o["user_pool_id"], ClientName=self.client_name,
            ExplicitAuthFlows=["ALLOW_TOKEN_EXCHANGE_DELEGATION", "ALLOW_TOKEN_EXCHANGE_IMPERSONATION",
                               "ALLOW_REFRESH_TOKEN_AUTH"],
            SupportedIdentityProviders=["COGNITO", IDP_NAME],
            # Cognito allows the openid scope only with a user flow (not client_credentials). The
            # client is never used to sign anyone in, so its callback URL is a placeholder.
            AllowedOAuthFlows=["code"], AllowedOAuthFlowsUserPoolClient=True,
            CallbackURLs=["https://localhost/unused"],
            AllowedOAuthScopes=["openid", "mcp-gateway/tools.call"],
            # The only attribute this client can read. With openid in the delegated token,
            # /oauth2/userInfo returns what the client can read, so keep it to `sub`.
            ReadAttributes=["sub"])
        client_id = self.find_client()
        if client_id:
            self.cognito.update_user_pool_client(ClientId=client_id, **client)  # script-owned client
        else:
            client_id = self.cognito.create_user_pool_client(GenerateSecret=True, **client)["UserPoolClient"]["ClientId"]
        secret = self.cognito.describe_user_pool_client(
            UserPoolId=o["user_pool_id"], ClientId=client_id)["UserPoolClient"]["ClientSecret"]
        value = json.dumps({"EXCHANGE_CLIENT_ID": client_id, "EXCHANGE_CLIENT_SECRET": secret})
        try:
            self.sm.put_secret_value(SecretId=self.secret_id, SecretString=value)
        except self.sm.exceptions.ResourceNotFoundException:
            self.sm.create_secret(Name=self.secret_id, SecretString=value, Tags=self.tags)

        prefix = f"spiffe://{o['trust_domain']}/{o['region']}/eks/{o['cluster_name']}/ns/{o['namespace']}/sa/"
        return {"agent_spiffe_id": prefix + "customer-agent", "wi_issuer": issuer,
                "exchange_secret_id": self.secret_id}

    def delete(self):
        o = self.out
        left = []
        try:
            self.sm.delete_secret(SecretId=self.secret_id, ForceDeleteWithoutRecovery=True)
        except self.sm.exceptions.ResourceNotFoundException:
            pass
        try:
            client_id = self.find_client()
            if client_id:
                self.cognito.delete_user_pool_client(UserPoolId=o["user_pool_id"], ClientId=client_id)
            self.cognito.delete_identity_provider(UserPoolId=o["user_pool_id"], ProviderName=IDP_NAME)
        except self.cognito.exceptions.ResourceNotFoundException:
            pass  # the pool or the IdP is already gone
        try:
            for assoc in self.associations():
                self.eks.update_pod_identity_association(
                    clusterName=o["cluster_name"], associationId=assoc,
                    workloadIdentityConfig={"enabled": False, "templateArn": self.template_arn,
                                            "providerArn": self.provider_arn})
        except self.eks.exceptions.ResourceNotFoundException:
            pass  # the cluster is already gone
        for call, key, arn in ((self.iam.delete_workload_identity_template, "WorkloadIdentityTemplateArn", self.template_arn),
                               (self.iam.delete_workload_identity_provider, "WorkloadIdentityProviderArn", self.provider_arn)):
            for _ in range(12):
                try:
                    call(**{key: arn})
                    break
                except self.iam.exceptions.NoSuchEntityException:
                    break
                except self.iam.exceptions.DeleteConflictException:
                    time.sleep(10)  # the template must be gone before its provider
            else:
                left.append(arn)
        if left:
            sys.exit(f"could not delete: {', '.join(left)}")
        return {"deleted": True}


if __name__ == "__main__":
    main()
