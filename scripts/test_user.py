"""Create the test users with random passwords: `alice` (group support) and `bob` (no group).

The passwords are stored in Secrets Manager (<name>/test-user, <name>/test-user-bob),
so the smoke test can sign in; alice's is printed once, when it is set. Running this again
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
pool = out["user_pool_id"]
# The chat UI names users by email; example.com is a reserved placeholder domain.
USERS = {  # username -> (group or None, secret id): bob has no group, so he cannot initiate returns
    "alice": ("support", f"{out['name']}/test-user"),
    "bob": (None, f"{out['name']}/test-user-bob"),
}


def code(e):
    return e.response["Error"]["Code"]


for user, (group, secret_id) in USERS.items():
    email = [{"Name": "email", "Value": f"{user}@example.com"}, {"Name": "email_verified", "Value": "true"}]
    try:
        cognito.admin_create_user(UserPoolId=pool, Username=user, MessageAction="SUPPRESS", UserAttributes=email)
    except ClientError as e:
        if code(e) != "UsernameExistsException":
            raise
        cognito.admin_update_user_attributes(UserPoolId=pool, Username=user, UserAttributes=email)
    if group:
        cognito.admin_add_user_to_group(UserPoolId=pool, Username=user, GroupName=group)

    try:
        sm.describe_secret(SecretId=secret_id)
        print(f"Test user {user} exists; its password is in Secrets Manager as {secret_id}")
    except ClientError as e:
        if code(e) != "ResourceNotFoundException":
            raise
        # Random letters and digits, plus one of each class the default policy requires.
        password = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(16)) + "Aa1-"
        cognito.admin_set_user_password(UserPoolId=pool, Username=user, Password=password, Permanent=True)
        sm.create_secret(Name=secret_id, SecretString=json.dumps({"username": user, "password": password}),
                         Tags=[{"Key": "sample", "Value": out["name"]}, {"Key": "auto-delete", "Value": "no"}])
        if group:
            print(f"Test user: {user}   password: {password}   (shown once; also in Secrets Manager as {secret_id})")
        else:
            print(f"Test user: {user} (no group)   password in Secrets Manager as {secret_id}")
