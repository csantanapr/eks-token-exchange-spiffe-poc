"""Create the test user `alice` (group support) with a random password.

The password is stored in Secrets Manager as <name>/test-user, so the smoke
test can sign in, and it is printed only when it is set. If the secret already
exists, nothing changes. Signing in always goes through the Managed Login page.
"""

import argparse
import json
import secrets
import string

import boto3
from botocore.exceptions import ClientError

p = argparse.ArgumentParser()
p.add_argument("--outputs", required=True)
out = {k: v["value"] for k, v in json.load(open(p.parse_args().outputs)).items()}
cognito = boto3.client("cognito-idp", region_name=out["region"])
sm = boto3.client("secretsmanager", region_name=out["region"])
pool, secret_id = out["user_pool_id"], f"{out['name']}/test-user"


def code(e):
    return e.response["Error"]["Code"]


try:
    sm.describe_secret(SecretId=secret_id)
    print(f"Test user alice exists; its password is in Secrets Manager as {secret_id}")
except ClientError as e:
    if code(e) != "ResourceNotFoundException":
        raise
    try:
        cognito.admin_create_user(UserPoolId=pool, Username="alice", MessageAction="SUPPRESS")
    except ClientError as e2:
        if code(e2) != "UsernameExistsException":
            raise
    password = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(16)) + "Aa1-"  # meets the default policy
    cognito.admin_set_user_password(UserPoolId=pool, Username="alice", Password=password, Permanent=True)
    cognito.admin_add_user_to_group(UserPoolId=pool, Username="alice", GroupName="support")
    sm.create_secret(Name=secret_id, SecretString=json.dumps({"username": "alice", "password": password}),
                     Tags=[{"Key": "sample", "Value": out["name"]}, {"Key": "auto-delete", "Value": "no"}])
    print(f"Test user: alice   password: {password}   (shown once; also in Secrets Manager as {secret_id})")
