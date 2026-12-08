"""Create the test user `alice` (group support) with a random password.

The password is stored in Secrets Manager as <name>/test-user, so the smoke
test can sign in, and it is printed only when it is set. Running this again
changes nothing. Signing in always goes through the Managed Login page.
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
# The chat UI names users by email; example.com is a reserved placeholder domain.
EMAIL = [{"Name": "email", "Value": "alice@example.com"}, {"Name": "email_verified", "Value": "true"}]


def code(e):
    return e.response["Error"]["Code"]


try:
    cognito.admin_create_user(UserPoolId=pool, Username="alice", MessageAction="SUPPRESS", UserAttributes=EMAIL)
except ClientError as e:
    if code(e) != "UsernameExistsException":
        raise
    cognito.admin_update_user_attributes(UserPoolId=pool, Username="alice", UserAttributes=EMAIL)
cognito.admin_add_user_to_group(UserPoolId=pool, Username="alice", GroupName="support")

try:
    sm.describe_secret(SecretId=secret_id)
    print(f"Test user alice exists; its password is in Secrets Manager as {secret_id}")
except ClientError as e:
    if code(e) != "ResourceNotFoundException":
        raise
    # Random letters and digits, plus one of each class the default policy requires.
    password = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(16)) + "Aa1-"
    cognito.admin_set_user_password(UserPoolId=pool, Username="alice", Password=password, Permanent=True)
    sm.create_secret(Name=secret_id, SecretString=json.dumps({"username": "alice", "password": password}),
                     Tags=[{"Key": "sample", "Value": out["name"]}, {"Key": "auto-delete", "Value": "no"}])
    print(f"Test user: alice   password: {password}   (shown once; also in Secrets Manager as {secret_id})")
