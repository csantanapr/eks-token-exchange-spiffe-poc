"""Load the app's secrets from AWS Secrets Manager into the environment, then run a command.

SECRET_IDS is a comma-separated list of secret names. Each secret holds a JSON
object whose keys become environment variables (for example
OAUTH_COGNITO_CLIENT_SECRET or EXCHANGE_CLIENT_SECRET). Nothing is written to
disk and the values are never printed.

usage: python entrypoint.py <command> [args...]
"""

import json
import os
import sys

import boto3

sm = boto3.client("secretsmanager", region_name=os.environ.get("AWS_REGION", "us-west-2"))
for secret_id in filter(None, os.environ.get("SECRET_IDS", "").split(",")):
    os.environ.update(json.loads(sm.get_secret_value(SecretId=secret_id)["SecretString"]))
os.execvp(sys.argv[1], sys.argv[1:])
