"""Pre token generation trigger: carry the user's groups onto exchanged tokens.

A token exchange (triggerSource TokenGeneration_TokenExchange) issues an access
token without the cognito:groups claim, and the trigger event's group list is
empty. This function reads the user's groups and adds them to the exchanged
access token as a `groups` claim, so per-persona tool rules at the gateway keep
working on delegated tokens. Other token events pass through unchanged.
"""
import boto3

_cognito = boto3.client("cognito-idp")


def handler(event, context):
    if event.get("triggerSource") != "TokenGeneration_TokenExchange":
        return event
    groups = []
    kwargs = {"UserPoolId": event["userPoolId"], "Username": event["userName"]}
    while True:
        page = _cognito.admin_list_groups_for_user(**kwargs)
        groups += [g["GroupName"] for g in page["Groups"]]
        if not page.get("NextToken"):
            break
        kwargs["NextToken"] = page["NextToken"]
    event["response"] = {
        "claimsAndScopeOverrideDetails": {
            "accessTokenGeneration": {"claimsToAddOrOverride": {"groups": groups}}
        }
    }
    return event
