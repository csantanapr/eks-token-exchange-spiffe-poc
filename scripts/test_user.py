"""Create the test user `alice` (group support) once, with a random password.

The password is stored in Secrets Manager as <name>/test-user, so the smoke
test can sign in, and it is printed only when the user is created. Signing in
always goes through the Managed Login page.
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


def user_exists():
    try:
        cognito.admin_get_user(UserPoolId=pool, Username="alice")
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] == "UserNotFoundException":
            return False
        raise


if user_exists():
    print(f"Test user alice already exists; its password is in Secrets Manager as {secret_id}")
else:
    alphabet = string.ascii_letters + string.digits
    password = "".join(secrets.choice(alphabet) for _ in range(16)) + "Aa1"
    cognito.admin_create_user(UserPoolId=pool, Username="alice", MessageAction="SUPPRESS")
    cognito.admin_set_user_password(UserPoolId=pool, Username="alice", Password=password, Permanent=True)
    cognito.admin_add_user_to_group(UserPoolId=pool, Username="alice", GroupName="support")
    value = json.dumps({"username": "alice", "password": password})
    try:
        sm.put_secret_value(SecretId=secret_id, SecretString=value)
    except sm.exceptions.ResourceNotFoundException:
        sm.create_secret(Name=secret_id, SecretString=value,
                         Tags=[{"Key": "sample", "Value": out["name"]}, {"Key": "auto-delete", "Value": "no"}])
    print(f"Test user: alice   password: {password}   (shown once; also in Secrets Manager as {secret_id})")
