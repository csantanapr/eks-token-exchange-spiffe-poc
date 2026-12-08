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
try:
    s.client("eks").describe_cluster(name=a.name)
    left.append(f"eks cluster {a.name}")
except s.client("eks").exceptions.ResourceNotFoundException:
    pass
left += [p["Name"] for p in s.client("cognito-idp").list_user_pools(MaxResults=60)["UserPools"] if p["Name"] == a.name]
left += [g["logGroupName"] for prefix in (f"/aws/lambda/{a.name}", f"/aws/eks/{a.name}/")
         for g in s.client("logs").describe_log_groups(logGroupNamePrefix=prefix)["logGroups"]]
left += [x["Name"] for x in s.client("secretsmanager").list_secrets(
    Filters=[{"Key": "name", "Values": [a.name + "/"]}])["SecretList"]]

# Resources that are being deleted can still be listed for a few minutes.
left = sorted(set(left))
if left:
    print("Still present:")
    print("\n".join("  " + x for x in left))
    sys.exit(1)
print(f"Nothing left for sample {a.name} in {a.region}.")
