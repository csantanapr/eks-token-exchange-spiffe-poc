"""Minimal MCP server with two order tools, backed by an Amazon DynamoDB table.

It trusts its callers completely, so it must only be reachable through
agentgateway (see k8s/policies/mcp-server-gateway-only.yaml).
"""

import os

import boto3
import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

# DNS rebinding protection is for browsers on localhost; this server is reached
# only by agentgateway through its cluster Service name.
mcp = FastMCP("orders", transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))
table = boto3.resource("dynamodb", region_name=os.environ.get("AWS_REGION", "us-west-2")).Table(
    os.environ["ORDERS_TABLE"])


@mcp.tool()
def lookup_order(order_id: str) -> dict:
    """Look up an order's status and items by order ID, for example ORD-1001."""
    item = table.get_item(Key={"order_id": order_id.upper()}).get("Item")
    return item or {"error": f"Order {order_id} not found."}


@mcp.tool()
def initiate_return(order_id: str, reason: str) -> dict:
    """Start a return for an order."""
    item = table.get_item(Key={"order_id": order_id.upper()}).get("Item")
    if not item:
        return {"error": f"Order {order_id} not found."}
    return {"order_id": item["order_id"], "return_id": "RET-" + item["order_id"][4:], "status": "approved",
            "reason": reason}


if __name__ == "__main__":
    uvicorn.run(mcp.streamable_http_app(), host="0.0.0.0", port=8080)
