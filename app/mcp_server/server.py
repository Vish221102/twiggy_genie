
"""Streamable HTTP ASGI application for the Twiggy MCP server."""

from mcp.server import TransportSecuritySettings

from app.mcp_server import mcp

# Importing tools registers all @mcp.tool() functions on the shared server.
from app.mcp_server import tools as _tools  # noqa: F401,E402

# Allow the deployed Render hostname and local development.
transport_security = TransportSecuritySettings(
    allowed_hosts=[
        "twiggy-genie-api-kfo8.onrender.com",
        "twiggy-genie-api-kfo8.onrender.com:*",
        "localhost:*",
        "127.0.0.1:*",
    ],
)

# The default endpoint inside this ASGI app is /mcp.
mcp_asgi_app = mcp.streamable_http_app(
    transport_security=transport_security
)

__all__ = ["mcp", "mcp_asgi_app"]