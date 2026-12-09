"""Minimal MCP server with two order tools and fixed data.

It trusts its callers completely, so it must only be reachable through
agentgateway (see k8s/mcp-server.yaml, NetworkPolicy mcp-server-gateway-only).
"""

import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

ORDERS = {
    "ORD-1001": {"order_id": "ORD-1001", "item": "Wireless Mouse", "status": "delivered"},
    "ORD-1002": {"order_id": "ORD-1002", "item": "USB-C Hub", "status": "shipped"},
}

# DNS rebinding protection is for browsers on localhost; this server is reached
# only by agentgateway through its cluster Service name.
mcp = FastMCP("orders", transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))


@mcp.tool()
def lookup_order(order_id: str) -> dict:
    """Look up an order's status and item by order ID, for example ORD-1001."""
    return ORDERS.get(order_id.upper(), {"error": f"Order {order_id} not found."})


@mcp.tool()
def list_orders() -> list:
    """List every order ID."""
    return sorted(ORDERS)


if __name__ == "__main__":
    uvicorn.run(mcp.streamable_http_app(), host="0.0.0.0", port=8080)
