"""Start an MCP server over HTTP, the same way for all 3 servers.

Safety: the server only answers requests addressed to a host name we expect (allow-list).
This blocks "DNS rebinding", where a web page in your browser tricks it into calling a
local server. On your machine the names are localhost/127.0.0.1; in Docker, compose adds
the container names (e.g. metrics-mcp) through MCP_ALLOWED_HOSTS.
"""

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from sre_mcp.config import ALLOWED_HOSTS, HOST


def run(mcp: MCPServer, port: int) -> None:
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[f"{name}:*" for name in ALLOWED_HOSTS],
        allowed_origins=[f"http://{name}:*" for name in ALLOWED_HOSTS],
    )
    mcp.run(transport="streamable-http", host=HOST, port=port, transport_security=security)
