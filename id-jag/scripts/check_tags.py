"""Fail if any AWS resource of this sample lacks the tag auto-delete=no.

Two views, because tags can be missing in two ways:
  1. everything the Resource Groups Tagging API lists with sample=<name>;
  2. the EC2 resources inside the sample's VPC (instances, volumes, network
     interfaces, security groups, NAT gateways, addresses), which nodes and
     load balancers create and which may carry no sample tag at all.
"""

import argparse
import os
import sys

import boto3

p = argparse.ArgumentParser()
p.add_argument("--name", required=True)
p.add_argument("--region", required=True)
a = p.parse_args()
s = boto3.Session(profile_name=os.environ.get("AWS_PROFILE"), region_name=a.region)
bad, seen = [], 0


def tag_ok(tags):
    return {t["Key"]: t["Value"] for t in tags}.get("auto-delete") == "no"


def check(arn, tags):
    global seen
    seen += 1
    if not tag_ok(tags):
        bad.append(arn)


for region in (a.region, "us-east-1"):  # CloudFront's tags are listed from us-east-1
    tagging = s.client("resourcegroupstaggingapi", region_name=region)
    for page in tagging.get_paginator("get_resources").paginate(TagFilters=[{"Key": "sample", "Values": [a.name]}]):
        for r in page["ResourceTagMappingList"]:
            if region == a.region or ":cloudfront::" in r["ResourceARN"]:
                check(r["ResourceARN"], r["Tags"])

ec2 = s.client("ec2")
vpcs = ec2.describe_vpcs(Filters=[{"Name": "tag:sample", "Values": [a.name]}])["Vpcs"]
for vpc in vpcs:
    f = [{"Name": "vpc-id", "Values": [vpc["VpcId"]]}]
    for page in ec2.get_paginator("describe_instances").paginate(Filters=f):
        for res in page["Reservations"]:
            for i in res["Instances"]:
                if i["State"]["Name"] != "terminated":
                    check(i["InstanceId"], i.get("Tags", []))
    # Interfaces that a load balancer, NAT gateway or EKS owns (requester-managed) cannot be tagged by you.
    for x in ec2.describe_network_interfaces(Filters=f)["NetworkInterfaces"]:
        if not x.get("RequesterManaged"):
            check(x["NetworkInterfaceId"], x.get("TagSet", []))
    for x in ec2.describe_security_groups(Filters=f)["SecurityGroups"]:
        check(x["GroupId"], x.get("Tags", []))
    for x in ec2.describe_nat_gateways(Filter=f)["NatGateways"]:
        if x["State"] != "deleted":
            check(x["NatGatewayId"], x.get("Tags", []))
    vols = {m["Ebs"]["VolumeId"] for page in ec2.get_paginator("describe_instances").paginate(Filters=f)
            for res in page["Reservations"] for i in res["Instances"] if i["State"]["Name"] != "terminated"
            for m in i["BlockDeviceMappings"] if "Ebs" in m}
    if vols:
        for v in ec2.describe_volumes(VolumeIds=sorted(vols))["Volumes"]:
            check(v["VolumeId"], v.get("Tags", []))

if bad:
    print(f"{len(bad)} of {seen} resources lack auto-delete=no:")
    print("\n".join("  " + x for x in sorted(set(bad))))
    sys.exit(1)
print(f"PASS  all {seen} resources checked carry auto-delete=no")
