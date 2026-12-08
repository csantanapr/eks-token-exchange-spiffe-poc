"""List any resource of this sample that still exists. Exit 1 if something is left.

Looks by tag (sample=<name>, which every Terraform resource and the scripts set)
and by name for the things the tag search does not cover.
"""

import argparse
import sys

import boto3

p = argparse.ArgumentParser()
p.add_argument("--name", required=True)
p.add_argument("--region", required=True)
a = p.parse_args()
s = boto3.Session(region_name=a.region)
left = []

tagging = s.client("resourcegroupstaggingapi")
for page in tagging.get_paginator("get_resources").paginate(TagFilters=[{"Key": "sample", "Values": [a.name]}]):
    left += [r["ResourceARN"] for r in page["ResourceTagMappingList"]]
# CloudFront and IAM are global: their tags are listed from us-east-1.
for page in boto3.client("resourcegroupstaggingapi", region_name="us-east-1").get_paginator("get_resources").paginate(
        TagFilters=[{"Key": "sample", "Values": [a.name]}]):
    left += [r["ResourceARN"] for r in page["ResourceTagMappingList"] if ":cloudfront::" in r["ResourceARN"]]

iam = s.client("iam")
left += [p["Arn"] for p in iam.list_workload_identity_providers().get("WorkloadIdentityProviders", [])
         if p.get("ProviderName") == a.name]
left += [r["Arn"] for page in iam.get_paginator("list_roles").paginate() for r in page["Roles"]
         if r["RoleName"].startswith(a.name + "-")]
if a.name in s.client("eks").list_clusters()["clusters"]:
    left.append(f"eks cluster {a.name}")
left += [p["Name"] for p in s.client("cognito-idp").list_user_pools(MaxResults=60)["UserPools"] if p["Name"] == a.name]
left += [g["logGroupName"] for prefix in (f"/aws/lambda/{a.name}", f"/aws/eks/{a.name}/")
         for g in s.client("logs").describe_log_groups(logGroupNamePrefix=prefix)["logGroups"]]
left += [x["Name"] for x in s.client("secretsmanager").list_secrets(
    Filters=[{"Key": "name", "Values": [a.name + "/"]}])["SecretList"]]



def gone(arn):
    """The tagging API lags behind deletes, so confirm each ARN it lists is really there."""
    ec2, rid = s.client("ec2"), arn.split("/")[-1]
    try:
        if ":userpool/" in arn:
            s.client("cognito-idp").describe_user_pool(UserPoolId=rid)
        elif ":natgateway/" in arn:
            return ec2.describe_nat_gateways(NatGatewayIds=[rid])["NatGateways"][0]["State"] == "deleted"
        elif ":security-group-rule/" in arn:
            return not ec2.describe_security_group_rules(SecurityGroupRuleIds=[rid])["SecurityGroupRules"]
        elif ":security-group/" in arn:
            ec2.describe_security_groups(GroupIds=[rid])
        elif ":kms:" in arn:
            # EKS encryption keys wait at least 7 days in PendingDeletion; nothing more to do.
            return s.client("kms").describe_key(KeyId=rid)["KeyMetadata"]["KeyState"] == "PendingDeletion"
        else:
            return False
        return False
    except Exception as e:  # NotFound-type errors mean it is gone
        return "NotFound" in type(e).__name__ or "NotFound" in str(e) or "does not exist" in str(e)


left = sorted(x for x in set(left) if not (x.startswith("arn:") and gone(x)))
if left:
    print("Still present:")
    print("\n".join("  " + x for x in left))
    sys.exit(1)
print(f"Nothing left for sample {a.name} in {a.region}.")
